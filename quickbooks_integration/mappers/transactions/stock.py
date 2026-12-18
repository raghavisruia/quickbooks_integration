"""QBO stock movements: the InventoryAdjustment, and which purchase documents move stock (SPEC 6.2)."""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.mappers.transactions.base import (
	UNSUPPORTED,
	ReviewNeeded,
	default_cost_center,
	ledger_account,
	qbo_fields,
	submit,
	warehouse,
)

ISSUE, RECEIPT = "Material Issue", "Material Receipt"
# QBO keeps the day and no time. Stock that comes in is there for each sale of that day, and stock
# that goes out leaves after each purchase of that day.
TIMES = {RECEIPT: "00:00:00", ISSUE: "23:59:59"}


def inventory_adjustment(ctx, record: dict):
	"""SPEC 6.2 (US): a Stock Entry of the quantity change. A Stock Reconciliation would set an
	absolute quantity, so a document of an earlier date that arrives later would have no effect on
	the stock after it. An adjustment with an increase and a decrease needs two entries."""
	changes = quantity_changes(ctx, record)
	entries = []
	for purpose, rows in (
		(ISSUE, {item: -diff for item, diff in changes.items() if diff < 0}),
		(RECEIPT, {item: diff for item, diff in changes.items() if diff > 0}),
	):
		if rows:
			entries.append(submit(stock_entry(ctx, record, purpose, rows), record))
	if not entries:
		raise ReviewNeeded(UNSUPPORTED, _("The adjustment changes no quantity, so check it in QuickBooks."))
	return tuple(entries) if len(entries) > 1 else entries[0]


def quantity_changes(ctx, record: dict) -> dict:
	changes = {}
	for line in record.get("Line") or []:
		detail = line.get("ItemAdjustmentLineDetail")
		if not detail:
			continue
		item = ctx.require("Item", detail.get("ItemRef"))
		changes[item] = flt(changes.get(item)) + flt(detail.get("QtyDiff"))
	return changes


def stock_entry(ctx, record: dict, purpose: str, rows: dict) -> dict:
	from erpnext.stock.utils import get_stock_balance

	target = warehouse(ctx)
	account = ledger_account(ctx, record.get("AdjustAccountRef"))
	items = []
	for item, qty in rows.items():
		balance, rate = get_stock_balance(
			item, target, record["TxnDate"], "23:59:59", with_valuation_rate=True
		)[:2]
		row = {
			"item_code": item,
			"qty": qty,
			"expense_account": account,
			"cost_center": default_cost_center(ctx),
		}
		if purpose == ISSUE:
			if flt(balance) < qty:
				raise ReviewNeeded(
					UNSUPPORTED,
					_(
						"The adjustment takes {0} below zero in ERPNext, so check the stock of the item, then try again."
					).format(item),
				)
			row["s_warehouse"] = target
		else:
			# QBO sends no rate. The current valuation rate keeps the value of one unit.
			row.update(
				{
					"t_warehouse": target,
					"basic_rate": flt(rate),
					"set_basic_rate_manually": 1,
					"allow_zero_valuation_rate": int(not rate),
				}
			)
		items.append(row)
	return {
		"doctype": "Stock Entry",
		"stock_entry_type": purpose,
		"purpose": purpose,
		"company": ctx.company,
		"set_posting_time": 1,
		"posting_date": record["TxnDate"],
		"posting_time": TIMES[purpose],
		"items": items,
		**qbo_fields(ctx, record),
	}


def purchase_moves_stock(ctx) -> bool:
	"""A QBO company receives stock on the bill, or on an item receipt. An item receipt is not in the
	QBO API, so in that mode the user makes a Purchase Receipt, and the bill moves no stock. An edit
	of a document that moved stock before the switch keeps its stock."""
	if not ctx.connection.get("stock_on_item_receipt"):
		return True
	amended = (frappe.flags.qbo_amend or {}).get("Purchase Invoice")
	return bool(amended and frappe.db.get_value("Purchase Invoice", amended, "update_stock"))
