"""The push job (SPEC 7.4 outbound flow 3-6, D20, D24, P7-S20, P7-S21, P7-S24 to P7-S26, P7-S29).

The job resolves the payload first: a master that QBO does not have yet goes to QBO then and keeps
its row. Then it writes the payload with a request id from the row and the payload, and stores the
returned ID, token, and time as the last written version, under the sync lock of the connection,
so a poll cannot read the new record before its row exists. A stale token starts one read and one
new attempt, under the conflict rule. A cancel voids the QBO record, or deletes it where QBO has no
void (recorded in phase 7).
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from quickbooks_integration.api.errors import (
	KIND_STALE_TOKEN,
	QuickBooksAPIError,
	failure_reason,
	retry_message,
)
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.outbound import (
	CANCEL,
	EXCLUDED,
	FAILED,
	QUEUED,
	SYNCED,
	TWO_WAY,
	mark_form,
	row_of,
	set_status,
)
from quickbooks_integration.engine.push_status import (
	api_failure,
	check_close_date,
	check_totals,
	fail,
	kept,
	open_review,
)
from quickbooks_integration.mappers.outbound.refs import OutboundContext, OutboundReview

# QBO refuses a number that another document has.
DUPLICATE_NUMBER = "6140"
DOC_NUMBER_LENGTH = 21
FREE_NUMBER_TRIES = 5


class ConflictKept(Exception):
	"""The conflict rule kept the QBO version, or holds the record for review: nothing is written."""

	def __init__(self, side: str, entity: str | None = None, record: dict | None = None):
		super().__init__(side)
		self.side, self.entity, self.record = side, entity, record


def push(
	row_name: str,
	operation: str,
	locked: bool = False,
	connection_name: str | None = None,
	counted: bool = False,
) -> str:
	"""Job: send one document. Return the status of its row. `locked`: the caller holds the sync
	lock of the connection. The lock comes before the first read of the job, and the map row is
	read with a lock, so the job sees the work of a job that held the lock before it. The document
	is read with no lock (round 3 of phase 7): a job runs in its own transaction, which starts
	after the lock (phase 7 follow-up 2)."""
	from quickbooks_integration.engine.monitor import wait_for_lock
	from quickbooks_integration.engine.sync_lock import release_after_commit

	connection_name = connection_name or frappe.db.get_value("QuickBooks Record Map", row_name, "connection")
	token = None if locked else wait_for_lock(connection_name, tries=4, pause=5)
	try:
		return push_locked(row_name, operation, locked or bool(token), counted)
	finally:
		if token:
			release_after_commit(connection_name, token)


def push_locked(row_name: str, operation: str, has_lock: bool, counted: bool = False) -> str:
	row = frappe.get_doc("QuickBooks Record Map", row_name, for_update=True)
	connection = frappe.get_doc("QuickBooks Connection", row.connection)
	if not row.pending_operation:
		# Nothing waits: an earlier job sent it, or a rule ended it (round 3 of phase 7).
		return row.status
	if row.status == "Conflict":
		# A held conflict waits for the user's decision; "Keep ERPNext" sets Queued first, so a push
		# here would open a second item for the same record (phase 10 review).
		return row.status
	if not frappe.db.exists(row.document_type, row.document_name):
		row.db_set(
			{
				"status": FAILED,
				"retryable": 0,
				"pending_operation": None,
				"pending_fields": None,
				"reason": _("The document no longer exists in ERPNext."),
			}
		)
		return FAILED
	# No lock on the document: a payment or an edit of it must not wait for the QBO calls.
	doc = frappe.get_doc(row.document_type, row.document_name)
	operation = row.pending_operation
	if connection.mode != TWO_WAY:
		row.db_set({"pending_operation": None, "pending_fields": None})
		set_status(
			connection,
			doc,
			row,
			EXCLUDED,
			_("Two-way sync was off when the document was to go to QuickBooks."),
		)
		return EXCLUDED
	if cint(connection.paused) or not connection.can_run_jobs():
		fail(doc, row, retry_message("paused"), retryable=True)
		return FAILED
	if not has_lock:
		fail(
			doc,
			row,
			retry_message("busy"),
			retryable=True,
		)
		# A lock miss is no try of the document: the retry job counted it, so take it back (phase 8).
		if counted:
			row.db_set("retry_count", max(cint(row.retry_count) - 1, 0))
		return FAILED
	if operation != CANCEL and doc.meta.is_submittable and doc.docstatus != 1:
		# A cancel ran first (two workers): a cancelled document never goes as a new record.
		operation = CANCEL if doc.docstatus == 2 else None
		if not operation:
			return row.status
	run(connection, doc, row, operation)
	return frappe.db.get_value("QuickBooks Record Map", row.name, "status")


def run(connection, doc, row, operation: str) -> None:
	if operation == CANCEL:
		from quickbooks_integration.engine.push_cancel import cancel

		guarded(connection, doc, row, lambda: cancel(connection, doc, row), savepoint=True)
		return
	# The masters that the payload needs go to QBO here and keep their rows, also when the
	# document itself goes to review later (round 1 of phase 7).
	prepared = guarded(connection, doc, row, lambda: prepare(connection, doc, row), savepoint=False)
	if prepared:
		guarded(connection, doc, row, lambda: deliver(connection, doc, row, *prepared), savepoint=True)


def guarded(connection, doc, row, step, savepoint: bool):
	"""Run one step. Each error stays on the row of this document (SPEC 4.3 rule 14)."""
	if savepoint:
		frappe.db.savepoint("qbo_push")
	try:
		return step()
	except OutboundReview as e:
		rollback(savepoint)
		open_review(connection, doc, row, e.category, e.summary, e.detail)
	except ConflictKept as e:
		kept(doc, row, e.side, e.record)
	except QuickBooksAPIError as e:
		rollback(savepoint)
		api_failure(connection, doc, row, e)
	except Exception as e:
		rollback(savepoint)
		fail(doc, row, failure_reason(e), retryable=False)
		frappe.log_error(
			title=_("QuickBooks push failed"), reference_doctype=doc.doctype, reference_name=doc.name
		)
	return None


def rollback(savepoint: bool) -> None:
	if savepoint:
		frappe.db.rollback(save_point="qbo_push")


def client_of(connection):
	from quickbooks_integration.api.client import QuickBooksClient

	return QuickBooksClient(connection)


def prepare(connection, doc, row) -> tuple[str, dict]:
	from quickbooks_integration.mappers.outbound import build, entity_of

	entity = entity_of(doc)
	check_close_date(connection, doc)
	ctx = OutboundContext.for_doc(connection, doc, update=bool(row.qbo_id))
	payload = build(ctx, entity, doc)
	if row.qbo_id:
		if row.pending_fields:
			# A master update sends only the fields that changed in ERPNext (round 2 of phase 7).
			keys = set(frappe.parse_json(row.pending_fields))
			payload = {k: v for k, v in payload.items() if k in keys}
		payload = {**payload, "Id": row.qbo_id, "SyncToken": row.qbo_sync_token, "sparse": True}
	return entity, payload


def deliver(connection, doc, row, entity: str, payload: dict) -> dict:
	record = write(connection, doc, row, entity, payload)
	store(doc, row, entity, record)
	check_totals(connection, doc, row, entity, record)
	return record


def send(connection, doc, row) -> dict:
	return deliver(connection, doc, row, *prepare(connection, doc, row))


def write(connection, doc, row, entity: str, payload: dict) -> dict:
	"""The same push run two times sends one request id, so QBO makes one record (P7-S26)."""
	from quickbooks_integration.api.client import make_request_id

	client = client_of(connection)

	def send_once(body: dict) -> dict:
		key = make_request_id(
			connection.name, "POST", row.name, json.dumps(body, sort_keys=True, default=str)
		)
		return client.write(entity, body, request_id=key, reference=doc)[entity]

	try:
		try:
			return send_once(payload)
		except QuickBooksAPIError as e:
			if e.info.code != DUPLICATE_NUMBER or not payload.get("DocNumber"):
				raise
			return send_free_number(send_once, doc, payload, e)
	except QuickBooksAPIError as e:
		if e.info.kind != KIND_STALE_TOKEN or not row.qbo_id:
			raise
	# P7-S25: one read, then one new attempt with the fresh token, under the conflict rule.
	from quickbooks_integration.engine.conflict import ERPNEXT, decide

	current = client.get(entity, row.qbo_id, reference=doc)[entity]
	if not record_map.same_version(row.payload_hash, current):
		side = decide(connection, row, doc, current)
		if side != ERPNEXT:
			raise ConflictKept(side, entity, current)
	payload = {**payload, "SyncToken": current["SyncToken"]}
	return client.write(entity, payload, reference=doc)[entity]


def send_free_number(send_once, doc, payload: dict, error: QuickBooksAPIError) -> dict:
	"""QBO has another document with this number. A user cannot change the number of a submitted
	document, so the app adds a suffix. The form keeps the QBO number in its own field, and the note
	in QBO names the ERPNext document."""
	number, note = payload["DocNumber"], payload.get("PrivateNote") or ""
	if doc.name not in note:
		payload = {**payload, "PrivateNote": f"{doc.name}: {note}"[:4000]}
	for n in range(2, 2 + FREE_NUMBER_TRIES):
		suffix = f"-{n}"
		body = {**payload, "DocNumber": f"{number[: DOC_NUMBER_LENGTH - len(suffix)]}{suffix}"}
		try:
			return send_once(body)
		except QuickBooksAPIError as e:
			if e.info.code != DUPLICATE_NUMBER:
				raise
			error = e
	raise error


def store(doc, row, entity: str, record: dict) -> None:
	"""The last written version: the echo filter drops the inbound copy of this write."""
	version = {
		"token": str(record.get("SyncToken") or ""),
		"time": (record.get("MetaData") or {}).get("LastUpdatedTime"),
	}
	row.db_set(
		{
			"qbo_entity": entity,
			"qbo_id": str(record["Id"]),
			"qbo_sync_token": version["token"],
			"qbo_last_updated": record_map.qbo_time(record),
			"origin": row.origin or "ERPNext",
			"status": SYNCED,
			"reason": None,
			"retryable": 0,
			"retry_count": 0,
			"last_synced": now_datetime(),
			"last_written_version": json.dumps(version),
			"payload_hash": record_map.material_hash(record),
			"pending_operation": None,
			"pending_fields": None,
		}
	)
	mark_form(doc, row.connection, SYNCED, None, str(record["Id"]))
	from quickbooks_integration.engine.push_cancel import close_outbound_items

	close_outbound_items(doc, _("The document went to QuickBooks."))
	from quickbooks_integration.engine.attachments_out import queue_existing

	# A file attached before the first push goes now (D30, round 1 of phase 9).
	queue_existing(doc)
	if doc.meta.has_field("qbo_doc_number") and record.get("DocNumber"):
		frappe.db.set_value(
			doc.doctype, doc.name, "qbo_doc_number", record["DocNumber"], update_modified=False
		)


# Split out to keep each file under 300 lines (SPEC 4.3.16, phase 10).
from quickbooks_integration.engine.push_master import ignored, push_master
