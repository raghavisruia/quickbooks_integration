"""QBO Payment and BillPayment to Payment Entry (SPEC 6.2, P5-S17, P5-S18).

Each applied QBO line becomes a reference. A credit memo or vendor credit on the payment is a
reference to the return invoice with a negative amount. An unapplied amount stays on the
Payment Entry as an advance. A payment with no deposit account goes to Undeposited Funds.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.engine.mapper import mark_inbound, ref_value
from quickbooks_migrate_sync.mappers.transactions.applied import apply_credits, for_payment_entry, references
from quickbooks_migrate_sync.mappers.transactions.base import (
	UNSUPPORTED,
	ReviewNeeded,
	check_closed_period,
	check_party_currency,
	currency_of,
	customer_of,
	default_cost_center,
	dimensions,
	free_document_name,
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
		raise ReviewNeeded(UNSUPPORTED, _("The company has no Undeposited Funds account for this payment."))
	return name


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
	party_account = get_party_account(party_type, party, ctx.company)
	currency, rate = currency_of(ctx, record)
	if currency != ctx.currency:
		raise ReviewNeeded(
			UNSUPPORTED, _("A payment in {0} needs the multi-currency rules of phase 8.").format(currency)
		)
	check_party_currency(ctx, party_type, party, currency)
	reference = record.get("PaymentRefNum") or record.get("DocNumber") or record["Id"]
	doc = frappe.get_doc(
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
		}
	)
	check_closed_period(doc)
	mark_inbound(doc)
	doc.setup_party_account_field()
	doc.set_missing_values()
	doc.set_amounts()
	doc.insert(
		set_name=free_document_name("Payment Entry", record.get("DocNumber")) if name_from_record else None
	)
	doc.submit()
	return doc


def payment(ctx, record: dict):
	customer, _project = customer_of(ctx, record.get("CustomerRef"))
	refs = references(ctx, record, "Receive", "Customer", customer)
	if not money(record.get("TotalAmt")):
		return apply_credits(ctx, record, "Customer", customer, refs)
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


def bill_payment(ctx, record: dict):
	supplier = ctx.require("Vendor", record.get("VendorRef"))
	detail = record.get("CheckPayment") or record.get("CreditCardPayment") or {}
	account = ref_value(detail.get("BankAccountRef") or detail.get("CCAccountRef"))
	if not account and money(record.get("TotalAmt")):
		raise ReviewNeeded(UNSUPPORTED, _("The bill payment has no bank or card account."))
	refs = references(ctx, record, "Pay", "Supplier", supplier)
	if not money(record.get("TotalAmt")):
		return apply_credits(ctx, record, "Supplier", supplier, refs)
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
