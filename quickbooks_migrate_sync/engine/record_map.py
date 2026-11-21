"""Record map rows: one row for each pair of a QBO record and an ERPNext document (SPEC 7.2)."""

import frappe
from frappe.utils import get_datetime, now_datetime

DONE_STATUSES = ("Synced", "In Review", "Excluded")
# The reason of a row that an accepted pair of the match step made (path 2).
MATCHED = "Matched by name."


def is_pair(row) -> bool:
	return bool(row and row.reason == MATCHED and row.document_name)


def find(connection: str, entity: str, qbo_id: str):
	name = frappe.db.get_value(
		"QuickBooks Record Map", {"connection": connection, "qbo_entity": entity, "qbo_id": str(qbo_id)}
	)
	return frappe.get_doc("QuickBooks Record Map", name) if name else None


def is_current(row, record: dict) -> bool:
	"""True when the row holds this version of the record and its document still exists."""
	if not row or row.status not in DONE_STATUSES or row.qbo_sync_token != str(record.get("SyncToken")):
		return False
	if row.status == "Excluded" or not row.document_name:
		# An exclusion can depend on the site (a missing dimension, a missing line item), so
		# each run evaluates it again. It costs no QuickBooks call.
		return False
	return bool(frappe.db.exists(row.document_type, row.document_name))


def store(connection: str, entity: str, record: dict, status: str, doctype=None, name=None, reason=None):
	"""Insert or update the row of a QBO record. The unique index on the QBO record makes it safe."""
	values = {
		"qbo_sync_token": str(record.get("SyncToken") or ""),
		"qbo_last_updated": qbo_time(record),
		"document_type": doctype,
		"document_name": name,
		"origin": "QuickBooks",
		"status": status,
		"reason": reason,
		"last_synced": now_datetime(),
	}
	row = find(connection, entity, record["Id"])
	if row:
		row.update(values)
		row.save(ignore_permissions=True)
		return row
	return frappe.get_doc(
		{
			"doctype": "QuickBooks Record Map",
			"connection": connection,
			"qbo_entity": entity,
			"qbo_id": str(record["Id"]),
			**values,
		}
	).insert(ignore_permissions=True)


def qbo_time(record: dict):
	value = (record.get("MetaData") or {}).get("LastUpdatedTime")
	if not value:
		return None
	# QBO sends an offset. The site stores naive datetimes in the system time zone.
	return get_datetime(value[:19].replace("T", " "))
