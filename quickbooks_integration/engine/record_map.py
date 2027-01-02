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


# Fields that change when another document links to the record (a payment of an invoice, a deposit
# of a payment), or that QBO keeps for itself. A change in only these is no edit (D18).
NOT_MATERIAL = frozenset(
	{
		"Balance",
		"HomeBalance",
		"LinkedTxn",
		"MetaData",
		"SyncToken",
		"EmailStatus",
		"PrintStatus",
		"DeliveryInfo",
		"TxnStatus",
		# QBO closes a purchase order when a bill is made from it.
		"POStatus",
		"UnappliedAmt",
		"RemainingCredit",
		"sparse",
		"domain",
	}
)


def material(record: dict) -> dict:
	"""The record without the top-level fields that are not material. A line keeps its LinkedTxn:
	the line links of a payment or a deposit say what it pays, so a change of them is an edit.

	QBO sends an empty field in the change feed that it leaves out of a read (FreeFormAddress:
	false), and it copies the name of a customer into each record of the customer. Neither is an edit
	of the record, so an empty field counts as absent, and a reference is its ID."""
	return {
		k: without_names(v) for k, v in sorted(record.items()) if k not in NOT_MATERIAL and not is_empty(v)
	}


def is_empty(value) -> bool:
	return value is None or value is False or value in ("", [], {})


def without_names(value):
	"""The value with each reference ({"value": "11", "name": "Cool Cars"}) reduced to its ID."""
	if isinstance(value, list):
		return [without_names(v) for v in value]
	if not isinstance(value, dict):
		return value
	if "value" in value and not set(value) - {"value", "name"}:
		return value["value"]
	return {k: without_names(v) for k, v in value.items()}


def hash_of(fields: dict) -> str:
	import hashlib
	import json

	return hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()


def material_hash(record: dict) -> str:
	"""The hash of the fields of a QBO record that an edit can change (round 2 of phase 6)."""
	return hash_of(material(record))


def same_version(payload_hash: str | None, record: dict) -> bool:
	"""True when the record has the material fields of the stored hash. A row from before 17 Dec 2026
	has the hash of the raw fields."""
	raw = {k: v for k, v in sorted(record.items()) if k not in NOT_MATERIAL}
	# The app stored the hash of an answer to a write, and only the change feed has this field.
	fed = {k: v for k, v in raw.items() if not (k == "FreeFormAddress" and v is False)}
	return bool(payload_hash) and payload_hash in (material_hash(record), hash_of(raw), hash_of(fed))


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
		# A row with no document keeps the date of the QuickBooks record; the row's controller uses the document's.
		"transaction_date": record.get("TxnDate"),
		"payload_hash": material_hash(record) if len(record) > 1 else None,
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


def posted(row) -> bool:
	"""A row whose document the app posted and that still exists. A Synced row whose document was
	deleted is not posted: the move makes it again (OI-23)."""
	return bool(
		row
		and row.status == "Synced"
		and row.document_name
		and frappe.db.exists(row.document_type, row.document_name)
	)
