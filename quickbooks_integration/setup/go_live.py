"""The "Go live" step and the summary of a finished setup (Phase 11, wireframes W6 and W7).

The step sets the mode through the rules of the connection controller: Migrate when sync is off,
One-way Sync for "QuickBooks to ERPNext", and Two-way Sync for "Both ways" (D2, D23). It saves the
sync rules, enables the selected Auto Repeat records (D29), and marks the setup complete.
"""

import frappe
from frappe import _
from frappe.utils import cint

from quickbooks_integration.integrations import taxjar
from quickbooks_integration.setup.final_move import enable, final_state

DIRECTIONS = {"inbound": "One-way Sync", "both": "Two-way Sync"}
RULE_FIELDS = (
	"conflict_rule",
	"edit_rule",
	"poll_interval_minutes",
	"attachments_enabled",
	"attachment_size_limit_mb",
)
TAXJAR_FIELDS = ("taxjar_keep_qbo_tax", "taxjar_file_inbound")


def mode_labels() -> dict:
	return {
		"Not Started": _("Not started"),
		"Migrate": _("Sync is off"),
		"One-way Sync": _("QuickBooks → ERPNext"),
		"Two-way Sync": _("Both ways"),
	}


def go_live_state(connection) -> dict:
	"""The rules, the direction, and the recurring documents that wait (W6)."""
	repeats = [row for row in final_state(connection)["auto_repeats"] if row.disabled]
	fields = RULE_FIELDS + (TAXJAR_FIELDS if taxjar.installed() else ())
	return {
		# A first visit proposes sync once the books match. A finished setup shows its own choice.
		"sync_on": connection.mode in DIRECTIONS.values()
		or (not cint(connection.setup_complete) and bool(cint(connection.reconciled))),
		"direction": "both" if connection.mode == "Two-way Sync" else "inbound",
		"rules": {field: connection.get(field) for field in fields},
		"rule_options": {
			field: (frappe.get_meta(connection.doctype).get_field(field).options or "").split("\n")
			for field in ("conflict_rule", "edit_rule")
		},
		"taxjar_installed": taxjar.installed(),
		"reconciled": bool(cint(connection.reconciled)),
		"auto_repeats": repeats,
	}


def save_go_live(
	connection, sync_on, direction: str | None, rules: dict | None, auto_repeats: list | None
) -> dict:
	"""Set the mode, save the rules, enable the selected Auto Repeat records, and finish (P11-S13,
	P11-S14). The controller refuses a sync mode before the books match (D2)."""
	if not cint(connection.migration_complete):
		frappe.throw(
			_("The migration is not complete, so finish the Move data step first."),
			title=_("Migration Not Complete"),
		)
	if cint(sync_on):
		if direction not in DIRECTIONS:
			frappe.throw(_("Select a direction for the sync."), title=_("Direction Missing"))
		connection.mode = DIRECTIONS[direction]
	else:
		connection.mode = "Migrate"
	allowed = RULE_FIELDS + (TAXJAR_FIELDS if taxjar.installed() else ())
	for field, value in (rules or {}).items():
		if field in allowed and value is not None:
			connection.set(field, value)
	# A plain save keeps the stored sync state (the cursor of a poll that runs now). The flag of a
	# finished setup is sync state too, so it is written after the save (round 1 of phase 11).
	connection.save()
	connection.db_set("setup_complete", 1)
	enabled = enable(connection, list(auto_repeats or []))["enabled"] if auto_repeats else 0
	return {"mode": connection.mode, "enabled": enabled, "setup_complete": 1}


def summary(connection) -> dict:
	"""The row of a company on the summary: its name, its sync, its state, and its review count."""
	from quickbooks_integration.setup.books_result import books_result
	from quickbooks_integration.setup.migration import review_count

	result = books_result(connection)
	return {
		"environment": connection.environment,
		"qbo_company": connection.qbo_company_name,
		"currency": connection.home_currency,
		"sync": mode_labels().get(connection.mode, connection.mode),
		"paused": bool(cint(connection.paused)),
		"last_poll": connection.last_successful_poll,
		"company": connection.company,
		"start_date": connection.cutover_date,
		"books_match": result["match"] if result else None,
		"review_count": review_count(connection.name),
	}


def company_cards(connections: list[dict]) -> list[dict]:
	"""The summary card of each connection the user can read, finished or not (W7)."""
	from quickbooks_integration.setup.step_list import step_list
	from quickbooks_integration.setup.wizard import first_incomplete_step, step_status

	labels = {step["key"]: step["label"] for step in step_list()}
	cards = []
	for row in connections:
		connection = frappe.get_doc("QuickBooks Connection", row["name"])
		card = {
			"name": connection.name,
			"setup_complete": bool(cint(connection.setup_complete)),
			**summary(connection),
		}
		if not card["setup_complete"]:
			card["next_step"] = labels[first_incomplete_step(step_status(connection))]
		cards.append(card)
	return cards
