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
	"""Open one review item for a QBO record. A second call for the same record updates it."""
	name = frappe.db.get_value(
		"QuickBooks Review Item",
		{"connection": connection, "qbo_entity": entity, "qbo_id": str(qbo_id), "status": "Open"},
	)
	values = {
		"connection": connection,
		"direction": "Inbound",
		"category": category,
		"status": "Open",
		"summary": summary[:140],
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
	doc.update(values)
	doc.save(ignore_permissions=True)
	return doc.name


def open_amounts(connection: str) -> list[dict]:
	"""The detail of each open opening review item: party type, party, account, amount."""
	rows = []
	for detail in frappe.get_all(
		"QuickBooks Review Item", filters={"connection": connection, "status": "Open"}, pluck="detail"
	):
		data = json.loads(detail or "{}")
		if data.get("amount"):
			rows.append(data)
	return rows
