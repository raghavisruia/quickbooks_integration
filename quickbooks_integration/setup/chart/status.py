"""When the Accounts step of the setup is complete."""

from quickbooks_integration.setup.connection_rules import migration_started


def accounts_reviewed(connection) -> bool:
	"""The user applied the structure, or the move already wrote documents (the chart exists then)."""
	return bool(connection.get("chart_applied_on")) or migration_started(connection)
