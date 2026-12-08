"""Opening party balances other than invoices and bills (SPEC 7.5 steps 6 and 7, D11, D12).

Each other open row of the aged receivable and payable reports as of the opening date (a
payment, a credit memo, a journal entry, a bill payment, a check, a vendor credit) becomes an
opening Journal Entry with the party on its receivable or payable account and the temporary
opening account on the other side. A credit on the receivable and a debit on the payable are
advances (D11).

Employee balances (D12) come from the Employee lines of QBO journal entries up to the opening
date. ERPNext allows a party on an account with no account type and on receivable, payable,
and equity accounts, so the balances on those balance sheet accounts become opening Journal
Entries with the Employee party. The ledger step leaves these amounts out of the same accounts.

A row that cannot post goes to review with its amount and is skipped later (D19).
"""

import hashlib

import frappe
from erpnext.accounts.party import get_party_account
from frappe import _

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.mappers.masters.account import ledger_for
from quickbooks_integration.migrate.opening_base import (
	amounts,
	held,
	hold_for_review,
	log_fault,
	money,
	party_of,
	review_detail,
	submit_new,
)

SIDES = {
	# aging key: (invoice type, QBO party entity, party type, sign of the open balance as a debit)
	"receivable": ("Invoice", "Customer", "Customer", 1),
	"payable": ("Bill", "Vendor", "Supplier", -1),
}
# ERPNext accepts a party on these account types only (erpnext.accounts.party.validate_account_party_type).
EMPLOYEE_ACCOUNT_TYPES = ("", "Receivable", "Payable", "Equity")
BALANCE_SHEET_ROOTS = ("Asset", "Liability", "Equity")


def run(ctx, max_records: int | None = None) -> list[str]:
	"""Post the open party rows, then the employee balances. With `max_records`, stop after that
	many rows were handled and set `ctx.more`."""
	made, handled = [], 0
	for side, (_invoice_type, party_entity, party_type, sign) in SIDES.items():
		for key, row in party_rows(ctx, side):
			if held(ctx.connection.name, key):
				continue
			if max_records is not None and handled >= max_records:
				ctx.more = True
				return made
			handled += 1
			made += post_row(ctx, row, key, party_entity, party_type, sign)
	made += employees(ctx)
	# The invoices, bills, and party rows are posted: a part of a receivable or payable balance
	# that no row holds is reported (phase 8).
	from quickbooks_integration.migrate.opening_differences import report_party_accounts

	report_party_accounts(ctx)
	return made


def party_rows(ctx, side: str) -> list[tuple[str, dict]]:
	"""(key, row) for each open row of one aged report that is not an opening invoice.

	The key is the transaction type and id and the party, because one QBO journal entry or deposit
	can give rows for many parties. When one party has more rows in one transaction, they get a
	sequence number in a fixed sort (date, then amount), so the key does not depend on the report
	order. Limit: two rows of one party on one date sort by amount, so an edit that changes their
	order between two runs can swap their keys."""
	invoice_type = SIDES[side][0]
	groups = {}
	for row in ctx.data[side]:
		# Invoices and bills with a positive balance are the opening invoices of the step before.
		if not money(row["open_balance"]) or (row["type"] == invoice_type and row["open_balance"] > 0):
			continue
		base = f"aging-{side}-{row['type']}-{row['type_id']}-{row.get('party_id')}"
		groups.setdefault(base, []).append(row)
	keyed = []
	for base, rows in groups.items():
		rows.sort(key=lambda r: (r.get("date") or "", money(r["open_balance"])))
		keyed += [(base if n == 0 else f"{base}-{n + 1}", row) for n, row in enumerate(rows)]
	return keyed


def post_row(ctx, row: dict, key: str, party_entity: str, party_type: str, sign: int) -> list[str]:
	frappe.db.savepoint("qbo_opening_party")
	try:
		party = party_of(ctx, party_entity, row.get("party_id"))
		account = get_party_account(party_type, party, ctx.company)
		currency = frappe.get_cached_value("Account", account, "account_currency") or ctx.currency
		home, foreign, rate = amounts(ctx, row, currency, frappe.utils.flt(row.get("exchange_rate")))
		home, foreign = sign * home, sign * foreign
		advance = (party_type == "Customer" and home < 0) or (party_type == "Supplier" and home > 0)
		lines = [
			line(account, foreign, party_type, party, advance, rate),
			line(ctx.temp_account, -home),
		]
		remark = _("QuickBooks {0} {1}").format(row["type"], row.get("number") or row["type_id"])
		return [submit_new(opening_entry(ctx, lines, remark), ctx.connection.name, key)]
	except Exception as e:
		# A fault of the app, not of the record, keeps its traceback (phase 10 review).
		log_fault(e)
		frappe.db.rollback(save_point="qbo_opening_party")
		detail = review_detail(ctx, party_entity, party_type, row.get("party_id"), sign * row["open_balance"])
		to_review(ctx, row["type"], key, row.get("number") or row["type_id"], e, detail)
		return []


