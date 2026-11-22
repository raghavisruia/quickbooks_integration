"""QuickBooks Reconciliation (SPEC 8): the result of the last reconciliation of a connection.

Filters: connection, as-of date (the last run on or before that date), and check type. Each row
is an account, a party, or an item with the QBO value, the ERPNext value, the amount in review,
and the difference that is not explained. The summary shows PASS or FAIL for each check.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, getdate


def execute(filters: dict | None = None):
	filters = frappe._dict(filters or {})
	if not filters.connection:
		return columns(), [], None, None, []
	frappe.get_doc("QuickBooks Connection", filters.connection).check_permission("read")
	outcome = last_outcome(filters)
	if not outcome:
		return columns(), [], _("No reconciliation exists for this connection yet."), None, []
	checks = [c for c in outcome["checks"] if not filters.check or c["check"] == filters.check]
	data = [
		{
			"check": c["check"],
			"label": r.get("label") or r.get("entity"),
			"qbo": r.get("qbo"),
			"erpnext": r.get("erpnext"),
			"in_review": r.get("in_review", 0),
			"difference": r.get("difference", (r.get("qbo") or 0) - (r.get("erpnext") or 0)),
			"result": _("PASS") if r.get("ok") else _("FAIL"),
		}
		for c in checks
		for r in c["rows"]
	]
	summary = [
		{
			"label": c["check"],
			"value": _(c["result"]),
			"indicator": "Green" if c["result"] == "PASS" else "Red",
			"datatype": "Data",
		}
		for c in checks
	]
	return columns(), data, None, None, summary


def last_outcome(filters) -> dict | None:
	conditions = {"connection": filters.connection, "step": "reconcile", "status": "Completed"}
	if filters.as_of_date:
		conditions["creation"] = ("<", add_days(getdate(filters.as_of_date), 1))
	detail = frappe.db.get_value("QuickBooks Sync Run", conditions, "detail", order_by="creation desc")
	return json.loads(detail) if detail else None


def columns() -> list[dict]:
	return [
		{"fieldname": "check", "label": _("Check"), "fieldtype": "Data", "width": 80},
		{"fieldname": "label", "label": _("Account, Party, or Item"), "fieldtype": "Data", "width": 320},
		{"fieldname": "qbo", "label": _("QuickBooks"), "fieldtype": "Float", "width": 130},
		{"fieldname": "erpnext", "label": _("ERPNext"), "fieldtype": "Float", "width": 130},
		{"fieldname": "in_review", "label": _("In Review"), "fieldtype": "Float", "width": 110},
		{"fieldname": "difference", "label": _("Difference"), "fieldtype": "Float", "width": 120},
		{"fieldname": "result", "label": _("Result"), "fieldtype": "Data", "width": 80},
	]
