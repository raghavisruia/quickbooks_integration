"""The stock check of an outbound invoice or bill.

QBO moves the stock of each stock item line: on an invoice, and on a bill when the company does not
use item receipts. So a document may go to QBO only when ERPNext moves the same stock, on the
document itself or on its delivery note or purchase receipt.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.mappers.outbound.refs import UNSUPPORTED, OutboundReview

# The fields that link an invoice row with the document that moves its stock.
LINKS = {
	"Sales Invoice": frappe._dict(
		note="Delivery Note",
		note_field="delivery_note",
		row_field="si_detail",
		order="Sales Order Item",
		order_field="so_detail",
		moved_field="delivered_qty",
	),
	"Purchase Invoice": frappe._dict(
		note="Purchase Receipt",
		note_field="purchase_receipt",
		row_field="purchase_invoice_item",
		order="Purchase Order Item",
		order_field="po_detail",
		moved_field="received_qty",
	),
}
# The mark on a review item that waits for a delivery note or a purchase receipt.
WAITS = "waits_for_stock"


def check_stock(ctx, doc) -> None:
	link = LINKS.get(doc.doctype)
	if not link:
		return
	if doc.doctype == "Purchase Invoice" and ctx.connection.get("stock_on_item_receipt"):
		check_item_receipt(doc)
		return
	if doc.get("packed_items"):
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"The invoice has a Product Bundle, and QuickBooks would not move the stock of its items, so post it in QuickBooks by hand."
			),
		)
	if doc.get("update_stock"):
		return
	for row in doc.items:
		if is_stock_row(row) and not stock_moved(doc, row, link):
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"Row {0} moves stock in QuickBooks but not in ERPNext, so submit the {1} for it. The app then sends the document."
				).format(row.idx, _(link.note)),
				**{WAITS: 1},
			)


def check_item_receipt(doc) -> None:
	"""QBO receives stock on an item receipt, which its API does not have."""
	if doc.get("update_stock") and any(is_stock_row(row) for row in doc.items):
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"The document moves stock, and QuickBooks receives stock on an item receipt that the app cannot make, so post the item receipt and the bill in QuickBooks by hand."
			),
		)


def is_stock_row(row) -> bool:
	return bool(row.item_code and frappe.get_cached_value("Item", row.item_code, "is_stock_item"))


def stock_moved(doc, row, link) -> bool:
	order = row.get(link.order_field)
	if row.get("delivered_by_supplier") or (
		order
		and doc.doctype == "Purchase Invoice"
		and frappe.db.get_value(link.order, order, "delivered_by_supplier")
	):
		# A drop shipment: the QBO bill adds the stock that the QBO invoice takes.
		return True
	note = row.get(link.note_field)
	if note and bool(frappe.db.get_value(link.note, note, "is_return")) == bool(doc.get("is_return")):
		# A credit note keeps the link to the first delivery, which is no return of the stock.
		return True
	if abs(total(f"{link.note} Item", link.row_field, row.name)) >= abs(flt(row.stock_qty or row.qty)):
		return True
	if not order or doc.get("is_return"):
		return False
	moved = flt(frappe.db.get_value(link.order, order, link.moved_field))
	return moved >= total(f"{doc.doctype} Item", link.order_field, order)


def total(doctype: str, field: str, value: str) -> float:
	"""The quantity of the submitted rows with this link."""
	table = frappe.qb.DocType(doctype)
	rows = (
		frappe.qb.from_(table)
		.select(table.qty)
		.where((table[field] == value) & (table.docstatus == 1))
		.run(pluck=True)
	)
	return sum(flt(qty) for qty in rows)


def invoices_of(note) -> set[str]:
	"""The invoices that a submitted delivery note or purchase receipt can release."""
	doctype = next(name for name, link in LINKS.items() if link.note == note.doctype)
	link = LINKS[doctype]
	direct, order_link = {
		"Delivery Note": ("against_sales_invoice", "so_detail"),
		"Purchase Receipt": ("purchase_invoice", "purchase_order_item"),
	}[note.doctype]
	names = {row.get(direct) for row in note.items if row.get(direct)}
	orders = [row.get(order_link) for row in note.items if row.get(order_link)]
	if orders:
		names.update(
			frappe.get_all(
				f"{doctype} Item",
				filters={link.order_field: ("in", orders), "docstatus": 1},
				pluck="parent",
			)
		)
	return names


def release(connection, note) -> None:
	"""A submitted delivery note or purchase receipt moved the stock: send the invoices that waited."""
	from quickbooks_integration.engine.outbound import CREATE, IN_REVIEW, queue, row_of

	doctype = "Sales Invoice" if note.doctype == "Delivery Note" else "Purchase Invoice"
	for name in sorted(invoices_of(note)):
		if not waits(connection.name, doctype, name):
			continue
		doc = frappe.get_doc(doctype, name)
		row = row_of(connection.name, doc)
		if row and row.status == IN_REVIEW and not row.qbo_id and doc.docstatus == 1:
			queue(connection, doc, row, CREATE)


def waits(connection: str, doctype: str, name: str) -> bool:
	details = frappe.get_all(
		"QuickBooks Review Item",
		filters={
			"connection": connection,
			"document_type": doctype,
			"document_name": name,
			"direction": "Outbound",
			"status": "Open",
		},
		pluck="detail",
	)
	return any(frappe.parse_json(detail or "{}").get(WAITS) for detail in details)
