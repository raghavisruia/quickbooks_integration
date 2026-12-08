"""QBO JournalEntry, Deposit, Transfer, CreditCardPayment, a Purchase with account lines only, and
InventoryAdjustment (SPEC 6.2)."""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.engine.mapper import ref_value
from quickbooks_integration.mappers.transactions.base import (
	ACCOUNT_EXPENSE,
	ITEM_EXPENSE,
	UNSUPPORTED,
	ReviewNeeded,
	check_closed_period,
	currency_of,
	customer_of,
	default_cost_center,
	dimensions,
	insert_name,
	ledger_account,
	money,
	qbo_fields,
	submit,
	warehouse,
)
from quickbooks_integration.mappers.transactions.payments import undeposited_account

PARTY_TYPES = {"Customer": "Customer", "Vendor": "Supplier", "Employee": "Employee"}
PARTY_ACCOUNT_TYPES = ("", "Receivable", "Payable", "Equity")


def party_of(ctx, entity: dict | None, account: str) -> dict:
	"""The party of a QBO line, where ERPNext accepts a party on the account."""
	if not entity:
		return {}
	entity_type = entity.get("Type") or entity.get("type")
	ref = entity.get("EntityRef") or entity
	party_type = PARTY_TYPES.get(entity_type)
	account_type = frappe.get_cached_value("Account", account, "account_type") or ""
	# A customer or supplier goes only on its receivable or payable line: ERPNext adds every line
	# with the party to its balance, so R3 would count an expense line too. An employee may stay
	# on an account with no type (D12).
	allowed = ("Receivable", "Payable") if party_type in ("Customer", "Supplier") else PARTY_ACCOUNT_TYPES
	if not party_type or account_type not in allowed:
		return {}
	if party_type == "Customer":
		party, _project = customer_of(ctx, ref)
	else:
		party = ctx.require(entity_type, ref)
	return {"party_type": party_type, "party": party}


def line(
	ctx, account: str, amount: float, source: dict | None = None, party: dict | None = None, record=None
) -> dict:
	"""One Journal Entry line. A positive amount is a debit."""
	row = {
		"account": account,
		"debit_in_account_currency": money(amount) if amount > 0 else 0,
		"credit_in_account_currency": money(-amount) if amount < 0 else 0,
		**(party or {}),
		**dimensions(ctx, source or {}, record or {}),
	}
	row.setdefault("cost_center", default_cost_center(ctx))
	return row


def journal(
	ctx, record: dict, rows: list[dict], voucher_type: str = "Journal Entry", remark: str | None = None
):
	currency, _rate = currency_of(ctx, record)
	if currency != ctx.currency:
		raise ReviewNeeded(
			UNSUPPORTED,
			_(
				"The journal entry is in the second currency {0}, which the app does not post, so post it by hand."
			).format(currency),
		)
	doc = {
		"doctype": "Journal Entry",
		"voucher_type": voucher_type,
		"company": ctx.company,
		"posting_date": record["TxnDate"],
		"cheque_no": record.get("DocNumber") or record["Id"],
		"cheque_date": record["TxnDate"],
		"user_remark": remark or record.get("PrivateNote") or _("QuickBooks {0}").format(record["Id"]),
		"accounts": rows,
		**qbo_fields(ctx, record),
	}
	return submit(doc, record)


def journal_entry(ctx, record: dict):
	if flt((record.get("TxnTaxDetail") or {}).get("TotalTax")) or any(
		flt((line.get("JournalEntryLineDetail") or {}).get("TaxAmount")) for line in record.get("Line") or []
	):
		# A journal with tax (GB, CA, AU) posts its tax on the tax account of the code, which the
		# journal lines do not carry (phase 10 review).
		raise ReviewNeeded(UNSUPPORTED, _("The journal has tax lines, so post it by hand."))
	rows = []
	for qbo_line in record.get("Line") or []:
		detail = qbo_line.get("JournalEntryLineDetail")
		if not detail:
			continue
		account = ledger_account(ctx, detail.get("AccountRef"))
		sign = 1 if detail.get("PostingType") == "Debit" else -1
		rows.append(
			line(
				ctx,
				account,
				sign * flt(qbo_line.get("Amount")),
				detail,
				party_of(ctx, detail.get("Entity"), account),
				record,
			)
		)
	return journal(ctx, record, rows)


