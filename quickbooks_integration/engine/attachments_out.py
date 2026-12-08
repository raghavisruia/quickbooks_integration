"""Outbound attachments (D30, P9-S05): in two-way sync, a File attached to a synced ERPNext document
goes to QBO as an Attachable of its record (engine/attachments.py has the inbound side)."""

import mimetypes
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import cint

from quickbooks_integration.api import attachments as api
from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.attachments import ENTITY, EXCLUDED, FAILED, SYNCED, sending, too_large


def on_file_insert(doc, method=None) -> None:
	"""File hook: queue the push of a file on a synced document in two-way sync. A fault here must
	not stop the file upload in ERPNext."""
	try:
		queue_push(doc)
	except Exception:
		frappe.log_error(title=f"QuickBooks attachment {doc.name} was not queued")


def queue_push(doc) -> None:
	if doc.flags.qbo_inbound or doc.is_folder or not doc.attached_to_doctype or not doc.attached_to_name:
		return
	row = synced_row(doc.attached_to_doctype, doc.attached_to_name)
	if not row:
		return
	if sending(frappe.get_cached_doc("QuickBooks Connection", row.connection)):
		enqueue_push(doc.name, row.connection)


def queue_existing(doc) -> None:
	"""After the first push of a document: queue each file that it had before, with no row yet."""
	for name in frappe.get_all(
		"File",
		filters={"attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "is_folder": 0},
		pluck="name",
	):
		if not frappe.db.exists(
			"QuickBooks Record Map", {"qbo_entity": ENTITY, "document_type": "File", "document_name": name}
		):
			queue_push(frappe.get_doc("File", name))


def enqueue_push(file_name: str, connection_name: str) -> None:
	frappe.enqueue(
		"quickbooks_integration.engine.attachments_out.push_file",
		queue="short",
		job_id=f"qbo-file::{file_name}",
		deduplicate=True,
		enqueue_after_commit=True,
		file_name=file_name,
		connection_name=connection_name,
	)


def synced_row(doctype: str, name: str):
	found = frappe.get_all(
		"QuickBooks Record Map",
		filters={"document_type": doctype, "document_name": name, "qbo_id": ("is", "set"), "status": SYNCED},
		fields=["name", "connection", "qbo_entity", "qbo_id"],
		limit=1,
	)
	return found[0] if found else None


def push_file(file_name: str, connection_name: str) -> str:
	"""Job: upload one File to the QBO record of its document. The job checks the switch, the
	mode, and the pause again, because they can change after the file was queued."""
	from quickbooks_integration.api.client import QuickBooksClient

	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	if not sending(connection) or not frappe.db.exists("File", file_name):
		return EXCLUDED
	file = frappe.get_doc("File", file_name)
	key = f"file-{file.name}"
	done = frappe.db.get_value(
		"QuickBooks Record Map",
		{
			"connection": connection_name,
			"qbo_entity": ENTITY,
			"document_type": "File",
			"document_name": file.name,
		},
		"status",
	)
	if done in (SYNCED, EXCLUDED):
		return done
	row = synced_row(file.attached_to_doctype, file.attached_to_name)
	reason = too_large(connection, file.file_size) if row else _("The document is not in QuickBooks.")
	if reason:
		store_outbound(connection_name, {"Id": key}, EXCLUDED, file.name, reason)
		return EXCLUDED
	if file.is_remote_file:
		# A link to another site has no bytes here (round 3 of phase 9).
		store_outbound(
			connection_name, {"Id": key}, EXCLUDED, file.name, _("The file is a link, not a stored file.")
		)
		return EXCLUDED
	try:
		# The raw bytes: get_content() decodes a text file, and the encode would change them.
		content = Path(file.get_full_path()).read_bytes()
		kind = mimetypes.guess_type(file.file_name)[0] or "application/octet-stream"
		record = api.upload(
			QuickBooksClient(connection),
			row.qbo_entity,
			row.qbo_id,
			file.file_name,
			kind,
			content,
			f"qms-{key}",
		)
	except Exception as e:
		reason = failure_reason(e)
		frappe.log_error(
			title=_("QuickBooks attachment upload failed"), reference_doctype="File", reference_name=file.name
		)
		stored = store_outbound(connection_name, {"Id": key}, FAILED, file.name, reason)
		stored.db_set("retry_count", cint(stored.retry_count) + 1)
		return FAILED
	# The row of the QBO id replaces the row of an earlier try, so the inbound import finds it.
	frappe.db.delete(
		"QuickBooks Record Map", {"connection": connection_name, "qbo_entity": ENTITY, "qbo_id": key}
	)
	store_outbound(connection_name, record, SYNCED, file.name)
	return SYNCED


def store_outbound(connection_name: str, record: dict, status: str, file_name: str, reason=None):
	row = record_map.store(connection_name, ENTITY, record, status, "File", file_name, reason)
	row.db_set("origin", "ERPNext")
	return row
