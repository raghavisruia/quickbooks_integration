"""Opening stock (SPEC 7.5 step 8, D13, D14, P4-S08).

The QBO inventory valuation report gives quantity and asset value for each item as of the
opening date. Rate = value / quantity. One Stock Reconciliation on the opening date sets
both in the default warehouse, with the temporary opening account as the difference account.
"""

import frappe
from frappe import _

from quickbooks_integration.engine.mapper import mark_inbound
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.migrate.opening_base import existing, money, submit_new

QBO_KEY = "opening-stock"


def run(ctx) -> list[str]:
	if existing("Stock Reconciliation", ctx.connection.name, QBO_KEY):
		return []
	target = warehouse(ctx)
	post_to_qbo_stock_account(ctx, target)
	rows = {}
	for qbo_id, (qty, value) in ctx.data["inventory"].items():
		if qty <= 0:
			# A negative or zero quantity cannot open in ERPNext. A value with it goes to review, so
			# the checks know it (D19, phase 10 review).
			if value:
				to_review(
					ctx,
					qbo_id,
					ctx.mapped("Item", qbo_id),
					qty,
					value,
					target,
					_("The stock quantity is zero or below zero, so post its opening stock by hand."),
				)
			continue
		item = ctx.mapped("Item", qbo_id)
		if not item or value < 0:
			reason = (
				_("The item is not in ERPNext yet, so post its opening stock by hand.")
				if not item
				else _("The stock value is below zero, so post its opening stock by hand.")
			)
			to_review(ctx, qbo_id, item, qty, value, target, reason)
			continue
		# Two QBO items can share one ERPNext item (path 2), so their rows add up.
		row = rows.setdefault(item, {"item_code": item, "warehouse": target, "qty": 0, "value": 0})
		row["qty"] += qty
		row["value"] += value
	if not rows:
		return []
	items = [
		{
			"item_code": row["item_code"],
			"warehouse": row["warehouse"],
			"qty": row["qty"],
			"valuation_rate": row["value"] / row["qty"],
			# QBO allows a stock item with zero value. ERPNext needs this flag for it.
			"allow_zero_valuation_rate": int(not row["value"]),
		}
		for row in rows.values()
	]
	doc = {
		"doctype": "Stock Reconciliation",
		"purpose": "Opening Stock",
		"company": ctx.company,
		"set_posting_time": 1,
		"posting_date": ctx.opening_date,
		"posting_time": "23:59:59",
		"expense_account": ctx.temp_account,
		"cost_center": ctx.cost_center,
		"items": items,
	}
	name = submit_new(doc, ctx.connection.name, QBO_KEY)
	from quickbooks_integration.migrate.opening_differences import report_stock_accounts

	report_stock_accounts(ctx)
	return [name]


def to_review(ctx, qbo_id: str, item, qty: float, value: float, target: str, reason: str) -> None:
	"""D19: a stock row that cannot post goes to review with its value on the stock account."""
	account = frappe.db.get_value("Warehouse", target, "account") or frappe.get_cached_value(
		"Company", ctx.company, "default_inventory_account"
	)
	detail = {"account": account, "qbo_item": qbo_id, "item": item, "qty": qty, "amount": money(value)}
	name = item or (ctx.data.get("inventory_names") or {}).get(qbo_id) or qbo_id
	summary = _("Opening stock of the item {0} could not post: {1}").format(name, reason)
	send_to_review(ctx.connection.name, "Item", qbo_id, summary, value, detail)


def warehouse(ctx) -> str:
	name = ctx.connection.default_warehouse or frappe.db.get_value(
		"Warehouse", {"company": ctx.company, "is_group": 0}, order_by="lft asc"
	)
	if not name:
		frappe.throw(
			_("The company has no warehouse, so set the warehouse in More options of the Map taxes step."),
			title=_("Warehouse Missing"),
		)
	return name


def post_to_qbo_stock_account(ctx, warehouse_name: str) -> None:
	"""Path 1: the Stock Reconciliation must post to the QBO inventory asset account, so check R2
	compares one account. The warehouse account decides that, so it is set here. Path 2 does not
	change a warehouse of an existing company: check R2 shows a difference there."""
	if ctx.connection.company_path == "Existing Company":
		return
	stock_accounts = []
	for qbo_id, balance in ctx.data["trial_balance"].items():
		account = ctx.mapped("Account", qbo_id)
		if account and frappe.get_cached_value("Account", account, "account_type") == "Stock":
			stock_accounts.append((abs(balance), account))
	if not stock_accounts:
		return
	account = max(stock_accounts)[1]
	if frappe.db.get_value("Warehouse", warehouse_name, "account") != account:
		doc = frappe.get_doc("Warehouse", warehouse_name)
		doc.account = account
		mark_inbound(doc)
		doc.save()
