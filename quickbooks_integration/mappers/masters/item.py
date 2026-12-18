"""QBO Item to ERPNext Item, Item Group, or Product Bundle (SPEC 6.1, D13, P3-S05).

Service and NonInventory become non-stock items. Inventory becomes a stock item with FIFO.
A Category becomes an Item Group. A Group (bundle) becomes a Product Bundle.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.engine.mapper import (
	EXCLUDED,
	UNCHANGED,
	UPDATED,
	Outcome,
	active,
	free_name,
	held_elsewhere,
	mark_inbound,
	ref_value,
	shared_by_name,
	upsert,
)
from quickbooks_integration.mappers.masters.account import ledger_for

ORDER = {"Category": 0, "Service": 1, "NonInventory": 1, "Inventory": 1, "Group": 2}
# QBO allows a fraction of a unit (3.5 hours of a service). "Nos" accepts whole numbers only.
STOCK_UOM = "QuickBooks Unit"
DEFAULT_FIELDS = ("income_account", "expense_account", "default_warehouse")


def sort_records(records: list[dict]) -> list[dict]:
	"""Categories first (parents before children), then items, then bundles."""
	return sorted(
		records, key=lambda r: (ORDER.get(r.get("Type"), 1), len(r.get("FullyQualifiedName") or ""))
	)


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	kind = record.get("Type")
	if kind == "Category":
		return category(ctx, record, records)
	if kind == "Group":
		return bundle(ctx, record)
	return item(ctx, record)


def category(ctx, record: dict, records: list[dict]) -> Outcome:
	has_children = any(
		r.get("Type") == "Category" and ref_value(r.get("ParentRef")) == record["Id"] for r in records
	)
	values = {
		"item_group_name": record["Name"],
		"parent_item_group": ctx.require("Item", record.get("ParentRef")) or root_item_group(),
		"is_group": 1 if has_children else 0,
	}
	name = ctx.lookup("Item", record["Id"])
	if name:
		values["item_group_name"] = name
	else:
		name = shared_by_name(ctx, "Item Group", "item_group_name", record["Name"])
		if not name:
			# Two categories can share a name under different parents, and path 2 never links by name.
			full = (record.get("FullyQualifiedName") or record["Name"]).replace(":", " - ")
			values["item_group_name"] = free_name("Item Group", "item_group_name", full, record["Id"])
	return upsert("Item Group", name, values)


def item(ctx, record: dict) -> Outcome:
	stock = record.get("Type") == "Inventory" or bool(record.get("TrackQtyOnHand"))
	name = ctx.lookup("Item", record["Id"]) or existing_item(ctx, record)
	default = {
		**item_accounts(ctx, record),
		"default_warehouse": ctx.connection.default_warehouse if stock else None,
	}
	if held_elsewhere(ctx, "Item", name):
		# A shared item (D3) keeps what the first realm gave it. This realm adds its company row.
		outcome = Outcome(UNCHANGED, "Item", name)
	else:
		values = {
			"item_name": record["Name"][:140],
			"is_stock_item": 1 if stock else 0,
			"disabled": 0 if active(record) else 1,
		}
		if group := category_of(ctx, record):
			values["item_group"] = group
		if record.get("Description"):
			values["description"] = record["Description"]
		if record.get("InvStartDate") and frappe.get_meta("Item").has_field("qbo_inventory_start_date"):
			values["qbo_inventory_start_date"] = record["InvStartDate"][:10]
		if record.get("PurchaseDesc") and frappe.get_meta("Item").has_field("qbo_purchase_description"):
			values["qbo_purchase_description"] = record["PurchaseDesc"]
		# ERPNext-only fields and defaults: never over a value that a user set (F31).
		fill_only = {
			"item_group": default_item_group(ctx),
			"description": record["Name"],
			"valuation_method": "FIFO" if stock else None,
		}
		if not name:
			values.update({"item_code": free_code(ctx, record), "stock_uom": stock_uom()})
		outcome = upsert("Item", name, values, fill_only=fill_only)
	if set_company_default(outcome.name, default) and outcome.action == UNCHANGED:
		outcome = Outcome(UPDATED, "Item", outcome.name)
	if flt(record.get("UnitPrice")) and not held_elsewhere(ctx, "Item", outcome.name):
		selling_price(ctx, outcome.name, flt(record["UnitPrice"]))
	if flt(record.get("PurchaseCost")) and not held_elsewhere(ctx, "Item", outcome.name):
		buying_price(outcome.name, flt(record["PurchaseCost"]))
	return outcome


def stock_uom() -> str:
	if not frappe.db.exists("UOM", STOCK_UOM):
		doc = frappe.get_doc({"doctype": "UOM", "uom_name": STOCK_UOM, "must_be_whole_number": 0})
		mark_inbound(doc)
		doc.insert()
	return STOCK_UOM


def link_pair(ctx, record: dict, item_code: str) -> None:
	"""Path 2: an accepted item pair gets this company's Item Default and nothing else."""
	set_company_default(item_code, item_accounts(ctx, record))


