"""The cancel of an outbound document (D24, P7-S20): a void of the QBO record, or a delete where QBO
has no void (recorded in phase 7)."""

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.engine.outbound import EXCLUDED, SYNCED, set_status

VOID_PARAMS = {
	"Invoice": {"operation": "void"},
	"SalesReceipt": {"operation": "update", "include": "void"},
	"Payment": {"operation": "update", "include": "void"},
	"BillPayment": {"operation": "update", "include": "void"},
}


def cancel(connection, doc, row) -> str:
	"""D24: a cancel voids the QBO record, or deletes it where QBO has no void (P7-S20)."""
	close_outbound_items(doc)
	if not row.qbo_id:
		row.db_set({"pending_operation": None, "pending_fields": None})
		set_status(
			connection, doc, row, EXCLUDED, _("The document was cancelled before it went to QuickBooks.")
		)
		return EXCLUDED
	cancel_stock_pair(row)
	from quickbooks_integration.engine.push import client_of

	client = client_of(connection)
	entity = row.qbo_entity
	from quickbooks_integration.api.errors import KIND_NOT_FOUND, QuickBooksAPIError

	try:
		current = client.get(entity, row.qbo_id, reference=doc)[entity]
	except QuickBooksAPIError as e:
		if e.info.kind != KIND_NOT_FOUND:
			raise
		# QBO has no record any more: the cancel is done (phase 10 review).
		row.db_set({"pending_operation": None, "pending_fields": None})
		set_status(connection, doc, row, SYNCED, _("Deleted in QuickBooks."))
		return SYNCED
	keep_newer_version(connection, doc, row, entity, current)
	stub = {"Id": row.qbo_id, "SyncToken": current["SyncToken"]}
	if entity in VOID_PARAMS:
		record = client.write(entity, {**stub, "sparse": True}, params=VOID_PARAMS[entity], reference=doc)[
			entity
		]
		reason = _("The document was cancelled in ERPNext, so the QuickBooks record is void.")
		version = {
			"token": str(record.get("SyncToken")),
			"time": (record.get("MetaData") or {}).get("LastUpdatedTime"),
		}
	else:
		client.write(entity, stub, params={"operation": "delete"}, reference=doc)
		reason = _("The document was cancelled in ERPNext, so the QuickBooks record is deleted.")
		version = {"token": current["SyncToken"], "time": None}
	row.db_set(
		{
			"last_written_version": json.dumps(version),
			"qbo_sync_token": version["token"],
			"pending_operation": None,
			"pending_fields": None,
		}
	)
	# The cancel reached QuickBooks: Synced, as TaxJar keeps a cancel it sent (14 Dec 2026). The
	# cancelled document stops any later push.
	set_status(connection, doc, row, SYNCED, reason)
	return SYNCED


def cancel_stock_pair(row) -> None:
	"""An adjustment with an increase and a decrease is two stock entries. The user cancelled one, and
	QBO has one record, so the other entry is cancelled too."""
	if row.second_document_type != "Stock Entry":
		return
	from quickbooks_integration.engine.changes import cancel_documents
	from quickbooks_integration.mappers.outbound.refs import OutboundReview
	from quickbooks_integration.mappers.transactions.base import ReviewNeeded

	try:
		cancel_documents(row, _("The other stock entry of this QuickBooks adjustment was cancelled."))
	except ReviewNeeded as e:
		raise OutboundReview(e.category, e.summary) from None


def keep_newer_version(connection, doc, row, entity: str, current: dict) -> None:
	"""D17: a user changed the record in QBO after the last sync, so the conflict rule decides. A void
	or a delete would remove that change with no warning."""
	from quickbooks_integration.engine import record_map
	from quickbooks_integration.engine.conflict import ERPNEXT, decide
	from quickbooks_integration.engine.inbound import voided
	from quickbooks_integration.engine.push import ConflictKept

	if not row.payload_hash or voided(current) or record_map.same_version(row.payload_hash, current):
		return
	side = decide(connection, row, doc, current)
	if side != ERPNEXT:
		raise ConflictKept(side, entity, current)


def close_outbound_items(doc, reason: str | None = None) -> None:
	"""The document has nothing left to send (cancelled, or sent): its open outbound items close."""
	for name in frappe.get_all(
		"QuickBooks Review Item",
		filters={
			"document_type": doc.doctype,
			"document_name": doc.name,
			"status": "Open",
			"direction": "Outbound",
			"category": ("!=", "Conflict"),
		},
		pluck="name",
	):
		frappe.db.set_value(
			"QuickBooks Review Item",
			name,
			{
				"status": "Resolved",
				"reason": reason or _("The document was cancelled in ERPNext."),
				"resolved_on": now_datetime(),
			},
		)
