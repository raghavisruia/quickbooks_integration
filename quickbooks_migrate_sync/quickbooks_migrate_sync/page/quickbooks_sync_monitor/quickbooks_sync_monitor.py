"""Whitelisted methods of the QuickBooks Sync Monitor page (engine/monitor.py).

Reading needs read on the connection, so an Accounts Manager can read the page (SPEC 7.2). The
retry needs write on the connection.
"""

import json

import frappe

from quickbooks_migrate_sync.engine import monitor


def _read(connection: str) -> None:
	frappe.has_permission("QuickBooks Connection", "read", connection, throw=True)


@frappe.whitelist(methods=["GET", "POST"])
def get_monitor(
	connection: str,
	status: str | None = None,
	entity: str | None = None,
	origin: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	start: int = 0,
) -> dict:
	_read(connection)
	filters = {"entity": entity, "origin": origin, "from_date": from_date, "to_date": to_date}
	return {
		"summary": monitor.summary(connection, **filters),
		**monitor.rows(connection, start=start, status=status, **filters),
		"can_write": bool(frappe.has_permission("QuickBooks Connection", "write", connection)),
	}


@frappe.whitelist(methods=["GET"])
def export_rows(
	connection: str,
	status: str | None = None,
	entity: str | None = None,
	origin: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
) -> None:
	_read(connection)
	frappe.has_permission("QuickBooks Record Map", "export", throw=True)
	content = monitor.export(
		connection, status=status, entity=entity, origin=origin, from_date=from_date, to_date=to_date
	)
	frappe.response.update(
		{"filename": f"quickbooks-sync-{connection}.xlsx", "filecontent": content, "type": "binary"}
	)


@frappe.whitelist(methods=["POST"])
def retry_rows(connection: str, names: str | list) -> dict:
	"""The bulk retry runs as a job: each row calls QBO, and a web request must stay short."""
	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	rows = json.loads(names) if isinstance(names, str) else names
	frappe.enqueue(
		"quickbooks_migrate_sync.engine.monitor.retry",
		queue="long",
		job_id=f"qbo-bulk-retry::{connection}::{frappe.generate_hash(length=8)}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection=connection,
		names=rows,
	)
	return {"queued": len(rows)}
