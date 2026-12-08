"""The ERPNext accounts of QBO account references in an imported transaction (SPEC 6.2)."""

import frappe
from frappe import _

from quickbooks_integration.engine.mapper import mark_inbound


def ledger_account(ctx, ref) -> str:
	"""The ERPNext ledger account of a QBO account reference that must exist. A QBO parent account
	with a balance of its own is an ERPNext group, so its postings go to its ledger child."""
	from quickbooks_integration.mappers.masters.account import ledger_for

	name = ctx.require("Account", ref)
	if not name:
		frappe.throw(
			_("A QuickBooks line has no account, so add one in QuickBooks, then try again."),
			title=_("Account Missing"),
		)
	return ledger_for(name)


def ledger_lookup(ctx, ref) -> str | None:
	from quickbooks_integration.mappers.masters.account import ledger_for

	name = ctx.lookup("Account", ref)
	return ledger_for(name) if name else None


ACCOUNT_LINE_ITEM = "QuickBooks Account Line"


def account_line_item() -> str:
	"""ERPNext needs an item code on an invoice line. A QBO account line has none, so it uses this
	one non-stock item, with the line's own account. A sales line with no item (a markup line,
	phase 8) uses it too, so the item is a sales and a purchase item."""
	if not frappe.db.exists("Item", ACCOUNT_LINE_ITEM):
		doc = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ACCOUNT_LINE_ITEM,
				"item_name": ACCOUNT_LINE_ITEM,
				"item_group": frappe.db.get_single_value("Stock Settings", "item_group")
				or frappe.db.get_value("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"is_purchase_item": 1,
				"include_item_in_manufacturing": 0,
			}
		)
		mark_inbound(doc)
		doc.insert()
	elif not frappe.db.get_value("Item", ACCOUNT_LINE_ITEM, "is_sales_item"):
		frappe.db.set_value("Item", ACCOUNT_LINE_ITEM, "is_sales_item", 1)
	return ACCOUNT_LINE_ITEM