def item_accounts(ctx, record: dict) -> dict:
	"""The company and the two accounts of an Item Default row. A QBO parent account is an ERPNext
	group, and an invoice cannot post to a group, so the row gets its "QuickBooks own" ledger."""
	income = ctx.require("Account", record.get("IncomeAccountRef"))
	expense = ctx.require("Account", record.get("ExpenseAccountRef"))
	return {
		"company": ctx.company,
		"income_account": ledger_for(income) if income else None,
		"expense_account": ledger_for(expense) if expense else None,
	}


def existing_item(ctx, record: dict) -> str | None:
	return shared_by_name(ctx, "Item", "item_code", record.get("Sku") or record["Name"])


def free_code(ctx, record: dict) -> str:
	"""The SKU, else the name, else the name with the QBO ID. QBO does not keep SKUs unique."""
	for code in (record.get("Sku"), record["Name"], f"{record['Name']} ({record['Id']})"):
		if code and not frappe.db.exists("Item", code):
			return code
	return f"{record['Name']} ({record['Id']})"


def set_company_default(item_code: str, default: dict) -> bool:
	"""Set this company's Item Default row. The rows of other companies stay as they are."""
	doc = frappe.get_doc("Item", item_code)
	row = next((r for r in doc.item_defaults if r.company == default["company"]), None)
	wanted = {k: default[k] for k in DEFAULT_FIELDS if default.get(k)}
	if row and all(row.get(k) == v for k, v in wanted.items()):
		return False
	if row:
		row.update(wanted)
	else:
		doc.append("item_defaults", {"company": default["company"], **wanted})
	mark_inbound(doc)
	doc.save()
	return True


def category_of(ctx, record: dict) -> str | None:
	"""The item group of a parent category. A parent that is an item (a sub-item) gives its group."""
	parent_id = ref_value(record.get("ParentRef"))
	if not parent_id:
		return None
	parent = next((r for r in ctx.data.get("Item", []) if r["Id"] == parent_id), {})
	name = ctx.require("Item", parent_id)
	return (
		name
		if parent.get("Type", "Category") == "Category"
		else frappe.db.get_value("Item", name, "item_group")
	)


def selling_price(ctx, item_code: str, rate: float) -> None:
	"""The QBO sales price on the default selling price list. ERPNext's standard_rate would insert
	the Item Price with the user's permissions, so the mapper writes it as a system write."""
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or "Standard Selling"
	# A price list has one currency. A price of another currency stays out of it.
	if frappe.db.get_value("Price List", price_list, "currency") != ctx.currency:
		return
	name = frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list})
	upsert("Item Price", name, {"item_code": item_code, "price_list": price_list, "price_list_rate": rate})


def buying_price(item_code: str, rate: float) -> None:
	"""The QBO purchase cost on the default buying price list (18 December 2026 audit). A price
	list of another currency stays out of it, as for the selling price."""
	price_list = frappe.db.get_single_value("Buying Settings", "buying_price_list") or "Standard Buying"
	if not frappe.db.exists("Price List", price_list):
		return
	name = frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list})
	upsert("Item Price", name, {"item_code": item_code, "price_list": price_list, "price_list_rate": rate})


def bundle(ctx, record: dict) -> Outcome:
	"""A bundle is a non-stock parent item with its lines. QBO bundles are read-only, so inbound only."""
	lines = (record.get("ItemGroupDetail") or {}).get("ItemGroupLine") or []
	rows = []
	for line in lines:
		code = ctx.lookup("Item", line.get("ItemRef"))
		if not code:
			return Outcome(
				EXCLUDED,
				reason=_("The bundle line item {0} is not in ERPNext yet.").format(
					ref_value(line.get("ItemRef"))
				),
			)
		rows.append({"item_code": code, "qty": flt(line.get("Qty")) or 1})
	if not rows:
		return Outcome(EXCLUDED, reason=_("The bundle has no lines."))
	parent = item(ctx, {**record, "Type": "Service", "TrackQtyOnHand": False})
	ctx.remember("Item", record["Id"], parent.name)
	name = frappe.db.exists("Product Bundle", {"new_item_code": parent.name})
	values = {"new_item_code": parent.name, "description": record.get("Description") or record["Name"]}
	outcome = upsert("Product Bundle", name, values, {"items": rows})
	# The record map points at the parent item. The bundle follows from it.
	return Outcome(outcome.action if outcome.action != UNCHANGED else parent.action, "Item", parent.name)


def root_item_group() -> str:
	return frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ("is", "not set")})


def default_item_group(ctx) -> str:
	return ctx.connection.default_item_group or frappe.db.get_value(
		"Item Group", {"is_group": 0}, order_by="lft asc"
	)
