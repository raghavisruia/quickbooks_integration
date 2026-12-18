"""The documents that a QBO Payment or BillPayment applies to (SPEC 6.2, 7.5, P5-S17).

Each applied QBO line becomes a reference. A credit memo or vendor credit is a reference to the
return invoice with a negative amount. A Journal Entry (a history entry, or an opening entry of a
transaction that was open on the opening date, record map entity "Opening") gets its direction
from its party line: when the party owes on it, it is a positive reference; when it is a credit,
it is a negative reference. A Payment Entry cannot take a negative Journal Entry reference, so in
a Payment Entry the Journal Entry credit stays open and the other allocations go down by the same
amount: the party balance is right, and the user matches the advance in Payment Reconciliation.
A QBO payment with a zero total only applies credits, so it becomes a Journal Entry that settles
the documents against each other. The line of a credit Journal Entry has no reference there
either, because ERPNext takes a Journal Entry reference only on the side that settles it.
"""

import re

import frappe
from frappe import _

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import ref_value
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.mappers.transactions.base import (
	UNSUPPORTED,
	DocumentMissing,
	ExcludedRecord,
	ReviewNeeded,
	check_party_currency,
	currency_of,
	money,
)

# QBO linked transaction type: (ERPNext doctype, sign of the allocation).
LINKED = {
	"Invoice": ("Sales Invoice", 1),
	"CreditMemo": ("Sales Invoice", -1),
	"Bill": ("Purchase Invoice", 1),
	"VendorCredit": ("Purchase Invoice", -1),
	"JournalEntry": ("Journal Entry", 1),
}


CREDIT_TYPES = ("CreditMemo", "VendorCredit")


def references(
	ctx, record: dict, payment_type: str, party_type: str, party: str, skipped: list | None = None
) -> list[tuple[str, str, float]]:
	"""(doctype, name, allocated amount) for each applied QBO line. A credit Journal Entry has a
	negative amount (see `for_payment_entry`).

	With `skipped` (a $0 payment only), a credit that never came to ERPNext because it is dated
	before the copied history is left out, and its amount goes into `skipped`: a $0 payment moves
	no money, so the balances stay right (mock cycle, Mould payment #196)."""
	side = "receivable" if payment_type == "Receive" else "payable"
	qbo_party = ref_value(record.get("CustomerRef") or record.get("VendorRef"))
	rows = []
	for line in record.get("Line") or []:
		for link in line.get("LinkedTxn") or []:
			doctype, sign = LINKED.get(link.get("TxnType"), (None, 0))
			if not doctype:
				raise ReviewNeeded(
					UNSUPPORTED,
					_(
						"A payment line applies to a {0}, which the app does not post, so post the payment by hand."
					).format(type_label(link.get("TxnType")).lower()),
				)
			amount = money(line.get("Amount"))
			row = record_map.find(ctx.connection.name, link["TxnType"], link["TxnId"])
			openings = [] if row else opening_rows(ctx, side, link["TxnId"], qbo_party)
			if (row and row.status == "In Review") or any(o.status == "In Review" for o in openings):
				raise ReviewNeeded(
					UNSUPPORTED,
					_(
						"{0} {1} of this payment is in review, so resolve that item first, then try again."
					).format(type_label(link["TxnType"]), link["TxnId"]),
				)
			if row and row.status == "Synced" and row.document_name:
				if doctype == "Journal Entry":
					rows += journal_references([row.document_name], amount, party_type, party, payment_type)
				else:
					rows.append((doctype, row.document_name, sign * amount))
			elif openings:
				entries = [o.document_name for o in openings]
				rows += journal_references(entries, amount, party_type, party, payment_type)
			elif skipped is not None and link["TxnType"] in CREDIT_TYPES and before_history(ctx, link):
				skipped.append((link["TxnType"], link["TxnId"], amount))
			else:
				# Not review: a later run tries the payment again after its document posts.
				frappe.throw(
					_("{0} {1} of this payment is not in ERPNext yet, so the payment waits for it.").format(
						type_label(link["TxnType"]), link["TxnId"]
					),
					title=_("Document Missing"),
					exc=DocumentMissing,
				)
	return rows


def before_history(ctx, link: dict) -> bool:
	"""True when the linked QBO credit is dated before the history start, so the move never copies it."""
	from frappe.utils import getdate

	from quickbooks_integration.api.client import QuickBooksClient

	start = ctx.connection.get("history_start_date")
	if not start:
		return False
	try:
		credit = QuickBooksClient(ctx.connection.name).get(link["TxnType"], link["TxnId"])[link["TxnType"]]
	except Exception:
		return False
	return bool(credit.get("TxnDate")) and getdate(credit["TxnDate"]) < getdate(start)


def without_skipped(refs: list, skipped: list) -> list:
	"""Pure: take the skipped credits off the charges, from the last one, so the lines still add up
	to zero. A charge that goes to zero is left out."""
	left = money(sum(amount for _type, _id, amount in skipped))
	out = []
	for doctype, name, allocated in reversed(refs):
		if left and allocated > 0:
			part = min(allocated, left)
			allocated, left = money(allocated - part), money(left - part)
		if money(allocated):
			out.append((doctype, name, allocated))
	return list(reversed(out))


