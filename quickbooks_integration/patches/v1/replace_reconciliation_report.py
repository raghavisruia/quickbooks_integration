"""The Books check page replaces the QuickBooks Reconciliation report (design of 4 Dec 2026).

The report files are gone from the app, but a site keeps its Report record. The patch deletes it,
then imports the sidebar and the workspace again, whose links now open the page.
"""

import frappe

from quickbooks_integration.setup.workspace import reload_sidebar_and_workspace


def execute():
	frappe.delete_doc("Report", "QuickBooks Reconciliation", ignore_missing=True, force=True)
	reload_sidebar_and_workspace()
