"""ERPNext purchase documents to QBO (SPEC 6.2, outbound): Bill, VendorCredit, Purchase, and
PurchaseOrder. A US bill has no sales tax, so a purchase tax row becomes an account line on the
tax account. In other regions the tax goes as an override (D35)."""

from frappe import _
from frappe.utils import flt

from quickbooks_integration.mappers.outbound.lines import account_line, expense_lines, tax_override
from quickbooks_integration.mappers.outbound.refs import UNSUPPORTED, OutboundReview, base_fields, money
from quickbooks_integration.mappers.outbound.stock import check_stock


def entity_of(doc) -> str:
	if doc.doctype == "Purchase Order":
		return "PurchaseOrder"
	if doc.get("is_return"):
		return "VendorCredit"
	return "Purchase" if doc.get("is_paid") else "Bill"


def purchase_lines(ctx, doc) -> tuple[list[dict], dict]:
	"""(lines, tax fields) of a purchase document."""
	if flt(doc.get("discount_amount")):
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"The document has a discount, and the QuickBooks discount account is not known, so post it by hand."
			),
		)
	if doc.get("is_return") and doc.get("is_paid"):
		# The refund went to the bank in ERPNext; a QBO VendorCredit would be an open credit
		# (phase 10 review).
		raise OutboundReview(
			UNSUPPORTED, _("The debit note is paid, so post the refund in QuickBooks by hand.")
		)
	if flt(doc.get("write_off_amount")) and not doc.get("is_paid"):
		raise OutboundReview(UNSUPPORTED, _("The bill has a write-off, so post it in QuickBooks by hand."))
	if any(row.get("included_in_print_rate") for row in doc.get("taxes") or []):
		# The row amounts already hold the tax: it would go two times (round 3 of phase 7).
		raise OutboundReview(
			UNSUPPORTED,
			_("The tax is included in the item rates, so post the document in QuickBooks by hand."),
		)
	check_stock(ctx, doc)
	if not ctx.us:
		tax, code = tax_override(ctx, doc, "Purchase")
		return expense_lines(ctx, doc, code), tax
	lines = expense_lines(ctx, doc)
	for row in doc.get("taxes") or []:
		if not money(row.tax_amount):
			continue
		if (
			row.get("category") in ("Valuation", "Valuation and Total")
			or row.get("add_deduct_tax") == "Deduct"
		):
			# ERPNext puts a valuation charge in the stock value, and a QBO line cannot deduct.
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"The tax row {0} is a valuation or a deduction, so post the document in QuickBooks by hand."
				).format(row.idx),
			)
		lines.append(account_line(ctx, row.account_head, row.tax_amount, row.description))
	return lines, {}


def bill(ctx, doc) -> dict:
	lines, tax = purchase_lines(ctx, doc)
	payload = {
		**base_fields(ctx, doc),
		"VendorRef": ctx.ref("Supplier", doc.supplier),
		"Line": lines,
		**tax,
	}
	if doc.get("due_date"):
		payload["DueDate"] = str(doc.due_date)
	return payload


def vendor_credit(ctx, doc) -> dict:
	lines, tax = purchase_lines(ctx, doc)
	return {**base_fields(ctx, doc), "VendorRef": ctx.ref("Supplier", doc.supplier), "Line": lines, **tax}


def purchase(ctx, doc) -> dict:
	"""A paid purchase invoice is a QBO Purchase from its bank or cash account. A Purchase takes the
	party in EntityRef (recorded in phase 7)."""
	lines, tax = purchase_lines(ctx, doc)
	if not doc.get("cash_bank_account"):
		raise OutboundReview(
			UNSUPPORTED, _("The paid purchase invoice has no Cash/Bank Account, so set one, then try again.")
		)
	if abs(flt(doc.get("outstanding_amount"))) > 0.005 or flt(doc.get("write_off_amount")):
		# A QBO Purchase is paid in full; a part-paid invoice is a Bill and a payment.
		raise OutboundReview(
			UNSUPPORTED,
			_("The purchase invoice is not paid in full, so post it in QuickBooks as a bill and a payment."),
		)
	return {
		**base_fields(ctx, doc),
		"PaymentType": "Cash",
		"AccountRef": ctx.ref("Account", doc.cash_bank_account),
		"EntityRef": {**ctx.ref("Supplier", doc.supplier), "type": "Vendor"},
		"Line": lines,
		**tax,
	}


def purchase_order(ctx, doc) -> dict:
	lines, tax = purchase_lines(ctx, doc)
	return {
		**base_fields(ctx, doc, "transaction_date"),
		"VendorRef": ctx.ref("Supplier", doc.supplier),
		"Line": lines,
		**tax,
	}


BUILDERS = {
	"Bill": bill,
	"VendorCredit": vendor_credit,
	"Purchase": purchase,
	"PurchaseOrder": purchase_order,
}