def journal_references(
	entries: list[str], amount: float, party_type: str, party: str, payment_type: str
) -> list:
	"""Spread the line amount over the Journal Entries of one QBO transaction and party, with the
	sign of what the party owes on each. A debit entry takes at most what is still outstanding on
	it (the payment ledger); a settled entry is skipped. An entry with nothing for the party is an
	error."""
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_outstanding_on_journal_entry

	result, remaining = [], amount
	for n, entry in enumerate(entries):
		owed = owed_on(entry, party_type, party, payment_type)
		if not money(owed):
			frappe.throw(
				_(
					"The Journal Entry {0} has no amount for {1}, so post the payment by hand, then link it."
				).format(entry, party),
				title=_("Party Missing"),
			)
		available = (
			abs(owed) if owed < 0 else abs(get_outstanding_on_journal_entry(entry, party_type, party)[0] or 0)
		)
		if not money(available) and n < len(entries) - 1:
			continue
		part = remaining if n == len(entries) - 1 else min(remaining, available)
		result.append(("Journal Entry", entry, part if owed > 0 else -part))
		remaining = money(remaining - part)
		if not remaining:
			break
	return result


def opening_rows(ctx, side: str, qbo_id: str, qbo_party: str | None) -> list:
	"""The record map rows of the opening entries of one QBO transaction and party. The key is
	"aging-<side>-<type>-<id>-<party>[-<n>]" (migrate/opening_parties.party_rows)."""
	pattern = re.compile(rf"^aging-{side}-[^-]+-{re.escape(str(qbo_id))}-{re.escape(str(qbo_party))}(-\d+)?$")
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={
			"connection": ctx.connection.name,
			"qbo_entity": "Opening",
			"qbo_id": ("like", f"aging-{side}-%-{qbo_id}-{qbo_party}%"),
			"status": ("in", ("Synced", "In Review")),
		},
		fields=["qbo_id", "status", "document_name"],
	)
	rows = [row for row in rows if pattern.match(row.qbo_id)]
	# "-10" must come after "-2", as in party_rows: sort on the number of the row.
	return sorted(rows, key=lambda row: int((pattern.match(row.qbo_id).group(1) or "-1")[1:]))


def owed_on(entry: str, party_type: str, party: str, payment_type: str) -> float:
	"""What the party owes on a submitted Journal Entry: a receivable debit for a customer payment,
	a payable credit for a bill payment. A negative value is a credit of the party. Only the lines
	on the party account with no reference count, as ERPNext takes only those as a reference
	(`validate_journal_entry`). An entry whose party lines all have a reference goes to review."""
	from erpnext.accounts.party import get_party_account

	company = frappe.db.get_value("Journal Entry", entry, "company")
	lines = frappe.get_all(
		"Journal Entry Account",
		filters={"parent": entry, "party_type": party_type, "party": party, "docstatus": 1},
		fields=["account", "reference_type", "debit_in_account_currency", "credit_in_account_currency"],
	)
	account = get_party_account(party_type, party, company)
	free = [
		r
		for r in lines
		if r.account == account and r.reference_type in (None, "", "Sales Order", "Purchase Order")
	]
	if lines and not free:
		raise ReviewNeeded(
			UNSUPPORTED,
			_("The Journal Entry {0} has no open line on {1} for {2}, so post the payment by hand.").format(
				entry, account, party
			),
		)
	net = sum(r.debit_in_account_currency - r.credit_in_account_currency for r in free)
	return net if payment_type == "Receive" else -net


def for_payment_entry(rows: list) -> list:
	"""A Payment Entry cannot take a negative Journal Entry reference, so the Journal Entry credit
	stays open and the other allocations go down by the same amount."""
	unallocated = sum(
		-allocated for doctype, _name, allocated in rows if doctype == "Journal Entry" and allocated < 0
	)
	result = []
	for doctype, name, allocated in rows:
		if doctype == "Journal Entry" and allocated < 0:
			continue
		cut = min(allocated, unallocated) if allocated > 0 else 0
		unallocated -= cut
		if money(allocated - cut):
			result.append((doctype, name, money(allocated - cut)))
	return result


def apply_credits(ctx, record: dict, party_type: str, party: str, refs: list):
	"""A QBO payment with a zero total applies credits to documents. ERPNext refuses a Payment Entry
	with no paid amount, so a Journal Entry with two party lines settles them against each other."""
	from erpnext.accounts.party import get_party_account

	from quickbooks_integration.mappers.transactions.journals import journal, line

	if not refs:
		raise ExcludedRecord(_("The QuickBooks payment has a zero total and applies no document."))
	check_party_currency(ctx, party_type, party, currency_of(ctx, record)[0])
	if money(sum(allocated for _doctype, _name, allocated in refs)):
		raise ReviewNeeded(
			UNSUPPORTED,
			_("The payment has a zero total, but its lines do not add up to zero, so post it by hand."),
		)
	account = get_party_account(party_type, party, ctx.company)
	# A customer's invoice is a debit on the receivable, so applying to it is a credit.
	sign = -1 if party_type == "Customer" else 1
	rows = []
	for doctype, name, allocated in refs:
		row = line(
			ctx, account, sign * allocated, party={"party_type": party_type, "party": party}, record=record
		)
		# ERPNext takes a Journal Entry reference only on the side that settles it, so the line of a
		# credit entry has no reference: the user matches it in Payment Reconciliation.
		if not (doctype == "Journal Entry" and allocated < 0):
			row.update({"reference_type": doctype, "reference_name": name})
		rows.append(row)
	return journal(ctx, record, rows, remark=_("QuickBooks credit applied ({0})").format(record["Id"]))
