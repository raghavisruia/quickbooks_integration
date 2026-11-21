"""The checks before the inbound flow maps a QBO record (SPEC 7.4 inbound flow 3-4, P7-S17, P7-S19).

The echo filter drops a record whose sync token is at or below the version that the app wrote
itself. A master that also changed in ERPNext after the last sync is a conflict: the rule decides.
"""

import json

from frappe.utils import cint

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.engine.conflict import ERPNEXT, HELD, PENDING, inbound_conflict


def is_echo(connection: str, entity: str, record: dict) -> bool:
	"""P7-S17: the app's own write comes back in CDC with the token that the write returned."""
	row = record_map.find(connection, entity, record["Id"])
	if not row or not row.last_written_version:
		return False
	written = json.loads(row.last_written_version)
	return cint(record.get("SyncToken")) <= cint(written.get("token"))


def skip_inbound(connection, entity: str, record: dict, master: bool) -> bool:
	"""True when the inbound flow must not map the record: an echo, or a master conflict that the
	rule decides for ERPNext (its version goes to QBO again) or holds for review."""
	if is_echo(connection.name, entity, record):
		return True
	if not master:
		return False
	side = inbound_conflict(connection, entity, record)
	if side == ERPNEXT:
		queue_erpnext_version(connection, entity, record)
	return side in (ERPNEXT, HELD, PENDING)


def queue_erpnext_version(connection, entity: str, record: dict) -> None:
	import frappe

	from quickbooks_migrate_sync.engine.outbound import UPDATE, queue

	row = record_map.find(connection.name, entity, record["Id"])
	# The push needs the QBO token of now; the write uses it once (P7-S25 does not apply).
	row.db_set("qbo_sync_token", str(record.get("SyncToken")))
	doc = frappe.get_doc(row.document_type, row.document_name)
	queue(connection, doc, row, UPDATE)
