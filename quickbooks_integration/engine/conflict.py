"""The conflict rules (D17, SPEC 7.4 inbound flow 4, P7-S19).

A conflict is a record that changed in the two systems after the last sync. The rule of the
connection decides which version stays: "QuickBooks wins" (default), "ERPNext wins", "Latest change
wins", or "Hold for manual review". Each conflict gets a Conflict review item: resolved at once,
or open when the rule holds it.
"""

import json

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from quickbooks_integration.engine import record_map

QBO_WINS, ERPNEXT_WINS, LATEST_WINS, HOLD = (
	"QuickBooks wins",
	"ERPNext wins",
	"Latest change wins",
	"Hold for manual review",
)
QUICKBOOKS, ERPNEXT, HELD, PENDING = "quickbooks", "erpnext", "hold", "pending"
CONFLICT = "Conflict"


def changed_in_erpnext(row) -> bool:
	"""An ERPNext change of the document waits to go to QBO: the hook stored it on the row after the
	last sync. A save that changes no QBO field queues nothing, so it is no conflict (phase 10
	review: a credit limit or another connection's save made false master conflicts)."""
	if not row or not row.document_name or not row.last_synced or not row.get("pending_operation"):
		return False
	modified = frappe.db.get_value(row.document_type, row.document_name, "modified")
	return bool(modified) and get_datetime(modified) > get_datetime(row.last_synced)


def decide(connection, row, doc, qbo_record: dict) -> str:
	"""Apply the rule of the connection, record the conflict, and return the side that stays."""
	rule = connection.conflict_rule or QBO_WINS
	if rule == ERPNEXT_WINS:
		side = ERPNEXT
	elif rule == LATEST_WINS:
		qbo_time = qbo_system_time(qbo_record)
		side = ERPNEXT if qbo_time and get_datetime(doc.modified) > qbo_time else QUICKBOOKS
	elif rule == HOLD:
		side = HELD
	else:
		side = QUICKBOOKS
	record(connection, row, doc, qbo_record, rule, side)
	return side


def qbo_system_time(record: dict):
	"""The QBO change time in the time zone of the site, from its offset (round 1 of phase 7)."""
	from datetime import datetime
	from zoneinfo import ZoneInfo

	from frappe.utils import get_system_timezone

	value = (record.get("MetaData") or {}).get("LastUpdatedTime")
	if not value:
		return None
	moment = datetime.fromisoformat(value)
	if moment.tzinfo is None:
		return moment
	return moment.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)


RESULTS = {
	QUICKBOOKS: "The QuickBooks version stays, and the ERPNext change is replaced.",
	ERPNEXT: "The ERPNext version stays, and it goes to QuickBooks.",
}


def record(connection, row, doc, qbo_record: dict, rule: str, side: str) -> str:
	"""A Conflict review item for each conflict (D17). Only a held conflict stays open."""
	held = side == HELD
	if held:
		# An open item says what to do; the rule that held it adds nothing.
		summary = _("{0} {1} changed in QuickBooks and in ERPNext, so keep one of the two versions.").format(
			_(doc.doctype), doc.name
		)
	else:
		summary = _("{0} {1} changed in QuickBooks and in ERPNext. {2}: {3}").format(
			_(doc.doctype), doc.name, _(rule), _(RESULTS[side])
		)
	item = frappe.get_doc(
		{
			"doctype": "QuickBooks Review Item",
			"connection": connection.name,
			"direction": "Inbound" if side == QUICKBOOKS else "Outbound",
			"category": CONFLICT,
			"status": "Open" if held else "Resolved",
			"summary": summary[:250],
			"qbo_entity": row.qbo_entity,
			"qbo_id": row.qbo_id,
			"document_type": doc.doctype,
			"document_name": doc.name,
			"record_map": row.name,
			"reason": None if held else _(RESULTS[side]),
			"resolved_on": None if held else now_datetime(),
			"detail": json.dumps(
				{
					"rule": rule,
					"side": side,
					"qbo_sync_token": qbo_record.get("SyncToken"),
					"qbo_last_updated": (qbo_record.get("MetaData") or {}).get("LastUpdatedTime"),
					"erpnext_modified": str(doc.modified),
				}
			),
		}
	).insert(ignore_permissions=True)
	if held:
		row.db_set({"status": CONFLICT, "reason": summary[:500]})
	return item.name


def inbound_conflict(connection, entity: str, record: dict) -> str | None:
	"""A QBO change of a record whose ERPNext document also changed after the last sync. Return
	None when there is no conflict, else the side that stays. A held record stays held, with one
	open item, until the user decides."""
	row = record_map.find(connection.name, entity, record["Id"])
	if not row:
		return None
	if str(record.get("SyncToken")) == row.qbo_sync_token:
		# An ERPNext version waits to go to QBO with this token ("ERPNext wins", or a failed push):
		# mapping the same QBO version again would replace it.
		if row.status in ("Queued", "Failed") and changed_in_erpnext(row):
			return PENDING
		return None
	if row.status == CONFLICT:
		return HELD
	if not changed_in_erpnext(row):
		return None
	doc = frappe.get_doc(row.document_type, row.document_name)
	return decide(connection, row, doc, record)
