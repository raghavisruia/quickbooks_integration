"""A company with a finished setup gets the date it went live: the last books check, which ends
the setup. A company with no stored check keeps the field empty, and the list leaves it out."""

import frappe


def execute():
	frappe.reload_doc("quickbooks_integration", "doctype", "quickbooks_connection")
	for row in frappe.get_all(
		"QuickBooks Connection",
		filters={"setup_complete": 1, "live_since": ("is", "not set")},
		fields=["name", "last_reconciliation_on"],
	):
		if row.last_reconciliation_on:
			frappe.db.set_value(
				"QuickBooks Connection", row.name, "live_since", row.last_reconciliation_on, update_modified=False
			)