def deposit(ctx, record: dict):
	"""A deposit moves payments out of Undeposited Funds, and other lines from their accounts."""
	bank = ledger_account(ctx, record.get("DepositToAccountRef"))
	if (record.get("TxnTaxDetail") or {}).get("TotalTax"):
		raise ReviewNeeded(
			UNSUPPORTED,
			_("A deposit line has tax, which the app does not post, so post the deposit by hand."),
		)
	rows = [line(ctx, bank, flt(record.get("TotalAmt")), record=record)]
	for qbo_line in record.get("Line") or []:
		detail = qbo_line.get("DepositLineDetail") or {}
		amount = flt(qbo_line.get("Amount"))
		if qbo_line.get("LinkedTxn"):
			rows.append(line(ctx, undeposited_account(ctx), -amount, detail, record=record))
			continue
		account = ledger_account(ctx, detail.get("AccountRef"))
		rows.append(line(ctx, account, -amount, detail, party_of(ctx, detail.get("Entity"), account), record))
	cash_back = record.get("CashBack") or {}
	if flt(cash_back.get("Amount")):
		rows.append(
			line(
				ctx,
				ledger_account(ctx, cash_back.get("AccountRef")),
				flt(cash_back["Amount"]),
				record=record,
			)
		)
	return journal(ctx, record, rows, "Bank Entry")


def purchase_entry(ctx, record: dict):
	"""A Purchase with account lines (or no vendor) is a Journal Entry: the lines are debits, and
	the bank or card account has the credit. A "Credit" purchase reverses the signs."""
	sign = -1 if record.get("Credit") else 1
	paid_from = ledger_account(ctx, record.get("AccountRef"))
	rows = [line(ctx, paid_from, -sign * flt(record.get("TotalAmt")), record=record)]
	for qbo_line in record.get("Line") or []:
		if qbo_line.get("DetailType") == ACCOUNT_EXPENSE:
			detail = qbo_line[ACCOUNT_EXPENSE]
			account = ledger_account(ctx, detail.get("AccountRef"))
		elif qbo_line.get("DetailType") == ITEM_EXPENSE:
			detail = qbo_line[ITEM_EXPENSE]
			item = ctx.require("Item", detail.get("ItemRef"))
			if frappe.get_cached_value("Item", item, "is_stock_item"):
				raise ReviewNeeded(
					UNSUPPORTED,
					_(
						"The expense buys a stock item with no supplier, which the app does not post, so post it by hand."
					),
				)
			account = item_expense_account(ctx, item)
		else:
			continue
		rows.append(
			line(
				ctx,
				account,
				sign * flt(qbo_line.get("Amount")),
				detail,
				party_of(ctx, record.get("EntityRef"), account),
				record,
			)
		)
	# The tax of the purchase (GST in AU and CA, phase 8): a debit on the tax account of each rate.
	# A TaxInclusive record has net line amounts too (recorded in phase 8), so the rows balance.
	from quickbooks_integration.mappers.transactions.tax import tax_rows

	_template, taxes = tax_rows(ctx, record, "Purchase")
	for tax in taxes:
		rows.append(line(ctx, tax["account_head"], sign * flt(tax["tax_amount"]), record=record))
	voucher = "Credit Card Entry" if record.get("PaymentType") == "CreditCard" else "Bank Entry"
	return journal(ctx, record, rows, voucher)


def item_expense_account(ctx, item: str) -> str:
	account = frappe.db.get_value("Item Default", {"parent": item, "company": ctx.company}, "expense_account")
	return account or frappe.get_cached_value("Company", ctx.company, "default_expense_account")


