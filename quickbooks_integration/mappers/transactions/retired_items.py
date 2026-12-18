"""Items that QuickBooks retired, on documents copied from QuickBooks (mock cycle, 18 Dec 2026).

QuickBooks keeps a deleted item as inactive, and its old invoices keep the item. The app copies an
inactive item as a disabled ERPNext item, and ERPNext refuses a disabled item, or one past its
end of life, on any new document. A copied document records what already happened, so while it
posts, its retired items are allowed for that one post and then put back as they were.
"""

from contextlib import contextmanager

import frappe
from frappe.utils import getdate, today


def retired(item_codes) -> dict:
	"""Pure on the database: {item: (disabled, end_of_life)} for each item that ERPNext would refuse."""
	codes = sorted({c for c in item_codes if c})
	if not codes:
		return {}
	rows = frappe.get_all("Item", filters={"name": ("in", codes)}, fields=["name", "disabled", "end_of_life"])
	return {
		r.name: (r.disabled, r.end_of_life)
		for r in rows
		if r.disabled or (r.end_of_life and getdate(r.end_of_life) <= getdate(today()))
	}


@contextmanager
def allow_retired_items(doc):
	"""Let the copied document post with items that QuickBooks retired, then restore them."""
	items = retired(row.get("item_code") for row in doc.get("items") or [])
	for name in items:
		frappe.db.set_value("Item", name, {"disabled": 0, "end_of_life": None}, update_modified=False)
		frappe.clear_document_cache("Item", name)
	try:
		yield
	finally:
		for name, (disabled, end_of_life) in items.items():
			frappe.db.set_value(
				"Item", name, {"disabled": disabled, "end_of_life": end_of_life}, update_modified=False
			)
			frappe.clear_document_cache("Item", name)
