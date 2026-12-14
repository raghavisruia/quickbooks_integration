"""The QuickBooks status row of an ERPNext document (Phase 12, wireframe W10).

The row shows one status in plain words with a color, a sentence for the hover card, and one link.
No row shows when the company has no connection, or when the connection is in Migrate mode.
"""

from urllib.parse import urlencode

import frappe
from frappe import _

from quickbooks_integration.engine import monitor

ROW_FIELDS = [
	"name",
	"connection",
	"qbo_entity",
	"qbo_id",
	"status",
	"reason",
	"last_synced",
	"retryable",
	"pending_operation",
	"modified",
]
NO_SYNC_MODES = ("Not Started", "Migrate")
THEMES = {
	"Synced": "green",
	"Queued": "blue",
	"Failed": "red",
	"In Review": "amber",
	"Conflict": "red",
	"Excluded": "gray",
}
UPDATE_EVENT = "qbo_document_sync_update"


def row_of(doctype: str, name: str):
	return frappe.db.get_value(
		"QuickBooks Record Map", {"document_type": doctype, "document_name": name}, ROW_FIELDS, as_dict=True
	) or frappe.db.get_value(
		"QuickBooks Record Map",
		{"second_document_type": doctype, "second_document_name": name},
		ROW_FIELDS,
		as_dict=True,
	)


def connection_of(doctype: str, name: str, row) -> str | None:
	if row:
		return row.connection
	meta = frappe.get_meta(doctype)
	if not meta.has_field("company"):
		return None
	company = frappe.db.get_value(doctype, name, "company")
	return frappe.db.get_value("QuickBooks Connection", {"company": company}) if company else None


@frappe.whitelist(methods=["GET", "POST"])
def get_document_sync(doctype: str, name: str) -> dict | None:
	"""The status row of the document, or None when no row shows."""
	frappe.has_permission(doctype, "read", name, throw=True)
	return document_status(doctype, name)


def document_status(doctype: str, name: str) -> dict | None:
	row = row_of(doctype, name)
	connection_name = connection_of(doctype, name, row)
	if not connection_name:
		return None
	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	if connection.mode in NO_SYNC_MODES:
		return None
	docstatus = frappe.db.get_value(doctype, name, "docstatus") or 0
	if not row:
		if docstatus == 0 and connection.mode == "Two-way Sync":
			return {
				"label": _("Submit to sync"),
				"theme": "amber",
				"text": _("Submit this document to sync it with QuickBooks."),
			}
		return None
	status = {**row_status(row, docstatus, connection.mode), **row_links(connection, row)}
	if is_stuck(row):
		status.update(not_sent(status))
	return status


def is_stuck(row) -> bool:
	"""A queued push that waits longer than a sync takes: no job sends it (a worker stopped)."""
	from frappe.utils import add_to_date, now_datetime

	from quickbooks_integration.engine.monitor_rows import STALE_MINUTES, is_stale

	return is_stale(row, add_to_date(now_datetime(), minutes=-STALE_MINUTES))


def not_sent(status: dict) -> dict:
	""" "Queued" promises a job that is not there, so the form says "Not sent" in orange, with the
	words of the sync page. A retry sends it again."""
	from quickbooks_integration.engine.monitor_rows import not_sent as page_words

	can_write = bool(frappe.has_permission("QuickBooks Connection", "write", status["connection"]))
	return {**page_words(can_write), "can_retry": can_write}


def row_status(row, docstatus: int, mode: str | None = None) -> dict:
	"""The label, the color, and the sentence of a record map row (W10)."""
	status = row.status
	# A cancel that reached the other system is Synced with its reason (a void, a delete, or the
	# ERPNext cancel text; 14 Dec 2026). A Synced row with no reason was cancelled in ERPNext only:
	# only Two-way Sync sends the cancel to QuickBooks (round 4 of phase 12).
	if status in ("Synced", "Excluded") and docstatus == 2:
		both = bool(row.get("reason")) or mode == "Two-way Sync"
		return {
			"label": _("Cancelled"),
			"theme": "gray",
			"text": row.reason
			or (_("Cancelled in both systems.") if both else _("Cancelled in ERPNext only.")),
		}
	# Only a void that QuickBooks refused fails to cancel: the row waits with "cancel" (rounds 1, 2).
	if status == "Failed" and docstatus == 2 and row.get("pending_operation") == "cancel":
		return {
			"label": _("Failed to cancel"),
			"theme": "red",
			"text": row.reason or _("QuickBooks did not void the record."),
		}
	labels = {
		"Synced": _("Synced"),
		"Queued": _("Queued"),
		"Failed": _("Failed"),
		"In Review": _("In Review"),
		"Conflict": _("Conflict"),
		"Excluded": _("Excluded"),
	}
	texts = {
		"Queued": _("Waiting to sync with QuickBooks."),
		"Excluded": _("The app keeps this document out of QuickBooks."),
	}
	return {
		"label": labels.get(status, status),
		"theme": THEMES.get(status, "gray"),
		# A synced row shows "Synced {time}" in the browser, from last_synced.
		"text": row.reason or texts.get(status),
		"last_synced": row.last_synced if status == "Synced" else None,
	}


def row_links(connection, row) -> dict:
	"""One link for the hover card: the review item for a row in review, else the QuickBooks page."""
	can_write = frappe.has_permission("QuickBooks Connection", "write", row.connection)
	links = {
		"status": row.status,
		"connection": row.connection,
		"qbo_entity": row.qbo_entity,
		"can_retry": row.status == "Failed" and bool(can_write),
	}
	if row.status in ("In Review", "Conflict"):
		item = frappe.db.get_value("QuickBooks Review Item", {"record_map": row.name, "status": "Open"})
		if item and frappe.has_permission("QuickBooks Review Item", "read", item):
			links["link"] = {
				"label": _("Open the review item"),
				# The Review page opens on this one item, with its actions (the form has none).
				"url": f"/desk/quickbooks-review?{urlencode({'connection': row.connection, 'item': item})}",
			}
			return links
	if row.qbo_id:
		links["link"] = {
			"label": _("Open in QuickBooks"),
			"url": monitor.qbo_url(monitor.qbo_base(connection), row.qbo_entity, row.qbo_id),
			"external": True,
		}
	return links


@frappe.whitelist(methods=["POST"])
def retry_document(doctype: str, name: str) -> dict:
	frappe.has_permission(doctype, "read", name, throw=True)
	row = row_of(doctype, name)
	if not row:
		frappe.throw(_("The document has no QuickBooks record."), title=_("No Record"))
	frappe.has_permission("QuickBooks Connection", "write", row.connection, throw=True)
	# A job, as for the sync page: the retry can wait for the lock and call QuickBooks (round 1).
	frappe.enqueue(
		"quickbooks_integration.engine.monitor.retry",
		queue="long",
		# One retry of a row at a time: a second click joins the queued job (round 2 of phase 12).
		job_id=f"qbo-doc-retry::{row.name}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection=row.connection,
		names=[row.name],
	)
	return {"queued": 1}


def publish_update(row) -> None:
	"""Tell the open form of the document that its status changed (P12-S05)."""
	for doctype, name in (
		(row.document_type, row.document_name),
		(row.second_document_type, row.second_document_name),
	):
		if doctype and name:
			frappe.publish_realtime(
				UPDATE_EVENT,
				{"doctype": doctype, "name": name},
				doctype=doctype,
				docname=name,
				after_commit=True,
			)
