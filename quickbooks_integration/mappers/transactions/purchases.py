"""QBO purchase transactions to ERPNext (SPEC 6.2): Bill, VendorCredit, Purchase, PurchaseOrder.

A Purchase with a vendor and item lines is a paid Purchase Invoice. A Purchase with account
lines only is a Journal Entry. A QBO "Credit" purchase (a card refund) reverses the signs.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import ref_value
from quickbooks_integration.mappers.transactions.base import (
	ACCOUNT_EXPENSE,
	ITEM_EXPENSE,
	SALES_DETAIL,
	check_party_currency,
	currency_of,
	dimensions,
	is_deduct_line,
	is_empty_account_line,
	is_stock_item,
	item_lines,
	ledger_account,
	money,
	qbo_fields,
	stock_moves_in_qbo,
	submit,
	warehouse,
)
from quickbooks_integration.mappers.transactions.party_account import party_account
from quickbooks_integration.mappers.transactions.stock import purchase_moves_stock
from quickbooks_integration.mappers.transactions.tax import tax_rows

# The QBO line types that `item_lines` turns into rows, one row for each line, in line order.
ROW_DETAILS = (SALES_DETAIL, ITEM_EXPENSE, ACCOUNT_EXPENSE)
# A purchase order in these states takes no more bills in ERPNext.
CLOSED_ORDER = ("Closed", "On Hold", "Completed")


def purchase_invoice(ctx, record: dict, supplier: str, is_return: bool = False) -> dict:
	currency, rate = currency_of(ctx, record)
	check_party_currency(ctx, "Supplier", supplier, currency)
	sign = -1 if is_return else 1
	# A negative line of a bill is a Deduct row of the taxes table (OI-10). A supplier credit keeps
	# its lines as they are.
	negative = None if is_return else []
	items = item_lines(ctx, record, "expense_account", sign, negative)
	template, taxes = tax_rows(ctx, record, "Purchase")
	for row in taxes:
		row.update({"tax_amount": sign * row["tax_amount"], "category": "Total", "add_deduct_tax": "Add"})
	for row in negative or []:
		row.update({"tax_amount": -row["tax_amount"], "category": "Total", "add_deduct_tax": "Deduct"})
		taxes.append(row)
	stock = purchase_moves_stock(ctx) and stock_moves_in_qbo(items, record["TxnDate"])
	posting = record["TxnDate"]
	return {
		"doctype": "Purchase Invoice",
		"company": ctx.company,
		"supplier": supplier,
		"set_posting_time": 1,
		"posting_date": posting,
		"bill_no": record.get("DocNumber"),
		"bill_date": posting,
		"due_date": max(getdate(record.get("DueDate") or posting), getdate(posting)),
		"currency": currency,
		"conversion_rate": rate,
		"buying_price_list": frappe.db.get_single_value("Buying Settings", "buying_price_list")
		or "Standard Buying",
		"price_list_currency": currency,
		"plc_conversion_rate": rate,
		"ignore_pricing_rule": 1,
		"ignore_default_payment_terms_template": 1,
		"disable_rounded_total": 1,
		"is_return": 1 if is_return else 0,
		"update_stock": 1 if stock else 0,
		"set_warehouse": warehouse(ctx) if stock else None,
		"items": items,
		"taxes_and_charges": template,
		"taxes": taxes,
		**party_account(ctx, record, "Purchase Invoice", currency),
		**dimensions(ctx, record),
		**qbo_fields(ctx, record),
	}


def bill(ctx, record: dict):
	supplier = ctx.require("Vendor", record.get("VendorRef"))
	doc = purchase_invoice(ctx, record, supplier)
	link_purchase_orders(ctx, record, doc)
	return submit(doc, record, record.get("TotalAmt"))


def link_purchase_orders(ctx, record: dict, doc: dict) -> None:
	"""A bill line that QBO made from a purchase order line names that order. The row then bills
	the ERPNext Purchase Order, so the order shows the bill. A row links only when the order line
	has room for it. Otherwise the row stays unlinked, and the bill still posts."""
	lines = [
		line
		for line in record.get("Line") or []
		if line.get("DetailType") in ROW_DETAILS
		and not is_empty_account_line(line)
		# A bill (not a supplier credit) has its negative lines in the taxes table (OI-10).
		and not (not doc.get("is_return") and is_deduct_line(line))
	]
	taken = {}
	for line, row in zip(lines, doc["items"], strict=True):
		order = linked_order(ctx, line)
		detail = order and row.get("item_code") and order_line(order, row, doc, taken)
		if detail:
			row.update({"purchase_order": order, "po_detail": detail})


def linked_order(ctx, line: dict) -> str | None:
	for link in line.get("LinkedTxn") or []:
		if link.get("TxnType") != "PurchaseOrder":
			continue
		row = record_map.find(ctx.connection.name, "PurchaseOrder", link.get("TxnId"))
		if row and row.document_type == "Purchase Order" and row.document_name:
			return row.document_name
	return None


def order_line(order: str, row: dict, doc: dict, taken: dict) -> str | None:
	"""The open line of the order for this row. `taken` holds what earlier rows of the same bill
	took from each order line, because the order has no record of them yet."""
	header = frappe.db.get_value(
		"Purchase Order", order, ["docstatus", "supplier", "currency", "status"], as_dict=True
	)
	if (
		not header
		or header.docstatus != 1
		or header.status in CLOSED_ORDER
		or (header.supplier, header.currency) != (doc["supplier"], doc["currency"])
	):
		return None
	same_rate = frappe.db.get_single_value("Buying Settings", "maintain_same_rate")
	qty, amount = flt(row["qty"]), money(flt(row["qty"]) * flt(row["rate"]))
	for line in frappe.get_all(
		"Purchase Order Item",
		filters={"parent": order, "item_code": row["item_code"]},
		fields=["name", "qty", "received_qty", "rate", "amount", "billed_amt"],
		order_by="idx",
	):
		taken_qty, taken_amount = taken.get(line.name, (0, 0))
		if amount > money(flt(line.amount) - flt(line.billed_amt) - taken_amount):
			continue
		if doc.get("update_stock") and qty > flt(line.qty) - flt(line.received_qty) - taken_qty:
			continue
		if same_rate and money(row["rate"]) != money(line.rate):
			continue
		taken[line.name] = (taken_qty + qty, taken_amount + amount)
		return line.name
	return None


def vendor_credit(ctx, record: dict):
	supplier = ctx.require("Vendor", record.get("VendorRef"))
	return submit(
		purchase_invoice(ctx, record, supplier, is_return=True), record, record.get("TotalAmt"), sign=-1
	)


def purchase(ctx, record: dict):
	"""SPEC 6.2: a vendor with item lines is a paid Purchase Invoice, else a Journal Entry."""
	from quickbooks_integration.mappers.transactions.journals import purchase_entry

	entity = record.get("EntityRef") or {}
	has_items = any(line.get("DetailType") == ITEM_EXPENSE for line in record.get("Line") or [])
	if entity.get("type") != "Vendor" or not has_items:
		return purchase_entry(ctx, record)
	supplier = ctx.require("Vendor", entity)
	credit = bool(record.get("Credit"))
	doc = purchase_invoice(ctx, record, supplier, is_return=credit)
	doc.update(
		{
			"is_paid": 1,
			"cash_bank_account": ledger_account(ctx, record.get("AccountRef")),
			"mode_of_payment": ctx.lookup("PaymentMethod", record.get("PaymentMethodRef")) or default_mode(),
			# ERPNext fills the paid amount of a paid invoice, but not of a paid return (a card
			# refund), and then refuses the return. The QBO total is the amount paid back.
			"paid_amount": -flt(record.get("TotalAmt")) if credit else None,
		}
	)
	return submit(doc, record, record.get("TotalAmt"), sign=-1 if credit else 1)


def default_mode() -> str | None:
	return frappe.db.get_value("Mode of Payment", {"enabled": 1}, order_by="creation asc")


def purchase_order(ctx, record: dict):
	supplier = ctx.require("Vendor", record.get("VendorRef"))
	currency, rate = currency_of(ctx, record)
	items = item_lines(ctx, record, "expense_account")
	schedule = record.get("DueDate") or record["TxnDate"]
	for row in items:
		row["schedule_date"] = schedule
	template, taxes = tax_rows(ctx, record, "Purchase")
	doc = {
		"doctype": "Purchase Order",
		"company": ctx.company,
		"supplier": supplier,
		"transaction_date": record["TxnDate"],
		"schedule_date": schedule,
		"currency": currency,
		"conversion_rate": rate,
		"buying_price_list": frappe.db.get_single_value("Buying Settings", "buying_price_list")
		or "Standard Buying",
		"price_list_currency": currency,
		"plc_conversion_rate": rate,
		"ignore_pricing_rule": 1,
		"disable_rounded_total": 1,
		"set_warehouse": warehouse(ctx) if any(is_stock_item(r.get("item_code")) for r in items) else None,
		"items": items,
		"taxes_and_charges": template,
		"taxes": taxes,
		**qbo_fields(ctx, record),
	}
	return submit(doc, record, flt(record.get("TotalAmt")))
