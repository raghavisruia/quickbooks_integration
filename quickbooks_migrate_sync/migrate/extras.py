"""The last step of the migration (phase 9): budgets (D28), recurring templates (D29), and the
attachments of the migrated records (D30). It runs after the history, so each record that can
hold an attachment is in ERPNext before it.
"""

import frappe

from quickbooks_migrate_sync.api.query import query_where


def read_extras(client, connection) -> dict:
	"""The budgets and the recurring templates. The step reads the attachments itself, just before
	their downloads: a download link is valid for 15 minutes only (round 1 of phase 9)."""
	return {
		"budgets": query_where(client, "Budget", ""),
		"recurring": query_where(client, "RecurringTransaction", ""),
	}


def run(ctx, max_records: int | None = None) -> list[str]:
	from quickbooks_migrate_sync.api.attachments import attachables_of
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.engine.attachments import import_all
	from quickbooks_migrate_sync.migrate import budgets, recurring

	if "extras" not in ctx.data:
		return []
	ctx.counts = {}
	made = budgets.run(ctx) + recurring.run(ctx)
	if ctx.connection.attachments_enabled:
		# Each slice reads the attachments again (fresh links) and imports those with no row yet,
		# so a company with many files runs in many jobs (round 2 of phase 9).
		client = QuickBooksClient(ctx.connection)
		# The known rows in one query (round 3 of phase 9).
		known = set(
			frappe.get_all(
				"QuickBooks Record Map",
				filters={"connection": ctx.connection.name, "qbo_entity": "Attachable"},
				pluck="qbo_id",
			)
		)
		pending = [r for r in attachables_of(client) if str(r["Id"]) not in known]
		chunk = pending[:max_records] if max_records else pending
		for status, n in import_all(ctx.connection, chunk, client).items():
			ctx.counts[status] = ctx.counts.get(status, 0) + n
		ctx.more = len(pending) > len(chunk)
	return made
