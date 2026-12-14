"""A cancel that reached the other system is Synced, as TaxJar keeps a cancel that it sent (14 Dec
2026). Until now the app stored such a row as Excluded, so the Activity page counted it under
Excluded. The patch sets these rows, and the sync status on their documents, to Synced. A row
whose document was cancelled before it went to QuickBooks stays Excluded. It runs again safely."""

import frappe

# The reasons that the app stores when a cancel reaches the other system.
CANCEL_REASONS = (
	"Voided in QuickBooks.",
	"Deleted in QuickBooks.",
	"The document was cancelled in ERPNext, so the QuickBooks record is void.",
	"The document was cancelled in ERPNext, so the QuickBooks record is deleted.",
)


def execute():
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={"status": "Excluded", "reason": ("in", CANCEL_REASONS), "document_name": ("is", "set")},
		fields=["name", "document_type", "document_name"],
	)
	for row in rows:
		if not frappe.db.exists("DocType", row.document_type):
			continue
		if frappe.db.get_value(row.document_type, row.document_name, "docstatus") != 2:
			continue
		frappe.db.set_value("QuickBooks Record Map", row.name, "status", "Synced", update_modified=False)
		if frappe.get_meta(row.document_type).has_field("qbo_sync_status"):
			frappe.db.set_value(
				row.document_type, row.document_name, "qbo_sync_status", "Synced", update_modified=False
			)
