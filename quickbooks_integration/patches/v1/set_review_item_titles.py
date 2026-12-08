"""The Review Item form and list show a short title (the record), not the whole summary."""

import frappe


def execute():
	from quickbooks_integration.quickbooks_integration.doctype.quickbooks_review_item.quickbooks_review_item import (
		record_title,
	)

	for item in frappe.get_all(
		"QuickBooks Review Item",
		filters={"title": ("is", "not set")},
		fields=["name", "document_name", "document_type", "qbo_entity", "qbo_id"],
	):
		frappe.db.set_value(
			"QuickBooks Review Item", item.name, "title", record_title(item), update_modified=False
		)
