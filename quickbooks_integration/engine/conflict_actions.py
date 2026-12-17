"""The decision on a held conflict (D17 "Hold for manual review", round 1 of phase 7).

"Keep QuickBooks" reads the QBO version and maps it over the ERPNext document. "Keep ERPNext"
takes the QBO token of now and sends the ERPNext version. Both close the Conflict item and free
the row, under the sync lock of the connection.
"""

import frappe
from frappe import _

KEEP_QBO = "Keep QuickBooks"
KEEP_ERPNEXT = "Keep ERPNext"
CONFLICT = "Conflict"


class Counts(frappe._dict):
	"""The counters that map_one writes, as a sync run has them; no run is stored for one record."""

	def set(self, key, value):
		self[key] = value


def keep(item, action: str) -> dict:
	from quickbooks_integration.engine.poll import release_after_commit, take_sync_lock

	if item.category != CONFLICT or not item.record_map:
		frappe.throw(_("Only a Conflict item has this action."), title=_("Not a Conflict"))
	row = frappe.get_doc("QuickBooks Record Map", item.record_map)
	if row.status != CONFLICT:
		frappe.throw(_("The record is not held as a conflict now."), title=_("Not Held"))
	token = take_sync_lock(item.connection)
	if not token:
		frappe.throw(
			_("A sync job of the connection runs now, so try again in a minute."), title=_("Sync Running")
		)
	try:
		current = read(row)
		if action == KEEP_QBO:
			status = keep_quickbooks(row, current)
		else:
			status = keep_erpnext(row, current)
	finally:
		release_after_commit(item.connection, token)
	return {"result": status}


def read(row) -> dict:
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.query import BODY_KEYS

	response = QuickBooksClient(row.connection).get(row.qbo_entity, row.qbo_id)
	return response[BODY_KEYS.get(row.qbo_entity, row.qbo_entity)]


def keep_quickbooks(row, record: dict) -> str:
	"""Map the QBO version over the ERPNext document, as the inbound flow does."""
	from quickbooks_integration.engine import inbound
	from quickbooks_integration.engine.mapper import MapperContext
	from quickbooks_integration.engine.registry import registry
	from quickbooks_integration.migrate.masters import map_one

	connection = frappe.get_doc("QuickBooks Connection", row.connection)
	ctx = MapperContext.for_connection(connection)
	entry = registry.get(row.qbo_entity)
	row.db_set({"status": "Synced", "reason": None, "pending_operation": None, "pending_fields": None})
	if entry.kind == "transaction":
		return inbound.process(ctx, row.qbo_entity, record, sync=True)
	counts = Counts(records_skipped=0, records_failed=0)
	map_one(ctx, row.qbo_entity, frappe.get_attr(entry.module), record, [record], counts)
	return frappe.db.get_value("QuickBooks Record Map", row.name, "status")


def keep_erpnext(row, record: dict) -> str:
	"""Send the ERPNext version with the QBO token of now (the push writes it once)."""
	from quickbooks_integration.engine.outbound import UPDATE, queue

	connection = frappe.get_doc("QuickBooks Connection", row.connection)
	from quickbooks_integration.engine.record_map import material_hash

	# The user saw this QBO version and decided against it: it is no new conflict for the push.
	row.db_set(
		{
			"status": "Queued",
			"qbo_sync_token": str(record.get("SyncToken")),
			"payload_hash": material_hash(record),
			"reason": None,
		}
	)
	queue(connection, frappe.get_doc(row.document_type, row.document_name), row, UPDATE)
	return "Queued"
