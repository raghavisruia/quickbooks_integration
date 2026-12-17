"""The QuickBooks webhook endpoint (SPEC 5.3, D15, P6-S08 to P6-S10).

Intuit sends CloudEvents in a JSON array, with the HMAC-SHA256 of the raw body under the
connection's verifier token in the header `intuit-signature` (base64). A wrong signature gets
401 and stores nothing. A right one stores each event once (the event ID is unique), queues
the processing, and returns 200 before any API call. The job reads only the records that the
events name (14 Dec 2026); the poll is the safety net. A merge event also moves the record map row
of the removed record (SPEC 7.4 "Merges").
"""

import base64
import hashlib
import hmac
import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.engine.sync_user import as_sync_user

SIGNATURE_HEADER = "intuit-signature"


def signature_of(body: bytes, token: str) -> str:
	return base64.b64encode(hmac.new(token.encode(), body, hashlib.sha256).digest()).decode()


def verified_connections(body: bytes, signature: str | None) -> dict:
	"""realm ID to the names of the connections whose verifier token signed the body. A realm ID is
	unique in one environment; the event ID is unique for the whole table, so one event is stored
	once."""
	if not signature:
		return {}
	verified = {}
	for row in frappe.get_all(
		"QuickBooks Connection", fields=["name", "realm_id"], filters={"realm_id": ("is", "set")}
	):
		token = frappe.utils.password.get_decrypted_password(
			"QuickBooks Connection", row.name, "webhook_verifier_token", raise_exception=False
		)
		if token and hmac.compare_digest(signature_of(body, token), signature):
			verified.setdefault(row.realm_id, []).append(row.name)
	return verified


# Reviewed for guest access (phase 6): Intuit calls this endpoint with no session. It verifies the
# HMAC-SHA256 signature with a constant-time compare before it reads the events, makes no API
# call, and stores only the events of a connection whose verifier token signed the body.
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
def receive() -> dict:
	body = frappe.request.get_data() or b""
	connections = verified_connections(body, frappe.get_request_header(SIGNATURE_HEADER))
	if not connections:
		frappe.local.response.http_status_code = 401
		return {"ok": False}
	try:
		events = json.loads(body)
	except ValueError:
		frappe.local.response.http_status_code = 400
		return {"ok": False}
	stored = set()
	for event in events if isinstance(events, list) else [events]:
		if not isinstance(event, dict):
			continue
		for connection in connections.get(str(event.get("intuitaccountid"))) or []:
			if store_event(connection, event):
				stored.add(connection)
	for connection in stored:
		frappe.enqueue(
			"quickbooks_integration.api.webhooks.process_events",
			queue="short",
			job_id=f"qbo-webhook::{connection}",
			deduplicate=True,
			enqueue_after_commit=True,
			connection_name=connection,
		)
	return {"ok": True}


def store_event(connection: str, event: dict) -> bool:
	"""Store one event. A second delivery of the same event ID stores nothing (P6-S10)."""
	event_id = str(event.get("id") or "")
	if not event_id or frappe.db.exists("QuickBooks Webhook Event", {"event_id": event_id}):
		return False
	parts = str(event.get("type") or "").split(".")
	data = event.get("data") if isinstance(event.get("data"), dict) else {}
	frappe.db.savepoint("qbo_webhook_event")
	try:
		frappe.get_doc(
			{
				"doctype": "QuickBooks Webhook Event",
				"event_id": event_id,
				"realm_id": str(event.get("intuitaccountid")),
				"connection": connection,
				"entity": parts[1] if len(parts) > 2 else None,
				"operation": parts[2] if len(parts) > 2 else None,
				"qbo_id": str(event.get("intuitentityid") or ""),
				"deleted_id": str(data.get("deletedid") or "") or None,
				"event_time": event_time(event.get("time")),
				"status": "Received",
				"payload": json.dumps(event),
			}
		).insert(ignore_permissions=True)
	except frappe.DuplicateEntryError:
		# A second delivery at the same moment: the unique event ID keeps one row.
		frappe.db.rollback(save_point="qbo_webhook_event")
		return False
	return True


def event_time(value: str | None):
	from quickbooks_integration.engine.poll import system_time

	return system_time(value) if value else now_datetime()


# The events that one batch reads, and the batches that one job runs; the rest wait for the next job.
EVENTS_PER_BATCH = 100
BATCHES_PER_JOB = 10


@as_sync_user
def process_events(connection_name: str) -> None:
	"""Job: apply the merge events, then read from QuickBooks only the records that the other events
	name, and map them (webhook-first, 14 Dec 2026). The poll of the connection stays the safety
	net. It reads again until no event waits: an event stored while the job runs gets no job of
	its own, because the job id is taken (phase 10 review)."""
	for _batch in range(BATCHES_PER_JOB):
		events = frappe.get_all(
			"QuickBooks Webhook Event",
			filters={"connection": connection_name, "status": "Received"},
			fields=["name", "entity", "operation", "qbo_id", "deleted_id"],
			order_by="event_time asc",
			limit=EVENTS_PER_BATCH,
		)
		if not events:
			return
		process_some(connection_name, events)
		apply_events(connection_name, [event for event in events if not event.deleted_id])
	# More events wait than one job reads: the sweep job of the scheduler queues the next job.


