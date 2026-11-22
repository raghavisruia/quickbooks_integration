"""The Migrate step of the wizard: its state and actions (SPEC 8, P3-S08)."""

import frappe
from frappe import _

from quickbooks_integration.migrate import jobs
from quickbooks_integration.migrate.masters import progress
from quickbooks_integration.migrate.match import accept_pairs

PATH_EXISTING = "Existing Company"


def migrate_state(connection) -> dict:
	from quickbooks_integration.setup.failures import plain_failure

	match = jobs.latest_result(connection.name, "match") if connection.company_path == PATH_EXISTING else None
	return {
		"needs_match": connection.company_path == PATH_EXISTING,
		"pairs": (match or {}).get("pairs"),
		"masters": progress(connection.name),
		"r1": jobs.latest_result(connection.name, "R1"),
		"job_running": jobs.masters_job_running(connection.name),
		"failure": plain_failure(jobs.last_failure(connection.name)),
	}


def accept_matches(connection, keys: list[dict]) -> dict:
	stored = (jobs.latest_result(connection.name, "match") or {}).get("pairs")
	# An empty result is a result: with no pairs, every QBO record becomes a new record (B3).
	if stored is None:
		frappe.throw(_("No match result exists yet, so find the matches first."), title=_("No Matches"))
	if not isinstance(keys, list) or not all(isinstance(k, dict) for k in keys):
		frappe.throw(
			_("The pairs must be a list of entity and QuickBooks ID, so select them again."),
			title=_("Invalid Pairs"),
		)
	accepted = accept_pairs(connection, stored, keys)
	# The decision: the chosen pairs link existing records. Every other QBO record becomes new.
	jobs.store_result(connection.name, "match-accepted", {"accepted": accepted})
	return {"accepted": accepted}


def refuse_during_sync(connection) -> None:
	"""A migration run during a sync would race the poll and move its cursor (phase 10 review)."""
	if connection.mode in ("One-way Sync", "Two-way Sync"):
		frappe.throw(
			_("The connection syncs now, so set the mode to Migrate before you run the migration again."),
			title=_("Sync Running"),
		)


def queue_masters(connection, then_opening: bool = False) -> dict:
	from quickbooks_integration.setup.wizard import step_status

	refuse_during_sync(connection)
	status = step_status(connection)
	if (
		not all(status.get(step) for step in ("connect", "company", "taxes"))
		or not connection.readiness_accepted
	):
		frappe.throw(
			_("The earlier steps are not complete, so finish the steps up to Map taxes first."),
			title=_("Setup Not Complete"),
		)
	if connection.company_path == PATH_EXISTING and not jobs.latest_result(connection.name, "match-accepted"):
		# An existing company links its records only through accepted pairs (P3-S08).
		frappe.throw(
			_(
				"Some QuickBooks records match records in ERPNext, so review the pairs before you start the migration."
			),
			title=_("Review the Matching Records"),
		)
	return jobs.queue_masters(connection, then_opening=then_opening)
