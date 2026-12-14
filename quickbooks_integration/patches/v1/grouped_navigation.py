"""The sidebar and the workspace of 11 Dec 2026, in the layout of the TaxJar app. The sidebar has
Home and three groups: Setup, Reports and Other. The workspace has the setup alert and three cards:
Manage, Reports and Other. The patch imports both files again. It runs again safely."""

from quickbooks_integration.setup.workspace import reload_sidebar_and_workspace


def execute():
	reload_sidebar_and_workspace()
