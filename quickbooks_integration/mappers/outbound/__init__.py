"""The outbound mappers (SPEC 6, 7.4): which QBO entity an ERPNext document becomes, and the
builder of its payload. SPEC 6.3 lists what QBO cannot represent: a document with a ledger effect
goes to review, and a document with no QBO form and no ledger effect is Excluded with a reason.
"""

from frappe import _, _lt

from quickbooks_integration.mappers.outbound import journals, masters, payments, purchases, sales
from quickbooks_integration.mappers.outbound.refs import UNSUPPORTED, OutboundReview

TRANSACTION_DOCTYPES = (
	"Sales Invoice",
	"Purchase Invoice",
	"Payment Entry",
	"Journal Entry",
	"Quotation",
	"Purchase Order",
	"Stock Reconciliation",
	"Stock Entry",
)
MASTER_DOCTYPES = tuple(masters.ENTITIES)
# A ledger effect that QBO cannot represent: the document goes to review (SPEC 6.3).
REVIEW_DOCTYPES = {
	"Delivery Note": _lt("QuickBooks moves stock on the invoice, so a delivery note has no QuickBooks form."),
	"Purchase Receipt": _lt(
		"QuickBooks moves stock on the bill, so a purchase receipt has no QuickBooks form."
	),
	"Asset": _lt("QuickBooks has no asset documents, so post the asset in QuickBooks by hand."),
	"Asset Capitalization": _lt(
		"QuickBooks has no asset documents, so post the asset in QuickBooks by hand."
	),
	"Asset Value Adjustment": _lt(
		"QuickBooks has no asset documents, so post the asset in QuickBooks by hand."
	),
	"Landed Cost Voucher": _lt(
		"QuickBooks has no landed cost documents, so post the cost in QuickBooks by hand."
	),
	"Subcontracting Receipt": _lt(
		"QuickBooks has no manufacturing documents, so post it in QuickBooks by hand."
	),
}
# No QBO form and no ledger effect: Excluded with a reason (SPEC 6.3, D23).
EXCLUDED_DOCTYPES = {
	"Sales Order": _lt("QuickBooks has no sales orders, and a sales order has no ledger effect."),
	"Material Request": _lt(
		"QuickBooks has no material requests, and a material request has no ledger effect."
	),
	"Supplier Quotation": _lt("QuickBooks has no supplier quotations, and they have no ledger effect."),
	"Work Order": _lt("QuickBooks has no work orders, and a work order has no ledger effect."),
}
BUILDERS = {**sales.BUILDERS, **purchases.BUILDERS, **payments.BUILDERS, **journals.BUILDERS}
# Stock Entry purposes that QBO can keep as a quantity adjustment (US only).
ADJUSTMENTS = ("Material Receipt", "Material Issue")  # a receipt goes to review in the builder


def entity_of(doc) -> str:
	"""The QBO entity of an outbound document. A case that QBO cannot represent raises OutboundReview."""
	if doc.doctype in masters.ENTITIES:
		return masters.ENTITIES[doc.doctype]
	if doc.doctype == "Sales Invoice":
		return sales.entity_of(doc)
	if doc.doctype == "Quotation":
		if doc.quotation_to != "Customer":
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"The quotation is for a lead, and QuickBooks takes quotes for customers only, so make it for a customer."
				),
			)
		return "Estimate"
	if doc.doctype in ("Purchase Invoice", "Purchase Order"):
		return purchases.entity_of(doc)
	if doc.doctype == "Payment Entry":
		return payments.entity_of(doc)
	if doc.doctype == "Journal Entry":
		return "JournalEntry"
	if doc.doctype == "Stock Reconciliation":
		return "InventoryAdjustment"
	if doc.doctype == "Stock Entry":
		if doc.purpose not in ADJUSTMENTS:
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"QuickBooks keeps one location, so post a stock entry of type {0} in QuickBooks by hand."
				).format(_(doc.purpose)),
			)
		return "InventoryAdjustment"
	raise OutboundReview(
		UNSUPPORTED,
		_("QuickBooks has no form for a {0}, so post it in QuickBooks by hand.").format(_(doc.doctype)),
	)


def build(ctx, entity: str, doc) -> dict:
	from quickbooks_integration.engine.field_map import apply_outbound

	if doc.doctype in masters.ENTITIES:
		payload = masters.BUILDERS[entity](ctx, doc)
	elif doc.doctype == "Stock Entry":
		payload = journals.stock_entry(ctx, doc)
	else:
		payload = BUILDERS[entity](ctx, doc)
	# The outbound rows of the Field Map (D38).
	return apply_outbound(ctx.connection.name, entity, doc, payload)
