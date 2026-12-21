"""Review items (SPEC 6.3, D19): a structure that the app cannot post goes to review, never to an error.

The `detail` of an opening review item keeps the party, the account, and the amount, so the
reconciliation can show the amount in review beside the QBO and ERPNext values (SPEC 10).
"""

import json

import frappe
from frappe.utils import flt


def send_to_review(
	connection: str,
	entity: str,
	qbo_id: str,
	summary: str,
	qbo_total=0,
	detail: dict | None = None,
	category: str = "Unsupported Structure",
) -> str:
	"""Open one review item for a QBO record. A second call for the same record updates it, and keeps
	the QBO version of the old detail when the new one does not set it."""
	name = frappe.db.get_value(
		"QuickBooks Review Item",
		{"connection": connection, "qbo_entity": entity, "qbo_id": str(qbo_id), "status": "Open"},
	)
	values = {
		"connection": connection,
		"direction": "Inbound",
		"category": category,
		"status": "Open",
		"summary": summary[:250],
		"qbo_entity": entity,
		"qbo_id": str(qbo_id),
		"qbo_total": flt(qbo_total),
		"detail": json.dumps(detail or {}, default=str),
	}
	doc = (
		frappe.get_doc("QuickBooks Review Item", name)
		if name
		else frappe.get_doc({"doctype": "QuickBooks Review Item"})
	)
	if name:
		# Only the QBO version carries over; other old keys (amounts, marks) would be stale.
		old = json.loads(doc.detail or "{}")
		kept = {k: old[k] for k in ("sync_token", "material_hash") if k in old}
		values["detail"] = json.dumps({**kept, **(detail or {})}, default=str)
	doc.update(values)
	doc.save(ignore_permissions=True)
	if not name:
		# A later record of a pattern with an approved fix: the fix runs at once (approve once,
		# then automatic; owner decision of 20 Dec 2026).
		from quickbooks_integration.engine.pattern_rules import on_new_item

		on_new_item(doc)
	return doc.name


def open_amounts(connection: str, include_history: bool = False) -> list[dict]:
	"""The detail of each open review item that has an amount. An item of the history import
	(scope "history") is dated after the opening date, so only the checks as of today use it."""
	rows = []
	for detail in frappe.get_all(
		"QuickBooks Review Item", filters={"connection": connection, "status": "Open"}, pluck="detail"
	):
		data = json.loads(detail or "{}")
		if data.get("scope") == "history" and not include_history:
			continue
		if data.get("amount") or data.get("accounts"):
			rows.append(data)
	return rows
