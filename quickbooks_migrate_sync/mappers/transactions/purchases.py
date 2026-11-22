"""QBO purchase transactions to ERPNext (SPEC 6.2): Bill, VendorCredit, Purchase, PurchaseOrder.

A Purchase with a vendor and item lines is a paid Purchase Invoice. A Purchase with account
lines only is a Journal Entry. A QBO "Credit" purchase (a card refund) reverses the signs.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from quickbooks_migrate_sync.engine.mapper import ref_value
from quickbooks_migrate_sync.mappers.transactions.base import (
	ITEM_EXPENSE,
	check_party_currency,
	currency_of,
	dimensions,
	is_stock_item,
	item_lines,
	ledger_account,
	qbo_fields,
	submit,
	warehouse,
)
from quickbooks_migrate_sync.mappers.transactions.party_account import party_account
from quickbooks_migrate_sync.mappers.transactions.tax import tax_rows


def purchase_invoice(ctx, record: dict, supplier: str, is_return: bool = False) -> dict:
	currency, rate = currency_of(ctx, record)
	check_party_currency(ctx, "Supplier", supplier, currency)
	sign = -1 if is_return else 1
	items = item_lines(ctx, record, "expense_account", sign)
	template, taxes = tax_rows(ctx, record, "Purchase")
	for row in taxes:
		row.update({"tax_amount": sign * row["tax_amount"], "category": "Total", "add_deduct_tax": "Add"})
	stock = any(is_stock_item(row.get("item_code")) for row in items)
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
	return submit(purchase_invoice(ctx, record, supplier), record, record.get("TotalAmt"))


def vendor_credit(ctx, record: dict):
	supplier = ctx.require("Vendor", record.get("VendorRef"))
	return submit(
		purchase_invoice(ctx, record, supplier, is_return=True), record, record.get("TotalAmt"), sign=-1
	)


def purchase(ctx, record: dict):
	"""SPEC 6.2: a vendor with item lines is a paid Purchase Invoice, else a Journal Entry."""
	from quickbooks_migrate_sync.mappers.transactions.journals import purchase_entry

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