def transfer(ctx, record: dict):
	"""SPEC 6.2: Transfer and CreditCardPayment move money between two of the company's accounts."""
	return internal_transfer(ctx, record, record.get("FromAccountRef"), record.get("ToAccountRef"))


def credit_card_payment(ctx, record: dict):
	return internal_transfer(ctx, record, record.get("BankAccountRef"), record.get("CreditCardAccountRef"))


def internal_transfer(ctx, record: dict, from_ref, to_ref):
	"""SPEC 6.2: a Payment Entry of the type Internal Transfer. ERPNext checks only that the two
	accounts differ (`validate_internal_transfer_accounts`), so a card account is valid too."""
	from quickbooks_integration.engine.mapper import mark_inbound

	amount = money(record.get("Amount"))
	paid_from, paid_to = ledger_account(ctx, from_ref), ledger_account(ctx, to_ref)
	for account in (paid_from, paid_to):
		if (frappe.get_cached_value("Account", account, "account_currency") or ctx.currency) != ctx.currency:
			raise ReviewNeeded(
				UNSUPPORTED,
				_(
					"The transfer uses the account {0} in a second currency, which the app does not post, so post it by hand."
				).format(account),
			)
	from quickbooks_integration.engine.field_map import inbound_values

	# The inbound rows of the Field Map apply here too (D38, phase 10 review).
	doc = frappe.get_doc(
		inbound_values(
			"Payment Entry",
			{
				"doctype": "Payment Entry",
				"payment_type": "Internal Transfer",
				"company": ctx.company,
				"posting_date": record["TxnDate"],
				"paid_from": paid_from,
				"paid_to": paid_to,
				"paid_amount": amount,
				"received_amount": amount,
				"source_exchange_rate": 1,
				"target_exchange_rate": 1,
				"reference_no": record.get("DocNumber") or record["Id"],
				"reference_date": record["TxnDate"],
				"cost_center": default_cost_center(ctx),
				**dimensions(ctx, record),
				**qbo_fields(ctx, record),
			},
		)
	)
	check_closed_period(doc)
	mark_inbound(doc)
	doc.set_missing_values()
	doc.insert(set_name=insert_name(doc, None))
	doc.submit()
	return doc


def inventory_adjustment(ctx, record: dict):
	"""SPEC 6.2 (US): a quantity change becomes a Stock Reconciliation at the current valuation
	rate, with the QBO adjustment account as the difference account."""
	from erpnext.stock.utils import get_stock_balance

	target = warehouse(ctx)
	rows = []
	for qbo_line in record.get("Line") or []:
		detail = qbo_line.get("ItemAdjustmentLineDetail") or {}
		item = ctx.require("Item", detail.get("ItemRef"))
		qty, rate = get_stock_balance(item, target, record["TxnDate"], "23:59:59", with_valuation_rate=True)[
			:2
		]
		new_qty = flt(qty) + flt(detail.get("QtyDiff"))
		if new_qty < 0:
			raise ReviewNeeded(
				UNSUPPORTED,
				_(
					"The adjustment takes {0} below zero in ERPNext, so check the stock of the item, then try again."
				).format(item),
			)
		rows.append(
			{
				"item_code": item,
				"warehouse": target,
				"qty": new_qty,
				"valuation_rate": flt(rate),
				"allow_zero_valuation_rate": int(not rate),
			}
		)
	doc = {
		"doctype": "Stock Reconciliation",
		"purpose": "Stock Reconciliation",
		"company": ctx.company,
		"set_posting_time": 1,
		"posting_date": record["TxnDate"],
		"posting_time": "23:59:59",
		"expense_account": ledger_account(ctx, record.get("AdjustAccountRef")),
		"cost_center": default_cost_center(ctx),
		"items": rows,
		**qbo_fields(ctx, record),
	}
	return submit(doc, record)