def employees(ctx) -> list[str]:
	"""D12: one opening entry for each employee and account, up to the opening date."""
	made = []
	for (employee_id, account), amount in employee_balances(ctx).items():
		# The account name can be long, so the key has a short hash of it (the key is a Data field).
		key = f"employee-{employee_id}-{hashlib.sha1(account.encode()).hexdigest()[:12]}"
		if not money(amount) or held(ctx.connection.name, key):
			continue
		frappe.db.savepoint("qbo_opening_employee")
		try:
			employee = ctx.require("Employee", employee_id)
			lines = [
				line(account, money(amount), "Employee", employee),
				line(ctx.temp_account, -money(amount)),
			]
			entry = opening_entry(ctx, lines, _("QuickBooks employee balance"))
			made.append(submit_new(entry, ctx.connection.name, key))
		except Exception as e:
			# A fault of the app, not of the record, keeps its traceback (phase 10 review).
			log_fault(e)
			frappe.db.rollback(save_point="qbo_opening_employee")
			detail = {
				"party_type": "Employee",
				"party": ctx.mapped("Employee", employee_id),
				"account": account,
				"amount": money(amount),
			}
			to_review(ctx, "Employee", key, employee_id, e, detail)
	return made


def employee_balances(ctx) -> dict:
	"""(QBO employee id, ERPNext ledger account) to the net amount, debit positive, for each
	account that takes a party. The ledger step subtracts the same amounts."""
	balances = {}
	for entry in ctx.data.get("journal_entries") or []:
		for qbo_line in entry.get("Line") or []:
			detail = qbo_line.get("JournalEntryLineDetail") or {}
			entity = detail.get("Entity") or {}
			if entity.get("Type") != "Employee":
				continue
			mapped = ctx.mapped("Account", (detail.get("AccountRef") or {}).get("value"))
			if not mapped:
				continue
			# The same ledger account as the ledger step uses, which creates it when needed.
			account = ledger_for(mapped)
			root_type, account_type = frappe.get_cached_value(
				"Account", account, ["root_type", "account_type"]
			)
			if root_type not in BALANCE_SHEET_ROOTS or (account_type or "") not in EMPLOYEE_ACCOUNT_TYPES:
				continue
			sign = 1 if detail.get("PostingType") == "Debit" else -1
			key = ((entity.get("EntityRef") or {}).get("value"), account)
			balances[key] = balances.get(key, 0) + sign * money(qbo_line.get("Amount"))
	return balances


def to_review(ctx, entity: str, key: str, number, error: Exception, detail: dict) -> None:
	"""The review item has the opening key as its QBO id, so two rows of one QBO transaction
	(or one employee on two accounts) keep two items."""
	reason = failure_reason(error)[:300]
	summary = _("Opening {0} {1} could not post: {2}").format(type_label(entity).lower(), number, reason)
	send_to_review(ctx.connection.name, entity, key, summary, detail["amount"], detail)
	hold_for_review(ctx.connection.name, key, reason)


def line(
	account: str, amount: float, party_type=None, party=None, advance: bool = False, rate: float = 1
) -> dict:
	"""A Journal Entry line. `amount` is in the account currency, and `rate` converts it to the
	company currency."""
	return {
		"account": account,
		"exchange_rate": rate,
		"debit_in_account_currency": amount if amount > 0 else 0,
		"credit_in_account_currency": -amount if amount < 0 else 0,
		"party_type": party_type,
		"party": party,
		"is_advance": "Yes" if advance else "No",
	}


def opening_entry(ctx, lines: list[dict], remark: str) -> dict:
	return {
		"doctype": "Journal Entry",
		"voucher_type": "Opening Entry",
		"is_opening": "Yes",
		"company": ctx.company,
		"posting_date": ctx.opening_date,
		"multi_currency": int(any(row["exchange_rate"] != 1 for row in lines)),
		"user_remark": remark,
		"accounts": lines,
	}
