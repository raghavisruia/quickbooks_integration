"""QuickBooks Reconciliation (SPEC 8): the result of the last reconciliation of a connection.

Filters: connection, as-of date (the last run on or before that date), and check. Each row is an
account, a party, or an item with the QuickBooks value, the ERPNext value, the amount in review,
and the difference that is not explained. The screen names each check and each result in plain
words; the stored run keeps its check codes (closing UX review of phase 13).
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, getdate

from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.setup.books_result import check_labels


def check_label(code: str) -> str:
	"""The plain name of a check, for example "Today: Each account has the same balance". The date
	comes first, so two cards of one check differ in their first word (UX round 7 of phase 13)."""
	base, today = (code[:-6], True) if code.endswith(" today") else (code, False)
	label = check_labels().get(base, base)
	return _("Today: {0}").format(label) if today else label


def execute(filters: dict | None = None):
	filters = frappe._dict(filters or {})
	if not filters.connection:
		return columns(), [], None, None, []
	frappe.get_doc("QuickBooks Connection", filters.connection).check_permission("read")
	outcome = last_outcome(filters)
	if not outcome:
		return columns(), [], _("No reconciliation exists for this connection yet."), None, []
	# A filter on a check also shows its "today" run.
	checks = [
		c
		for c in outcome["checks"]
		if not filters.check or c["check"] in (filters.check, f"{filters.check} today")
	]
	data = [
		{
			"check": check_label(c["check"]),
			"counts": 1 if c["check"] == "R1" else 0,
			"label": r.get("label") or type_label(r.get("entity")),
			"qbo": r.get("qbo"),
			"erpnext": r.get("erpnext"),
			"in_review": r.get("in_review", 0),
			"difference": r.get("difference", (r.get("qbo") or 0) - (r.get("erpnext") or 0)),
			"ok": 1 if r.get("ok") else 0,
			"result": _("Match") if r.get("ok") else _("Differs"),
		}
		for c in checks
		for r in c["rows"]
	]
	summary = [
		{
			"label": check_label(c["check"]),
			"value": _("Match") if c["result"] == "PASS" else _("Differs"),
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
		{"fieldname": "check", "label": _("Check"), "fieldtype": "Data", "width": 280},
		{"fieldname": "label", "label": _("Account, Party, or Item"), "fieldtype": "Data", "width": 320},
		{"fieldname": "qbo", "label": _("QuickBooks"), "fieldtype": "Float", "precision": 2, "width": 130},
		{"fieldname": "erpnext", "label": _("ERPNext"), "fieldtype": "Float", "precision": 2, "width": 130},
		{
			"fieldname": "in_review",
			"label": _("In Review"),
			"fieldtype": "Float",
			"precision": 2,
			"width": 110,
		},
		{
			"fieldname": "difference",
			"label": _("Difference"),
			"fieldtype": "Float",
			"precision": 2,
			"width": 120,
		},
		{"fieldname": "result", "label": _("Result"), "fieldtype": "Data", "width": 100},
	]
