"""The QuickBooks status of an ERPNext document, for the form badge (SPEC 8 "Synced document forms")."""

import frappe

from quickbooks_migrate_sync.engine import monitor


def row_of(doctype: str, name: str):
	return frappe.db.get_value(
		"QuickBooks Record Map",
		{"document_type": doctype, "document_name": name},
		["name", "connection", "qbo_entity", "qbo_id", "status", "reason", "last_synced", "retryable"],
		as_dict=True,
	) or frappe.db.get_value(
		"QuickBooks Record Map",
		{"second_document_type": doctype, "second_document_name": name},
		["name", "connection", "qbo_entity", "qbo_id", "status", "reason", "last_synced", "retryable"],
		as_dict=True,
	)


@frappe.whitelist(methods=["GET", "POST"])
def get_document_sync(doctype: str, name: str) -> dict | None:
	frappe.has_permission(doctype, "read", name, throw=True)
	row = row_of(doctype, name)
	if not row:
		return None
	connection = frappe.get_doc("QuickBooks Connection", row.connection)
	return {
		**row,
		"qbo_url": monitor.qbo_url(monitor.qbo_base(connection), row.qbo_entity, row.qbo_id),
		"can_retry": row.status == "Failed"
		and bool(frappe.has_permission("QuickBooks Connection", "write", row.connection)),
	}


@frappe.whitelist(methods=["POST"])
def retry_document(doctype: str, name: str) -> dict:
	frappe.has_permission(doctype, "read", name, throw=True)
	row = row_of(doctype, name)
	if not row:
		frappe.throw(frappe._("The document has no QuickBooks record."), title=frappe._("No Record"))
	return monitor.retry(row.connection, [row.name], wait=False)
