from frappe.model.document import Document


class QuickBooksConnectionState(Document):
	"""One row for each connection. Only the side connection writes it (api/side_db.py)."""
