"""The result of the check that the books match, in plain words (Phase 11, wireframe W5)."""

import json

import frappe
from frappe import _


def check_labels() -> dict:
	"""The reconciliation checks in plain words (no check codes on the screen). The Books check page
	uses the same words."""
	return {
		"R1": _("Each list has the same number of records"),
		"R2": _("Each account has the same balance"),
		"R3": _("Each customer and supplier owes the same amount"),
		"R4": _("Each item has the same stock quantity and value"),
		"R5": _("The opening balance account is zero"),
		"R6": _("A second run makes no new documents"),
	}


def books_result(connection) -> dict | None:
	"""The result of the last check, in plain words: "Books match" or "Books do not match"."""
	run = (
		frappe.db.get_value(
			"QuickBooks Sync Run",
			{"connection": connection.name, "step": "reconcile", "status": "Completed"},
			["detail", "creation"],
			order_by="creation desc",
			as_dict=True,
		)
		if connection.migration_complete
		else None
	)
	if not run or not run.detail:
		return None
	outcome = json.loads(run.detail)
	checked_on = run.creation
	checks = []
	for check in outcome.get("checks") or []:
		code, _space, today = check["check"].partition(" ")
		label = check_labels().get(code, code)
		checks.append(
			{
				"label": _("{0} today").format(label) if today else label,
				# The plain label and the day of the check, for the detail grouped by date (design
				# of 20 Dec 2026): "opening" is the opening date, "today" the day of the check.
				"check": label,
				"when": "today" if today else "opening",
				"ok": check["result"] == "PASS",
				"differences": sum(1 for r in check.get("rows") or [] if not r.get("ok")),
			}
		)
	return {
		"match": outcome.get("result") == "PASS",
		"opening_date": str(connection.opening_date) if connection.opening_date else None,
		"today": any(c["check"].endswith(" today") for c in outcome.get("checks") or []),
		# The day the check ran, for "and on {date}" (round 3 of phase 11).
		"checked_on": str(checked_on.date()) if checked_on else None,
		"checks": checks,
	}
