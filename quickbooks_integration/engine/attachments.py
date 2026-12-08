"""Attachments in the two directions for synced documents (D30, P9-S04, P9-S05).

Inbound: a QBO Attachable on a record that the app synced becomes a private File on the ERPNext
document. The migration imports them, and a daily job imports the ones that QBO changed later and
tries the failed ones again. Outbound: in two-way sync, a File attached to a synced ERPNext
document goes to QBO as an Attachable of its record. Each file has a record map row, so no file
comes back as an echo. The connection switch turns both directions off, and a file over the size
limit of the connection is skipped with the reason on its row.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from quickbooks_integration.api import attachments as api
from quickbooks_integration.api.errors import (
	KIND_AUTH,
	KIND_NOT_FOUND,
	KIND_THROTTLE,
	QuickBooksAPIError,
	failure_reason,
)
from quickbooks_integration.engine import record_map

ENTITY = "Attachable"
SYNCED, EXCLUDED, FAILED = "Synced", "Excluded", "Failed"
PULL_KEY = "qbo_attachments_pulled:{0}"
MAX_TRIES = 5


def limit_bytes(connection) -> int:
	return cint(connection.attachment_size_limit_mb) * api.MB


def too_large(connection, size) -> str | None:
	if flt(size) <= limit_bytes(connection):
		return None
	return _("The file has {0} MB, and the limit of the connection is {1} MB.").format(
		round(flt(size) / api.MB, 2), cint(connection.attachment_size_limit_mb)
	)


def sending(connection) -> bool:
	return (
		connection.mode == "Two-way Sync" and not connection.paused and bool(connection.attachments_enabled)
	)


# ------------------------------------------------------------ inbound


def import_attachable(connection, record: dict, client=None) -> str:
	"""Make the File of one QBO Attachable. Return the status of its record map row."""
	row = record_map.find(connection.name, ENTITY, record["Id"])
	if row and row.document_name:
		# The app made this file (an upload), or an earlier run made it: keep it.
		return row.status
	if row and row.status == EXCLUDED and str(row.qbo_sync_token) == str(record.get("SyncToken")):
		return EXCLUDED
	target = target_of(connection, record)
	reason = (
		_("The file is not on a record that the app synced.")
		if not target
		else _("QuickBooks has a note here, not a file.")
		if not record.get("FileName")
		else too_large(connection, record.get("Size"))
	)
	if reason:
		record_map.store(connection.name, ENTITY, record, EXCLUDED, reason=reason)
		return EXCLUDED
	content = download(connection, record, client)
	# QBO can leave out the Size: the downloaded bytes are the real size (round 2 of phase 9).
	reason = too_large(connection, len(content))
	if reason:
		record_map.store(connection.name, ENTITY, record, EXCLUDED, reason=reason)
		return EXCLUDED
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": record["FileName"],
			"attached_to_doctype": target[0],
			"attached_to_name": target[1],
			"is_private": 1,
			"content": content,
		}
	)
	file.flags.qbo_inbound = True
	file.flags.ignore_permissions = True
	file.insert()
	record_map.store(connection.name, ENTITY, record, SYNCED, "File", file.name)
	return SYNCED


def download(connection, record: dict, client=None) -> bytes:
	"""The bytes of the file. A link that expired (15 minutes) gets one fresh read of the record."""
	try:
		return api.download(record)
	except QuickBooksAPIError as e:
		if e.response.status not in (401, 403):
			raise
	from quickbooks_integration.api.client import QuickBooksClient

	client = client or QuickBooksClient(connection)
	return api.download(client.get(ENTITY, record["Id"])[ENTITY])


def target_of(connection, record: dict) -> tuple[str, str] | None:
	"""The ERPNext document of the first QBO record of the Attachable that the app synced."""
	for ref in record.get("AttachableRef") or []:
		entity_ref = ref.get("EntityRef") or {}
		row = record_map.find(connection.name, entity_ref.get("type") or "", entity_ref.get("value") or "")
		if (
			row
			and row.document_type
			and row.document_name
			and frappe.db.exists(row.document_type, row.document_name)
		):
			return row.document_type, row.document_name
	return None


def import_all(connection, records: list[dict], client=None) -> dict:
	"""Import each Attachable in a savepoint. A failure is on its row, which the daily job tries
	again; the others go on."""
	counts = {}
	for record in records:
		frappe.db.savepoint("qbo_attachable")
		try:
			status = import_attachable(connection, record, client)
		except Exception as e:
			frappe.db.rollback(save_point="qbo_attachable")
			reason = failure_reason(e)
			frappe.log_error(
				title=_("QuickBooks attachment import failed"),
				reference_doctype="QuickBooks Connection",
				reference_name=connection.name,
			)
			row = record_map.store(connection.name, ENTITY, record, FAILED, reason=reason)
			row.db_set("retry_count", cint(row.retry_count) + 1)
			status = FAILED
		counts[status] = counts.get(status, 0) + 1
	return counts


def pull_daily() -> None:
	"""Daily job: queue the attachment pull of each sync connection with the switch on."""
	from quickbooks_integration.engine.poll import SYNC_MODES

	for name in frappe.get_all(
		"QuickBooks Connection",
		filters={"mode": ("in", SYNC_MODES), "paused": 0, "attachments_enabled": 1},
		pluck="name",
	):
		frappe.enqueue(
			"quickbooks_integration.engine.attachments.pull",
			queue="long",
			job_id=f"qbo-attachments::{name}",
			deduplicate=True,
			enqueue_after_commit=True,
			connection_name=name,
		)


def pull(connection_name: str) -> dict:
	"""Import the attachments that QBO changed since the last pull (the migration read sets the
	first mark), and try the failed rows of both directions again, up to MAX_TRIES each."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.engine.poll import qbo_time

	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	if not connection.attachments_enabled:
		return {}
	client = QuickBooksClient(connection)
	key = PULL_KEY.format(connection_name)
	since = frappe.db.get_default(key) or connection.cdc_cursor
	started = now_datetime()
	records = api.attachables_of(client, qbo_time(since) if since else None)
	failed = frappe.get_all(
		"QuickBooks Record Map",
		filters={
			"connection": connection_name,
			"qbo_entity": ENTITY,
			"status": FAILED,
			"retry_count": ("<", MAX_TRIES),
		},
		fields=["qbo_id", "document_name", "origin"],
	)
	known = {r["Id"] for r in records}
	for row in failed:
		if row.origin == "ERPNext" and row.document_name:
			from quickbooks_integration.engine.attachments_out import enqueue_push

			enqueue_push(row.document_name, connection_name)
		elif row.qbo_id not in known:
			fresh = read_again(client, connection_name, row.qbo_id)
			if fresh:
				records.append(fresh)
	counts = import_all(connection, records, client)
	frappe.db.set_default(key, str(started))
	return counts


def read_again(client, connection_name: str, qbo_id: str) -> dict | None:
	"""One failed Attachable, read again. A fault of the row's own counts a try, and a record that
	QBO deleted gets an Excluded row, so one row never stops the pull. A fault that holds for every
	row (auth, throttle, network) stops the pull and counts no try (phase 9 follow-ups 3 and 4).
	A failed token refresh raises QuickBooksAuthError, which this function does not catch."""
	from quickbooks_integration.api.transport import TransportError

	try:
		return client.get(ENTITY, qbo_id)[ENTITY]
	except (QuickBooksAPIError, TransportError) as e:
		if isinstance(e, TransportError) or e.info.kind in (KIND_AUTH, KIND_THROTTLE):
			raise
		row = record_map.find(connection_name, ENTITY, qbo_id)
		if isinstance(e, QuickBooksAPIError) and e.info.kind == KIND_NOT_FOUND:
			row.db_set({"status": EXCLUDED, "reason": _("QuickBooks no longer has the file.")})
		else:
			row.db_set("retry_count", cint(row.retry_count) + 1)
		return None
