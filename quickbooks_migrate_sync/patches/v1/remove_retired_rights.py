"""Remove the Employee right that phase 4 round 2 gave the QuickBooks Manager role (one time)."""

from quickbooks_migrate_sync.setup.roles import remove_retired_rights


def execute():
	remove_retired_rights()
