"""The Books check page is now named Reconciliation in the sidebar, the workspace and its own head.
The patch imports the sidebar and the workspace files again. It runs again safely."""

import frappe

from quickbooks_integration.setup.workspace import reload_sidebar_and_workspace


def execute():
	frappe.reload_doc("quickbooks_integration", "page", "quickbooks_books_check", force=True)
	reload_sidebar_and_workspace()
