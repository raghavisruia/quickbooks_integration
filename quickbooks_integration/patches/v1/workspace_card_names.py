"""The workspace cards of 4 Dec 2026: "Sync" (Activity, Errors, Reconciliation) and "Setup"
(Companies), each link with a description. The patch imports the workspace file again. It runs again
safely."""

from quickbooks_integration.setup.workspace import reload_sidebar_and_workspace


def execute():
	reload_sidebar_and_workspace()
