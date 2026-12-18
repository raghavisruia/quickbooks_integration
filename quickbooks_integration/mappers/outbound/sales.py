"""ERPNext sales documents to QBO (SPEC 6.2, outbound): Invoice, SalesReceipt, CreditMemo,
RefundReceipt, and Estimate. Each payload carries the ERPNext tax as an override (D35)."""

from frappe import _
from frappe.utils import flt

from quickbooks_integration.mappers.outbound.lines import sales_lines, tax_override
from quickbooks_integration.mappers.outbound.refs import UNSUPPORTED, OutboundReview, base_fields
from quickbooks_integration.mappers.outbound.stock import check_stock


def entity_of(doc) -> str:
	"""A POS invoice is paid at once: a SalesReceipt, or a RefundReceipt for a return."""
	if doc.get("is_return"):
		return "RefundReceipt" if doc.get("is_pos") else "CreditMemo"
	return "SalesReceipt" if doc.get("is_pos") else "Invoice"


def sales_payload(ctx, doc, date_field: str = "posting_date") -> dict:
	if flt(doc.get("discount_amount")):
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"The document has a discount, and the QuickBooks discount account is not known, so post it by hand."
			),
		)
	if flt(doc.get("write_off_amount")) and not doc.get("is_pos"):
		# ERPNext closes the invoice with the write-off; QBO would keep the balance open (phase 10).
		raise OutboundReview(UNSUPPORTED, _("The invoice has a write-off, so post it in QuickBooks by hand."))
	check_stock(ctx, doc)
	base = base_fields(ctx, doc, date_field)
	customer = ctx.ref("Customer", doc.get("customer") or doc.get("party_name"))
	tax, code = tax_override(ctx, doc, "Sales")
	return {
		**base,
		"CustomerRef": customer,
		"Line": sales_lines(ctx, doc, code),
		**tax,
	}


def invoice(ctx, doc) -> dict:
	payload = sales_payload(ctx, doc)
	if doc.get("due_date"):
		payload["DueDate"] = str(doc.due_date)
	return payload


def credit_memo(ctx, doc) -> dict:
	return sales_payload(ctx, doc)


def deposit_account(ctx, doc) -> dict:
	"""The account where the money of a POS invoice went. QBO keeps one deposit account and a paid
	total, so a split payment, a part payment, or a write-off goes to review (round 1 of phase 7)."""
	payments = [row for row in doc.get("payments") or [] if flt(row.amount)]
	if not payments:
		raise OutboundReview(UNSUPPORTED, _("The POS invoice has no payment row, so add the payment."))
	if len({row.account for row in payments}) > 1:
		raise OutboundReview(
			UNSUPPORTED,
			_("The POS invoice was paid into more than one account, so post it in QuickBooks by hand."),
		)
	if abs(flt(doc.get("outstanding_amount"))) > 0.005 or flt(doc.get("write_off_amount")):
		raise OutboundReview(
			UNSUPPORTED,
			_("The POS invoice is not paid in full, so post it in QuickBooks as an invoice and a payment."),
		)
	return ctx.ref("Account", payments[0].account)


def sales_receipt(ctx, doc) -> dict:
	return {**sales_payload(ctx, doc), "DepositToAccountRef": deposit_account(ctx, doc)}


def refund_receipt(ctx, doc) -> dict:
	return {**sales_payload(ctx, doc), "DepositToAccountRef": deposit_account(ctx, doc)}


def estimate(ctx, doc) -> dict:
	payload = sales_payload(ctx, doc, "transaction_date")
	if doc.get("valid_till"):
		payload["ExpirationDate"] = str(doc.valid_till)
	return payload


BUILDERS = {
	"Invoice": invoice,
	"SalesReceipt": sales_receipt,
	"CreditMemo": credit_memo,
	"RefundReceipt": refund_receipt,
	"Estimate": estimate,
}
