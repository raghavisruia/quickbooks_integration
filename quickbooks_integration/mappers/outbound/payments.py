"""ERPNext Payment Entries to QBO (SPEC 6.2, outbound): Payment, BillPayment, and Transfer.

The link between a payment and an invoice is set from the payment (SPEC 5.5). An unallocated amount
stays on the payment, as an advance (unapplied) in QBO.
"""

import frappe
from frappe import _

from quickbooks_integration.mappers.outbound.refs import (
	MISSING_MAPPING,
	UNSUPPORTED,
	OutboundReview,
	base_fields,
	money,
)

# The QBO entity that each referenced ERPNext document became, for the LinkedTxn type.
LINKABLE = {"Sales Invoice": ("Invoice", "CreditMemo"), "Purchase Invoice": ("Bill", "VendorCredit")}


def entity_of(doc) -> str:
	if doc.payment_type == "Internal Transfer":
		return "Transfer"
	if doc.payment_type == "Receive" and doc.party_type == "Customer":
		return "Payment"
	if doc.payment_type == "Pay" and doc.party_type == "Supplier":
		return "BillPayment"
	raise OutboundReview(
		UNSUPPORTED,
		_("A payment of type {0} to a {1} has no QuickBooks form, so post it in QuickBooks by hand.").format(
			_(doc.payment_type), _(doc.party_type)
		),
	)


def linked_lines(ctx, doc) -> list[dict]:
	lines = []
	for row in doc.get("references") or []:
		if not money(row.allocated_amount):
			continue
		types = LINKABLE.get(row.reference_doctype)
		if not types:
			raise OutboundReview(
				UNSUPPORTED,
				_("A payment against a {0} has no QuickBooks link, so post it in QuickBooks by hand.").format(
					_(row.reference_doctype)
				),
			)
		target = frappe.db.get_value(
			"QuickBooks Record Map",
			{
				"connection": ctx.connection.name,
				"document_type": row.reference_doctype,
				"document_name": row.reference_name,
				"qbo_entity": ("in", types),
				"qbo_id": ("is", "set"),
			},
			["qbo_entity", "qbo_id"],
			as_dict=True,
		)
		if not target:
			raise OutboundReview(
				MISSING_MAPPING,
				_("{0} {1} is not in QuickBooks yet, so the payment waits for it.").format(
					_(row.reference_doctype), row.reference_name
				),
			)
		lines.append(
			{
				"Amount": abs(money(row.allocated_amount)),
				"LinkedTxn": [{"TxnId": target.qbo_id, "TxnType": target.qbo_entity}],
			}
		)
	return lines


def fields(ctx, doc) -> dict:
	check_payment(ctx, doc)
	base = base_fields(ctx, doc)
	base.pop("DocNumber")
	return {**base, "TotalAmt": abs(money(doc.paid_amount))}


def check_payment(ctx, doc) -> None:
	"""SPEC 6.3: QBO keeps no deduction on a payment, and a payment in a second currency goes to
	review (a Payment Entry has no currency field, so the account currencies decide)."""
	if doc.get("deductions") or doc.get("taxes"):
		raise OutboundReview(
			UNSUPPORTED,
			_("The payment has a deduction, a write-off, or a tax, so post it in QuickBooks by hand."),
		)
	company = frappe.get_cached_value("Company", doc.company, "default_currency")
	for field in ("paid_from_account_currency", "paid_to_account_currency"):
		if doc.get(field) and doc.get(field) != company:
			raise OutboundReview(
				UNSUPPORTED,
				_("The payment uses the second currency {0}, so post it in QuickBooks by hand.").format(
					doc.get(field)
				),
			)


def payment(ctx, doc) -> dict:
	return {
		**fields(ctx, doc),
		"CustomerRef": ctx.ref("Customer", doc.party),
		"PaymentRefNum": (doc.reference_no or doc.name)[:21],
		"DepositToAccountRef": ctx.ref("Account", doc.paid_to),
		"Line": linked_lines(ctx, doc),
	}


def bill_payment(ctx, doc) -> dict:
	return {
		**fields(ctx, doc),
		"DocNumber": doc.name[:21],
		"VendorRef": ctx.ref("Supplier", doc.party),
		**pay_type(ctx, doc.paid_from),
		"Line": linked_lines(ctx, doc),
	}


def pay_type(ctx, account: str) -> dict:
	"""A bill paid from a credit card account is a CreditCard payment in QBO, else a Check."""
	if frappe.get_cached_value("Account", account, "root_type") == "Liability":
		return {"PayType": "CreditCard", "CreditCardPayment": {"CCAccountRef": ctx.ref("Account", account)}}
	return {"PayType": "Check", "CheckPayment": {"BankAccountRef": ctx.ref("Account", account)}}


def transfer(ctx, doc) -> dict:
	check_payment(ctx, doc)
	base = base_fields(ctx, doc)
	return {
		"TxnDate": base["TxnDate"],
		"PrivateNote": base["PrivateNote"],
		"FromAccountRef": ctx.ref("Account", doc.paid_from),
		"ToAccountRef": ctx.ref("Account", doc.paid_to),
		"Amount": abs(money(doc.paid_amount)),
	}


BUILDERS = {"Payment": payment, "BillPayment": bill_payment, "Transfer": transfer}
