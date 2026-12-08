"""The sidebar and the workspace of 4 Dec 2026: five links with no groups (Home, Companies,
Activity, Errors, Books check), and two workspace cards. The raw lists leave both; the menu of
Activity links them. The patch imports both files again. It runs again safely."""

from quickbooks_integration.setup.workspace import reload_sidebar_and_workspace


def execute():
	reload_sidebar_and_workspace()
