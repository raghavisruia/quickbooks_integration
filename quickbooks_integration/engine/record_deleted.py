"""A document that the app made is deleted in ERPNext (open item OI-23).

Before, its record map row stayed Synced with no document, and the opening step skipped it, so a
new move made nothing (Apex rebuild, 22 Dec 2026). Now the row says what happened: Failed, not
retried by itself, with the deleted document in the reason. A new move, or Retry on the Exceptions
page, posts the record again.
"""

import frappe
from frappe import _

MAP = "QuickBooks Record Map"


def on_trash(doc, method=None) -> None:
	for name in frappe.get_all(
		MAP, filters={"document_type": doc.doctype, "document_name": doc.name}, pluck="name"
	):
		frappe.db.set_value(
			MAP,
			name,
			{
				"status": "Failed",
				"retryable": 0,
				"qbo_sync_token": "",
				"document_type": None,
				"document_name": None,
				"reason": _(
					"The ERPNext document {0} {1} was deleted. A new move or Retry posts it again."
				).format(_(doc.doctype), doc.name),
			},
		)
	# A deleted second document (the payment of a sales receipt, the write-off of an invoice): the
	# row keeps its first document and loses only the link.
	for name in frappe.get_all(
		MAP, filters={"second_document_type": doc.doctype, "second_document_name": doc.name}, pluck="name"
	):
		frappe.db.set_value(MAP, name, {"second_document_type": None, "second_document_name": None})
