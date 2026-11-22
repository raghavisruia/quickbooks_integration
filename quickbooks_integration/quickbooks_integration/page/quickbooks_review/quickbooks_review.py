"""Whitelisted methods of the QuickBooks Review page (engine/review_actions.py).

Reading needs read on the connection, so an Accounts Manager can read the page. Each action needs
write on the connection (review_actions.check).
"""

import json

import frappe
from frappe import _

from quickbooks_integration.engine import review_actions
from quickbooks_integration.engine.field_map import unsynced_fields
from quickbooks_integration.engine.monitor_types import type_label

CATEGORIES = (
	"Unsupported Structure",
	"Tax Not Mapped",
	"Total Mismatch",
	"Conflict",
	"Edit Held",
	"Closed Period",
	"Missing Mapping",
	"Region Limit",
)
FIELDS = [
	"name",
	"category",
	"direction",
	"record_map",
	"summary",
	"qbo_entity",
	"qbo_id",
	"qbo_total",
	"erpnext_total",
	"document_type",
	"document_name",
	"creation",
]


@frappe.whitelist(methods=["GET", "POST"])
def get_review(connection: str, category: str | None = None, start: int = 0) -> dict:
	frappe.has_permission("QuickBooks Connection", "read", connection, throw=True)
	base = {"connection": connection, "status": "Open"}
	counts = {"All": frappe.db.count("QuickBooks Review Item", base)}
	for name in CATEGORIES:
		counts[name] = frappe.db.count("QuickBooks Review Item", {**base, "category": name})
	filters = {**base, "category": category} if category and category != "All" else base
	rows = frappe.get_all(
		"QuickBooks Review Item",
		filters=filters,
		fields=FIELDS,
		order_by="creation desc",
		start=int(start or 0),
		page_length=50,
	)
	for row in rows:
		# The record type in plain words, not the QuickBooks entity name.
		row["type_label"] = type_label(row.qbo_entity) if row.qbo_entity else _(row.document_type or "")
	return {
		"counts": counts,
		"rows": rows,
		"total": counts.get(category or "All", counts["All"]),
		"can_act": bool(frappe.has_permission("QuickBooks Connection", "write", connection)),
		"unsynced_fields": unsynced_fields(connection),
	}


@frappe.whitelist(methods=["POST"])
def review_action(
	name: str,
	action: str,
	reason: str | None = None,
	doctype: str | None = None,
	docname: str | None = None,
) -> dict:
	return review_actions.act(name, action, reason=reason, doctype=doctype, docname=docname)


@frappe.whitelist(methods=["POST"])
def review_bulk(names: str | list, action: str, reason: str | None = None) -> dict:
	return review_actions.act_many(json.loads(names) if isinstance(names, str) else names, action, reason)
