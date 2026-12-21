"""QBO Payment and BillPayment to Payment Entry (SPEC 6.2, P5-S17, P5-S18).

Each applied QBO line becomes a reference. A credit memo or vendor credit on the payment is a
reference to the return invoice with a negative amount. An unapplied amount stays on the
Payment Entry as an advance. A payment with no deposit account goes to Undeposited Funds.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import mark_inbound, ref_value
from quickbooks_integration.mappers.transactions.applied import apply_credits, for_payment_entry, references
from quickbooks_integration.mappers.transactions.base import (
	UNSUPPORTED,
	ExcludedRecord,
	ReviewNeeded,
	check_closed_period,
	check_party_currency,
	currency_of,
	customer_of,
	default_cost_center,
	dimensions,
	insert_name,
	ledger_account,
	money,
	qbo_fields,
)

UNDEPOSITED = "Undeposited Funds"


def undeposited_account(ctx) -> str:
	"""SPEC 5.5: a payment with no deposit account goes to Undeposited Funds."""
	name = frappe.db.get_value(
		"Account", {"company": ctx.company, "account_name": ("like", f"{UNDEPOSITED}%"), "is_group": 0}
	)
	if not name:
		raise ReviewNeeded(
			UNSUPPORTED,
			_(
				"The company has no Undeposited Funds account, so add one to its chart of accounts, then try again."
			),
		)
	return name


def invoice_account(
	refs: list[tuple[str, str, float]], party_type: str | None = None, party: str | None = None
) -> str | None:
	"""The A/R or A/P account of the invoices that a payment pays. An invoice posts to the account of
	its QBO reference (party_account.py), so its payment must use that account too. Invoices on two
	accounts cannot share one payment (phase 10 review)."""
	field = {"Sales Invoice": "debit_to", "Purchase Invoice": "credit_to"}
	accounts = {
		frappe.db.get_value(doctype, name, field[doctype])
		for doctype, name, _amount in refs
		if doctype in field
	}
	if accounts:
		# A journal that the payment pays has its own party account; it must be the same (round 3).
		# The line of the payment party gives it, not the first party line (phase 10 follow-up 3).
		line = {"party_type": party_type, "party": party} if party else {"party_type": ("is", "set")}
		accounts |= {
			frappe.db.get_value("Journal Entry Account", {"parent": name, **line}, "account")
			for doctype, name, _amount in refs
			if doctype == "Journal Entry"
		}
		accounts.discard(None)
	if len(accounts) > 1:
		raise ReviewNeeded(
			UNSUPPORTED, _("The payment pays invoices on two A/R or A/P accounts, so post it by hand.")
		)
	return accounts.pop() if accounts else None


def payment_entry(
	ctx,
	record: dict,
	payment_type: str,
	party_type: str,
	party: str,
	qbo_account_id: str | None,
	amount: float,
	refs: list[tuple[str, str, float]],
	name_from_record: bool = True,
	mode_of_payment: str | None = None,
):
	from erpnext.accounts.party import get_party_account

	bank = ledger_account(ctx, qbo_account_id) if qbo_account_id else undeposited_account(ctx)
	party_account = invoice_account(refs, party_type, party) or get_party_account(
		party_type, party, ctx.company
	)
	currency, rate = currency_of(ctx, record)
	if currency != ctx.currency:
		raise ReviewNeeded(
			UNSUPPORTED,
			_(
				"The payment is in the second currency {0}, which the app does not post, so post it by hand."
			).format(currency),
		)
	check_party_currency(ctx, party_type, party, currency)
	reference = record.get("PaymentRefNum") or record.get("DocNumber") or record["Id"]
	from quickbooks_integration.engine.field_map import inbound_values

	# The inbound rows of the Field Map apply to a payment too (D38, phase 10 review).
	doc = frappe.get_doc(
		inbound_values(
			"Payment Entry",
			{
				"doctype": "Payment Entry",
				"payment_type": payment_type,
				"company": ctx.company,
				"posting_date": record["TxnDate"],
				"party_type": party_type,
				"party": party,
				"paid_from": party_account if payment_type == "Receive" else bank,
				"paid_to": bank if payment_type == "Receive" else party_account,
				"paid_amount": money(amount),
				"received_amount": money(amount),
				"source_exchange_rate": rate,
				"target_exchange_rate": rate,
				"mode_of_payment": mode_of_payment,
				"reference_no": str(reference)[:140],
				"reference_date": record["TxnDate"],
				"cost_center": default_cost_center(ctx),
				**dimensions(ctx, record),
				"references": [
					{"reference_doctype": doctype, "reference_name": name, "allocated_amount": allocated}
					for doctype, name, allocated in refs
				],
				**qbo_fields(ctx, record),
			},
		)
	)
	check_closed_period(doc)
	mark_inbound(doc)
	doc.setup_party_account_field()
	doc.set_missing_values()
	doc.set_amounts()
	doc.insert(set_name=insert_name(doc, record.get("DocNumber") if name_from_record else None))
	doc.submit()
	return doc


def payment(ctx, record: dict):
	customer, _project = customer_of(ctx, record.get("CustomerRef"))
	if not money(record.get("TotalAmt")):
		return apply_zero_payment(ctx, record, "Receive", "Customer", customer)
	refs = references(ctx, record, "Receive", "Customer", customer)
	return payment_entry(
		ctx,
		record,
		"Receive",
		"Customer",
		customer,
		ref_value(record.get("DepositToAccountRef")),
		flt(record.get("TotalAmt")),
		for_payment_entry(refs),
		mode_of_payment=ctx.lookup("PaymentMethod", record.get("PaymentMethodRef")),
	)


def apply_zero_payment(ctx, record: dict, payment_type: str, party_type: str, party: str):
	"""A $0 QBO payment links credits to charges. A credit from before the copied history is left
	out, with the same amount off the charges; the outcome names what was left out."""
	from quickbooks_integration.mappers.transactions.applied import without_skipped

	skipped = []
	refs = references(ctx, record, payment_type, party_type, party, skipped=skipped)
	if skipped:
		refs = without_skipped(refs, skipped)
		if not refs:
			raise ExcludedRecord(
				_(
					"The QuickBooks payment only links credits from before the copied history, "
					"so it has nothing to post."
				)
			)
	result = apply_credits(ctx, record, party_type, party, refs)
	if skipped:
		frappe.msgprint(
			_("These credits are dated before the copied history, so ERPNext leaves them out: {0}.").format(
				", ".join(f"{t} {i} ({a})" for t, i, a in skipped)
			),
			alert=True,
		)
	return result


def bill_payment(ctx, record: dict):
	supplier = ctx.require("Vendor", record.get("VendorRef"))
	detail = record.get("CheckPayment") or record.get("CreditCardPayment") or {}
	account = ref_value(detail.get("BankAccountRef") or detail.get("CCAccountRef"))
	if not account and money(record.get("TotalAmt")):
		raise ReviewNeeded(
			UNSUPPORTED,
			_("The bill payment has no bank or card account, so add one in QuickBooks, then try again."),
		)
	if not money(record.get("TotalAmt")):
		return apply_zero_payment(ctx, record, "Pay", "Supplier", supplier)
	refs = references(ctx, record, "Pay", "Supplier", supplier)
	return payment_entry(
		ctx,
		record,
		"Pay",
		"Supplier",
		supplier,
		account,
		flt(record.get("TotalAmt")),
		for_payment_entry(refs),
	)
