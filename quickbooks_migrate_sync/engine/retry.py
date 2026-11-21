"""The retry job (SPEC 7.4 outbound/inbound flow, P6-S13): each 15 minutes, each retryable failure is
read from QBO and mapped again, up to 5 times, under the sync lock of the connection."""

import frappe
from frappe import _
from frappe.utils import cint

from quickbooks_migrate_sync.engine import inbound
from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.engine.poll import (
	MAX_RETRIES,
	SYNC_MODES,
	not_polling,
	release_after_commit,
	take_sync_lock,
)
from quickbooks_migrate_sync.engine.registry import registry


def retry_failures() -> None:
	"""Scheduler (each 15 minutes): try each retryable failure again, up to 5 times (SPEC 7.4)."""
	for name in frappe.get_all(
		"QuickBooks Connection", filters={"mode": ("in", SYNC_MODES), "paused": 0}, pluck="name"
	):
		connection = frappe.get_doc("QuickBooks Connection", name)
		token = None if not_polling(connection) else take_sync_lock(name)
		if not token:
			continue
		try:
			retry_connection(connection)
		finally:
			release_after_commit(name, token)


def retry_connection(connection) -> int:
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={
			"connection": connection.name,
			"status": "Failed",
			"retryable": 1,
			"retry_count": ("<", MAX_RETRIES),
		},
		fields=["name", "qbo_entity", "qbo_id", "retry_count"],
	)
	for row in rows:
		frappe.db.set_value("QuickBooks Record Map", row.name, "retry_count", cint(row.retry_count) + 1)
		retry_row(connection, row)
	return len(rows)


def retry_row(connection, row) -> str:
	"""Read one failed transaction from QBO and map it again. An error of this row stays on the row,
	so the next rows and connections still run. A record that QBO no longer has is not retried."""
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
	from quickbooks_migrate_sync.api.query import BODY_KEYS

	entry = registry.get(row.qbo_entity)
	if not entry or entry.kind != "transaction":
		return _("Only a transaction can be tried again.")
	frappe.db.savepoint("qbo_retry")
	try:
		record = QuickBooksClient(connection).get(row.qbo_entity, row.qbo_id)
		record = record[BODY_KEYS.get(row.qbo_entity, row.qbo_entity)]
		return inbound.process(MapperContext.for_connection(connection), row.qbo_entity, record, sync=True)
	except Exception as e:
		frappe.db.rollback(save_point="qbo_retry")
		gone = isinstance(e, QuickBooksAPIError) and e.info.kind == "not found"
		if gone and inbound.has_live_document(row.name):
			# QBO deleted the record after the failure: the delete cancels the document (D24).
			return inbound.delete(MapperContext.for_connection(connection), row.qbo_entity, row.qbo_id)
		reason = f"{type(e).__name__}: {frappe.utils.strip_html(str(e))}"[:500]
		values = {"reason": reason}
		if gone or not (isinstance(e, QuickBooksAPIError) and e.info.retryable):
			values["retryable"] = 0
		frappe.db.set_value("QuickBooks Record Map", row.name, values)
		return inbound.FAILED
