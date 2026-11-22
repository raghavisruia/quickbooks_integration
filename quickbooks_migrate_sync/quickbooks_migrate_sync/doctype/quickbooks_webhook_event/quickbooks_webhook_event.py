import frappe
from frappe.model.document import Document


class QuickBooksWebhookEvent(Document):
	pass


def on_doctype_update():
	# The job and the sweep read the waiting events of a connection (phase 10 review).
	frappe.db.add_index("QuickBooks Webhook Event", ["connection", "status"], "connection_status")
