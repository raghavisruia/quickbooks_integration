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
		self.set_transaction_date()

	def set_transaction_date(self):
		"""The date of the document, for the Transaction Date column and filter of the Activity page. A row
		with no document keeps the QuickBooks date that the sync gave it."""
		if date := document_date(self.document_type, self.document_name):
			self.transaction_date = date

	def on_change(self):
		"""A new status repaints the QuickBooks row of the open form (Phase 12, P12-S05). db_set,
		insert, and save all run this method."""
		if not (self.document_name or self.second_document_name) or frappe.flags.in_migrate:
			return
		if not (self.is_new() or self.has_value_changed("status") or self.has_value_changed("reason")):
			return
		# The migration writes thousands of rows with no open form: no event (round 1 of phase 12).
		mode = frappe.get_cached_value("QuickBooks Connection", self.connection, "mode")
		if mode in ("Not Started", "Migrate"):
			return
		from quickbooks_integration.api.document_sync import publish_update

		publish_update(self)


def document_date(doctype: str | None, name: str | None):
	"""The posting date of a transaction, or the transaction date of an order. A master has none."""
	if not (doctype and name):
		return None
	meta = frappe.get_meta(doctype)
	field = next((f for f in DATE_FIELDS if meta.has_field(f)), None)
	return frappe.db.get_value(doctype, name, field) if field else None


# The date of a transaction, in the order that a DocType names it.
DATE_FIELDS = ("posting_date", "transaction_date")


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
	# The Activity page filters and sorts by the transaction date too.
	frappe.db.add_index("QuickBooks Record Map", ["connection", "transaction_date"], "monitor_transaction_date")
	# The form row looks up the second document of a paired row (Phase 12).
	frappe.db.add_index(
		"QuickBooks Record Map", ["second_document_type", "second_document_name"], "second_document"
	)
	frappe.db.add_index(
		"QuickBooks Record Map", ["connection", "origin", "last_synced"], "monitor_origin_synced"
	)
