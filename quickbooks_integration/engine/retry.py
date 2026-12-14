"""The retry job (SPEC 7.4 outbound/inbound flow, P6-S13): each 15 minutes, each retryable failure is
read from QBO and mapped again, up to 5 times, under the sync lock of the connection.

As in TaxJar (14 Dec 2026), only a failure that a later try can clear is tried again, and only up to
5 times; after that a person retries from the Exceptions or Activity page. The wait between two
tries grows (BACKOFF_MINUTES), so a long outage does not use up the tries in one hour, and one run
tries at most RETRIES_PER_RUN rows of a connection."""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import inbound
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.engine.poll import (
	MAX_RETRIES,
	SYNC_MODES,
	not_polling,
	release_after_commit,
	take_sync_lock,
)
from quickbooks_integration.engine.registry import registry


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


# The wait before the try after the n-th failure: 5 minutes, 30 minutes, 2 hours, 6 hours, a day.
BACKOFF_MINUTES = (5, 30, 120, 360, 1440)
RETRIES_PER_RUN = 50


def due(row, now=None) -> bool:
	"""A failure is due for its next try when its wait is over. The wait grows with each try."""
	wait = BACKOFF_MINUTES[min(cint(row.retry_count), len(BACKOFF_MINUTES) - 1)]
	return not row.modified or get_datetime(row.modified) <= add_to_date(now or now_datetime(), minutes=-wait)


def retry_connection(connection) -> int:
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={
			"connection": connection.name,
			"status": "Failed",
			"retryable": 1,
			"retry_count": ("<", MAX_RETRIES),
		},
		fields=["name", "qbo_entity", "qbo_id", "retry_count", "origin", "pending_operation", "modified"],
		order_by="modified asc",
	)
	rows = [row for row in rows if due(row)][:RETRIES_PER_RUN]
	for row in rows:
		frappe.db.set_value("QuickBooks Record Map", row.name, "retry_count", cint(row.retry_count) + 1)
		retry_row(connection, row)
		if cint(row.retry_count) + 1 >= MAX_RETRIES:
			last_try(row.name)
	return len(rows)


def last_try(name: str) -> None:
	"""After the last automatic try, a failure no longer says that the app tries again."""
	from quickbooks_integration.api.retry_texts import stopped_reason

	current = frappe.db.get_value(
		"QuickBooks Record Map", name, ["status", "retryable", "reason", "retry_count"], as_dict=True
	)
	if not current or current.status != "Failed" or not cint(current.retryable):
		return
	reason = stopped_reason(current.reason, cint(current.retry_count))
	if reason != current.reason:
		set_row(name, {"reason": reason})


def retry_push(row_name: str) -> str:
	"""An outbound failure: send the document again (P7-S24). A cancelled document sends its void.
	An error of this row stays on the row, so the rows after it still run (round 3 of phase 7)."""
	from quickbooks_integration.engine.outbound import CANCEL, CREATE, UPDATE, handle, queue_job

	row = frappe.get_doc("QuickBooks Record Map", row_name)
	frappe.db.savepoint("qbo_retry_push")
	try:
		if not frappe.db.exists(row.document_type, row.document_name):
			row.db_set({"retryable": 0, "reason": _("The document no longer exists in ERPNext.")})
			return inbound.FAILED
		if row.pending_operation:
			# The job runs in its own transaction, after the lock (phase 7 follow-up 2).
			result = queue_job(
				row.name,
				row.pending_operation,
				row.connection,
				frappe.generate_hash(length=8),
				now=True,
				counted=True,
			)
			return result if isinstance(result, str) else "Queued"
		# The hook failed before it queued anything: run its checks again (D23, SPEC 6.3), which
		# queue the push (round 2 of phase 7).
		doc = frappe.get_doc(row.document_type, row.document_name)
		handle(doc, CANCEL if doc.docstatus == 2 else UPDATE if row.qbo_id else CREATE, counted=True)
		return frappe.db.get_value("QuickBooks Record Map", row.name, "status")
	except frappe.QueryDeadlockError, frappe.QueryTimeoutError:
		# The transaction is lost: the job must stop and run again (phase 7 follow-up 3).
		raise
	except Exception as e:
		frappe.db.rollback(save_point="qbo_retry_push")
		reason = failure_reason(e)
		set_row(row.name, {"reason": reason})
		frappe.log_error(
			title=_("QuickBooks retry failed"),
			reference_doctype="QuickBooks Record Map",
			reference_name=row.name,
		)
		return inbound.FAILED


def retry_row(connection, row) -> str:
	"""Read one failed transaction from QBO and map it again. An error of this row stays on the row,
	so the next rows and connections still run. A record that QBO no longer has is not retried."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.errors import QuickBooksAPIError
	from quickbooks_integration.api.query import BODY_KEYS

	if row.get("pending_operation") or (row.get("origin") == "ERPNext" and not row.get("qbo_id")):
		return retry_push(row.name)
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
		reason = failure_reason(e)
		values = {"reason": reason}
		if gone or not (isinstance(e, QuickBooksAPIError) and e.info.retryable):
			values["retryable"] = 0
		set_row(row.name, values)
		frappe.log_error(
			title=_("QuickBooks retry failed"),
			reference_doctype="QuickBooks Record Map",
			reference_name=row.name,
		)
		return inbound.FAILED


def set_row(name: str, values: dict) -> None:
	"""Write through the document, so the open form gets the new reason (Phase 12, P12-S05)."""
	if frappe.db.exists("QuickBooks Record Map", name):
		frappe.get_doc("QuickBooks Record Map", name).db_set(values)