def apply_events(connection_name: str, events: list) -> None:
	"""Read the named records by ID and map them, as a poll maps its changes. Anything that keeps
	this from running (another sync job, a paused connection, an error) leaves the work to the
	poll, which reads the same changes from its cursor."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.query import BODY_KEYS
	from quickbooks_integration.engine.poll import apply_changes, not_polling, queue_poll, start_run
	from quickbooks_integration.engine.sync_lock import release_after_commit, take_sync_lock

	targets = {}
	for event in events:
		entity = entity_name(event.entity)
		if entity and event.qbo_id and registry.get(entity):
			targets[(entity, str(event.qbo_id))] = (event.operation or "").lower() == "deleted"
	if not targets:
		return
	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	if not_polling(connection):
		return
	token = take_sync_lock(connection_name)
	if not token:
		queue_poll(connection_name)
		return
	frappe.db.savepoint("qbo_webhook_apply")
	try:
		client = QuickBooksClient(connection)
		changes = {}
		for (entity, qbo_id), deleted in targets.items():
			if deleted:
				record = {"Id": qbo_id, "status": "Deleted"}
			else:
				record = client.get(entity, qbo_id)[BODY_KEYS.get(entity, entity)]
			changes.setdefault(entity, []).append(record)
		run = start_run(connection_name, len(targets), None)
		run.db_set("run_type", "Webhook")
		apply_changes(connection, changes, run)
		run.db_set({"status": "Completed", "ended_at": now_datetime()})
	except Exception:
		frappe.db.rollback(save_point="qbo_webhook_apply")
		frappe.log_error(title=f"QuickBooks webhook records of {connection_name} failed")
		# The poll reads the same changes from its cursor.
		queue_poll(connection_name)
	finally:
		release_after_commit(connection_name, token)


def sweep_events() -> None:
	"""Scheduler (each 15 minutes): queue the job of each connection with an event that waits."""
	for name in frappe.get_all(
		"QuickBooks Webhook Event", filters={"status": "Received"}, pluck="connection", distinct=True
	):
		frappe.enqueue(
			"quickbooks_integration.api.webhooks.process_events",
			queue="short",
			job_id=f"qbo-webhook::{name}",
			deduplicate=True,
			enqueue_after_commit=True,
			connection_name=name,
		)


def cleanup_events() -> int:
	"""Daily: delete the processed events of each connection that are older than its log
	retention days."""
	from quickbooks_integration.api.log import cutoff_filters, retention_cutoffs

	cutoffs = retention_cutoffs()
	known = [name for name, _cutoff in cutoffs if name]
	total = 0
	for connection, cutoff in cutoffs:
		filters = {**cutoff_filters(connection, cutoff, known), "status": ("!=", "Received")}
		groups = [filters]
		if not connection:
			groups.append(
				{
					"connection": ("is", "not set"),
					"creation": filters["creation"],
					"status": ("!=", "Received"),
				}
			)
		for group in groups:
			names = frappe.get_all("QuickBooks Webhook Event", filters=group, pluck="name", limit=5000)
			for name in names:
				frappe.delete_doc("QuickBooks Webhook Event", name, ignore_permissions=True, force=True)
			total += len(names)
	return total


def process_some(connection_name: str, events: list) -> None:
	for event in events:
		status, error = "Processed", None
		if event.deleted_id:
			frappe.db.savepoint("qbo_merge")
			try:
				merge(connection_name, entity_name(event.entity), event.deleted_id, event.qbo_id)
			except Exception as e:
				# A merge that fails half-way leaves nothing behind.
				frappe.db.rollback(save_point="qbo_merge")
				status, error = "Failed", failure_reason(e)
				frappe.log_error(
					title=_("QuickBooks merge failed"),
					reference_doctype="QuickBooks Webhook Event",
					reference_name=event.name,
				)
		frappe.db.set_value(
			"QuickBooks Webhook Event",
			event.name,
			{"status": status, "error": error, "processed_at": now_datetime()},
		)


def entity_name(lower: str | None) -> str | None:
	return next((e for e in registry.entities() if e.lower() == (lower or "").lower()), None)


def merge(connection: str, entity: str | None, deleted_id: str, surviving_id: str) -> None:
	"""QBO merged a record into another one. The record map row of the removed record points to the
	surviving record, or is Excluded when the surviving record has a row already. The app never
	merges ERPNext documents: a review item tells the user to merge them (SPEC 7.4)."""
	old = record_map.find(connection, entity, deleted_id) if entity else None
	if not old:
		return
	new = record_map.find(connection, entity, surviving_id)
	if new:
		old.db_set({"status": "Excluded", "reason": _("Merged in QuickBooks into {0}.").format(surviving_id)})
		summary = _("QuickBooks merged {0} {1} into {2}, so merge {3} into {4} in ERPNext.").format(
			type_label(entity), deleted_id, surviving_id, old.document_name, new.document_name
		)
	else:
		old.db_set("qbo_id", surviving_id)
		summary = _(
			"QuickBooks merged {0} {1} into {2}, and {3} now maps to it, so check {3} in ERPNext."
		).format(type_label(entity), deleted_id, surviving_id, old.document_name)
	send_to_review(
		connection, entity, deleted_id, summary, 0, {"merged_into": surviving_id}, "Unsupported Structure"
	)
