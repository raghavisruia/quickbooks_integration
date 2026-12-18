"""The outbound hooks (SPEC 7.4 outbound flow 1-2, D22, D23, P7-S15, P7-S23).

`on_submit`, `on_cancel`, and `on_update` (masters) write the record map row of the document with
status Queued and queue the push job after the commit. A document that the inbound flow saved is
not sent back (loop prevention, P7-S18). A hook never fails the user's action (SPEC 4.3 rule 14):
it logs each error.
"""

import json

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

QUEUED, SYNCED, FAILED, IN_REVIEW, EXCLUDED = "Queued", "Synced", "Failed", "In Review", "Excluded"
TWO_WAY = "Two-way Sync"
CREATE, CANCEL, UPDATE = "create", "cancel", "update"


def on_submit(doc, method=None):
	safely(doc, CREATE)


def on_cancel(doc, method=None):
	safely(doc, CANCEL)


def on_update_master(doc, method=None):
	safely(doc, UPDATE)


def safely(doc, operation: str) -> None:
	if is_inbound(doc):
		return
	frappe.db.savepoint("qbo_outbound_hook")
	try:
		handle(doc, operation)
	except frappe.QueryDeadlockError, frappe.QueryTimeoutError:
		# The transaction of the user's action is lost: the action must fail and run again.
		raise
	except Exception as e:
		# The user's action stands (SPEC 4.3 rule 14). The row shows the failure, and the retry job
		# runs the hook work again; the error log has the cause.
		frappe.db.rollback(save_point="qbo_outbound_hook")
		frappe.log_error(
			title=_("QuickBooks outbound hook failed"), reference_doctype=doc.doctype, reference_name=doc.name
		)
		try:
			hook_failed(doc, e)
		except Exception:
			frappe.log_error(
				title=_("QuickBooks outbound status failed"),
				reference_doctype=doc.doctype,
				reference_name=doc.name,
			)


def hook_failed(doc, error: Exception) -> None:
	connection = connection_of(company_of(doc))
	if not connection:
		return
	row = row_of(connection.name, doc)
	from quickbooks_integration.api.errors import failure_reason, fault_reason, retry_message

	# The retry job runs the hook work again; the Error Log has the traceback of a fault.
	reason = failure_reason(error)
	if reason == fault_reason():
		reason = retry_message("prepare")
	row = set_status(connection, doc, row, QUEUED, None)
	row.db_set({"status": FAILED, "reason": reason, "retryable": 1})
	mark_form(doc, connection.name, FAILED, reason)


def is_inbound(doc) -> bool:
	"""Loop prevention (SPEC 7.4): the inbound flow and the migration mark the documents they save."""
	return bool(doc.flags.qbo_inbound or frappe.flags.qbo_amend or frappe.flags.qbo_inbound)


def connection_of(company: str | None):
	"""The two-way connection of the company. One company has one connection."""
	if not company:
		return None
	name = frappe.db.get_value("QuickBooks Connection", {"company": company, "mode": TWO_WAY})
	return frappe.get_doc("QuickBooks Connection", name) if name else None


def company_of(doc) -> str | None:
	if doc.meta.has_field("company"):
		return doc.get("company")
	# A master has no company: it belongs to each two-way connection. Version 1 has one.
	return frappe.db.get_value("QuickBooks Connection", {"mode": TWO_WAY}, "company")


def handle(doc, operation: str, counted: bool = False) -> None:
	"""`counted`: the retry job counted this try (phase 8 follow-up 5)."""
	from quickbooks_integration.mappers.outbound import (
		EXCLUDED_DOCTYPES,
		MASTER_DOCTYPES,
		REVIEW_DOCTYPES,
	)

	connection = connection_of(company_of(doc))
	if not connection:
		return
	row = row_of(connection.name, doc)
	if row and row.status == "Conflict":
		# A held conflict waits for the user's decision on the Review page (D17).
		return
	if operation == CANCEL:
		if not row and doc.doctype == "Stock Entry":
			# One QBO adjustment can have two stock entries: the cancel of one cancels the adjustment.
			row = row_of_second(connection.name, doc)
			doc = frappe.get_doc(row.document_type, row.document_name) if row else doc
		# D24: a cancel voids or deletes the QBO record, also of a document that came from QBO.
		if row and (row.qbo_id or row.origin == "ERPNext"):
			queue(connection, doc, row, CANCEL, counted=counted)
		return
	if row and row.origin == "QuickBooks" and doc.doctype not in MASTER_DOCTYPES:
		# The document came from QBO: its QBO record exists, and the inbound flow keeps it.
		return
	if doc.doctype not in MASTER_DOCTYPES and before_two_way(connection, doc):
		set_status(
			connection, doc, row, EXCLUDED, _("The document was made before two-way sync was enabled.")
		)
		return
	if doc.doctype in EXCLUDED_DOCTYPES:
		set_status(connection, doc, row, EXCLUDED, str(EXCLUDED_DOCTYPES[doc.doctype]))
		return
	if doc.doctype in REVIEW_DOCTYPES:
		from quickbooks_integration.engine.push_status import open_review

		row = set_status(connection, doc, row, IN_REVIEW, str(REVIEW_DOCTYPES[doc.doctype]))
		open_review(connection, doc, row, "Unsupported Structure", str(REVIEW_DOCTYPES[doc.doctype]))
		if doc.doctype in ("Delivery Note", "Purchase Receipt"):
			from quickbooks_integration.mappers.outbound.stock import release

			release(connection, doc)
		return
	if row and row.qbo_id and doc.doctype in MASTER_DOCTYPES:
		# A master update sends only the QBO fields whose ERPNext fields changed in this save, so a
		# name that the inbound flow made unique, or a QBO value that ERPNext does not keep, stays.
		keys = changed_keys(doc)
		if keys:
			queue(connection, doc, row, UPDATE, keys, counted=counted)
		return
	queue(connection, doc, row, UPDATE if row and row.qbo_id else CREATE, counted=counted)


