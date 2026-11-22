import frappe
from frappe.model.document import Document

STATUSES = ("Queued", "Synced", "Failed", "In Review", "Conflict", "Excluded")


NULLABLE_FIELDS = ("qbo_id", "document_type", "document_name", "second_document_type", "second_document_name")


class QuickBooksRecordMap(Document):
	def validate(self):
		# An empty value must be NULL, so the unique indexes ignore it.
		for fieldname in NULLABLE_FIELDS:
			self.set(fieldname, self.get(fieldname) or None)
		if not self.qbo_id and not self.document_name:
			frappe.throw(
				frappe._("A record map row needs a QuickBooks ID or a document, so set one of them."),
				title=frappe._("Empty Record Map"),
			)
		if self.document_type and not self.document_name:
			self.document_type = None


def on_doctype_update():
	# A check-then-insert is a race. The unique indexes carry the uniqueness rules.
	frappe.db.add_unique(
		"QuickBooks Record Map", ["connection", "qbo_entity", "qbo_id"], constraint_name="unique_qbo_record"
	)
	frappe.db.add_unique(
		"QuickBooks Record Map",
		["connection", "document_type", "document_name"],
		constraint_name="unique_erpnext_document",
	)
	# The Sync Monitor filters and sorts each tab of one connection (P10-S02): by status, by origin,
	# and by the sync time. The entity filter uses the unique index above.
	frappe.db.add_index(
		"QuickBooks Record Map", ["connection", "status", "last_synced"], "monitor_status_synced"
	)
	frappe.db.add_index("QuickBooks Record Map", ["connection", "last_synced"], "monitor_synced")
	frappe.db.add_index(
		"QuickBooks Record Map", ["connection", "origin", "last_synced"], "monitor_origin_synced"
	)
