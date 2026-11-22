import frappe
from frappe.model.document import Document


class QuickBooksReviewItem(Document):
	pass


def on_doctype_update():
	# The form row finds the open item of a record map row (Phase 12, round 2).
	frappe.db.add_index("QuickBooks Review Item", ["record_map", "status"], "review_record_map")
