"""Helpers of the screen checks (scripts/screen_checks). They run through `bench execute`, make a
state for one screenshot, and put the old state back after it. They are not tests. `bench execute`
commits at the end, so the helpers do not commit."""

import json

import frappe

DRAFT_PREFIX = "QMS-TEST-SCREEN-"


def make_draft(source: str) -> str:
	"""A draft copy of a Sales Invoice, with no QuickBooks keys."""
	doc = frappe.copy_doc(frappe.get_doc("Sales Invoice", source))
	for field in (
		"qbo_connection",
		"qbo_id",
		"qbo_doc_number",
		"qbo_sync_status",
		"qbo_sync_reason",
		"qbo_last_synced",
	):
		if doc.meta.has_field(field):
			doc.set(field, None)
	doc.docstatus = 0
	doc.remarks = f"{DRAFT_PREFIX}draft"
	doc.insert(ignore_permissions=True)
	return doc.name


def drop_draft(name: str) -> None:
	if frappe.db.get_value("Sales Invoice", name, ["docstatus", "remarks"]) == (0, f"{DRAFT_PREFIX}draft"):
		frappe.delete_doc("Sales Invoice", name, force=True, ignore_permissions=True)


def set_row(name: str, values: str | dict) -> dict:
	"""Set fields of a record map row through the document, so the realtime event runs. Return the
	old values, for the restore."""
	values = json.loads(values) if isinstance(values, str) else values
	row = frappe.get_doc("QuickBooks Record Map", name)
	old = {field: row.get(field) for field in values}
	row.db_set(values, update_modified=False)
	return {
		k: (str(v) if v is not None and not isinstance(v, int | float | str) else v) for k, v in old.items()
	}
