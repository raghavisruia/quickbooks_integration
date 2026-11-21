import frappe
from frappe.model.document import Document


class QuickBooksAPILog(Document):
	pass


def on_doctype_update():
	# The daily cleanup deletes by creation date.
	frappe.db.add_index("QuickBooks API Log", ["creation"])
