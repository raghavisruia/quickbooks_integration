import frappe
from frappe import _
from frappe.model.document import Document

# The sync sets these; the form shows them read-only, so they carry no required star there.
SET_BY_SYNC = ("connection", "direction", "category")


class QuickBooksReviewItem(Document):
	def validate(self):
		missing = [self.meta.get_label(f) for f in SET_BY_SYNC if not self.get(f)]
		if missing:
			frappe.throw(
				_("A review item needs a value in: {0}.").format(", ".join(_(m) for m in missing)),
				title=_("Review Item Incomplete"),
			)
		self.title = record_title(self)


def record_title(item) -> str:
	"""A short name of the record for the form head and the list: the ERPNext document, or the
	QuickBooks record ("Expense #792"). The summary says the cause."""
	from quickbooks_integration.engine.monitor_types import TYPE_LABELS, words_of

	if item.document_name:
		return item.document_name
	label = TYPE_LABELS.get(item.qbo_entity) or words_of(item.qbo_entity or "") or item.document_type or ""
	return f"{label} #{item.qbo_id}" if item.qbo_id else label or item.name


def on_doctype_update():
	# The form row finds the open item of a record map row (Phase 12, round 2).
	frappe.db.add_index("QuickBooks Review Item", ["record_map", "status"], "review_record_map")