def changed_keys(doc) -> list[str]:
	from quickbooks_integration.mappers.outbound.masters import CHILD_KEYS, FIELD_KEYS

	before = doc.get_doc_before_save()
	keys = {
		key
		for field, key in FIELD_KEYS.get(doc.doctype, {}).items()
		if not before or before.get(field) != doc.get(field)
	}
	for table, table_keys in CHILD_KEYS.get(doc.doctype, {}).items():
		if not before or child_values(before, table) != child_values(doc, table):
			keys.update(table_keys)
	return sorted(keys)


def child_values(doc, table: str) -> list:
	skip = {
		"name",
		"modified",
		"creation",
		"owner",
		"modified_by",
		"idx",
		"parent",
		"parenttype",
		"parentfield",
	}
	return [
		sorted((k, str(v)) for k, v in row.as_dict().items() if k not in skip) for row in doc.get(table) or []
	]


def before_two_way(connection, doc) -> bool:
	"""D23: only documents made after the user enabled two-way sync go to QBO (P7-S15)."""
	enabled = connection.get("two_way_enabled_on")
	return not enabled or get_datetime(doc.creation) < get_datetime(enabled)


def row_of(connection: str, doc):
	name = frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": connection, "document_type": doc.doctype, "document_name": doc.name},
	)
	return frappe.get_doc("QuickBooks Record Map", name) if name else None


def row_of_second(connection: str, doc):
	name = frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": connection, "second_document_type": doc.doctype, "second_document_name": doc.name},
	)
	return frappe.get_doc("QuickBooks Record Map", name) if name else None


def set_status(connection, doc, row, status: str, reason: str | None):
	"""The sync status and reason of the document (D23), on its row and on its form."""
	values = {"status": status, "reason": reason, "retryable": 0}
	if status != QUEUED:
		# A Queued row keeps the time of its last sync: the conflict check compares it (D17).
		values["last_synced"] = now_datetime()
	if row:
		row.db_set(values)
	else:
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Record Map",
				"connection": connection.name,
				"qbo_entity": entity_name(doc),
				"document_type": doc.doctype,
				"document_name": doc.name,
				"origin": "ERPNext",
				**values,
			}
		).insert(ignore_permissions=True)
	mark_form(doc, connection.name, status, reason)
	return row


def entity_name(doc) -> str:
	"""The QBO entity of the document, or its doctype when QBO has no form for it."""
	from quickbooks_integration.mappers.outbound import entity_of
	from quickbooks_integration.mappers.outbound.refs import OutboundReview

	try:
		return entity_of(doc)
	except OutboundReview:
		return doc.doctype


def mark_form(doc, connection: str, status: str, reason: str | None, qbo_id: str | None = None) -> None:
	"""The status on the form (D23). The connection field shows the form badge (SPEC 8)."""
	values = {"qbo_connection": connection, "qbo_sync_status": status, "qbo_sync_reason": reason}
	if status == SYNCED:
		# "Last synced" is the time of a sync that worked, not of a failure or a review.
		values["qbo_last_synced"] = now_datetime()
	if qbo_id:
		values["qbo_id"] = qbo_id
	values = {k: v for k, v in values.items() if doc.meta.has_field(k)}
	if values:
		frappe.db.set_value(doc.doctype, doc.name, values, update_modified=False)


def queue(connection, doc, row, operation: str, keys: list[str] | None = None, counted: bool = False) -> None:
	"""Store the operation that waits (and the master fields of an update), then queue the job. The
	job id has the change time of the document: a save during a running push gets its own job."""
	row = set_status(connection, doc, row, QUEUED, None)
	pending = {"pending_operation": operation}
	if operation == UPDATE:
		# None (no list): each field goes, as for "ERPNext wins" and "Keep ERPNext". A later save
		# keeps a full update that waits (round 3 of phase 7).
		full_waits = row.pending_operation == UPDATE and not row.pending_fields
		known = frappe.parse_json(row.pending_fields) if row.pending_fields else []
		pending["pending_fields"] = (
			json.dumps(sorted(set(known) | set(keys))) if keys and not full_waits else None
		)
	row.db_set(pending)
	queue_job(row.name, operation, connection.name, str(doc.modified), counted=counted)


def queue_job(
	row_name: str, operation: str, connection_name: str, key: str, now: bool = False, counted: bool = False
):
	"""Queue the push job of a row. The job runs in its own transaction, after the sync lock. `now`:
	run it at once in tests (the retry and "Try again" of a review item)."""
	return frappe.enqueue(
		"quickbooks_integration.engine.push.push",
		queue="short",
		job_id=f"qbo-push::{row_name}::{operation}::{key}",
		deduplicate=True,
		enqueue_after_commit=True,
		now=now and bool(frappe.flags.in_test),
		row_name=row_name,
		operation=operation,
		connection_name=connection_name,
		# The retry job counted this try: a lock miss gives it back (round 3 of phase 8).
		counted=counted,
	)
