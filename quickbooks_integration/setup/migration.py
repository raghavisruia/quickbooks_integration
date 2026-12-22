"""The "Move data" step of the setup (Phase 11, wireframe W5).

The step opens with a readiness check that runs by itself. "Start migration" starts one chain of
jobs: the customers, suppliers, and items, then the opening balances (and the older transactions),
then the check that the books match. A stopped chain starts again from the step that stopped.
"""

import json
import pickle

import frappe
from frappe import _

from quickbooks_integration.migrate import jobs
from quickbooks_integration.migrate.steps import PATH_EXISTING
from quickbooks_integration.setup.books_result import books_result
from quickbooks_integration.setup.check_groups import check_groups, note_items
from quickbooks_integration.setup.failures import plain_error
from quickbooks_integration.setup.readiness import CHECK_FAILED, CHECKED_KEY

READINESS_FLAG = "qbo_readiness_queued:{0}"
# A little over the timeout of a job on the long queue (25 minutes): a killed job frees the flag.
READINESS_TTL = 26 * 60
SETUP_EVENT = "qbo_setup_progress"
CHAIN_START = "chain-start"


WAITING, RUNNING, DONE, FAILED, SKIPPED = "waiting", "running", "done", "failed", "skipped"


def publish_progress(connection_name: str, step: str, user: str | None = None) -> None:
	"""Tell the setup page that a job of a step ended or moved on, so it reads the state again."""
	frappe.publish_realtime(SETUP_EVENT, {"connection": connection_name, "step": step}, user=user)


# ------------------------------------------------------------ readiness


def readiness_queued(connection_name: str) -> bool:
	return bool(frappe.cache.get_value(READINESS_FLAG.format(connection_name)))


def open_migrate(connection) -> dict:
	"""The step opened: queue the readiness check once, when no report exists and none runs."""
	queued = False
	if not connection.readiness_report and take_readiness_flag(connection.name):
		free_flag_on_rollback(connection.name)
		queue_readiness(connection, flag_taken=True)
		queued = True
	return {"queued": queued, **migrate_view(connection)}


def take_readiness_flag(connection_name: str) -> bool:
	"""Set the flag in one SET NX EX, so two tabs that open the step at once queue one check."""
	return bool(
		frappe.cache.execute_command(
			"SET",
			frappe.cache.make_key(READINESS_FLAG.format(connection_name)),
			pickle.dumps(1),
			"NX",
			"EX",
			READINESS_TTL,
		)
	)


def queue_readiness(connection, flag_taken: bool = False) -> dict:
	"""The check reads every list in QuickBooks, so it runs as a job, not in the request. A check
	that runs already is not queued again."""
	if not flag_taken:
		if not take_readiness_flag(connection.name):
			return {"queued": False}
		free_flag_on_rollback(connection.name)
	connection.db_set({"readiness_report": None, "readiness_accepted": 0})
	frappe.enqueue(
		"quickbooks_integration.setup.readiness.readiness_job",
		queue="long",
		# A new id for each check: a job that is still ending must not swallow the new one.
		job_id=f"qbo-readiness::{connection.name}::{frappe.generate_hash(length=8)}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
		user=frappe.session.user,
	)
	return {"queued": True}


def free_flag_on_rollback(connection_name: str) -> None:
	"""The job is queued only after the commit: a request that fails frees the flag (round 3)."""
	frappe.db.after_rollback.add(lambda: frappe.cache.delete_value(READINESS_FLAG.format(connection_name)))


def readiness_view(report: list[dict]) -> dict:
	"""Only the items that need the user's action show as rows. The others are notes, which the
	page counts and shows in a hover card."""
	return {
		"actions": [item for item in report if item.get("severity") == "action"],
		"notes": [item for item in report if item.get("severity") != "action"],
		"failed": any(item.get("key") == CHECK_FAILED for item in report),
	}


# ------------------------------------------------------------ the chain


def start_migration(connection) -> dict:
	"""Start the chain, or start it again from the step that stopped (P11-S09, P11-S10)."""
	from quickbooks_integration.migrate.opening_jobs import queue_opening, queue_reconciliation
	from quickbooks_integration.migrate.steps import refuse_during_sync

	refuse_during_sync(connection)
	if connection.company_path == PATH_EXISTING and not jobs.latest_result(connection.name, "match-accepted"):
		frappe.throw(
			_(
				"Some QuickBooks records match records in ERPNext, so review the pairs before you start the migration."
			),
			title=_("Review the Matching Records"),
		)
	accept_readiness(connection)
	# ERPNext posts only inside a fiscal year: add the missing years before the first post.
	from quickbooks_integration.setup.fiscal_years import ensure_fiscal_years

	ensure_fiscal_years(connection)
	# The start of this chain: a failure from before it does not show again (round 3 of phase 11).
	jobs.store_result(connection.name, CHAIN_START, {})
	if connection.migration_complete:
		return {"from": "reconcile", **queue_reconciliation(connection)}
	r1 = jobs.latest_result(connection.name, "R1")
	if r1 and r1.get("result") == "PASS" and masters_done(connection.name):
		return {"from": "opening", **queue_opening(connection)}
	from quickbooks_integration.migrate.steps import queue_masters

	return {"from": "masters", **queue_masters(connection, then_opening=True)}


def accept_readiness(connection) -> None:
	"""The start of the migration accepts the readiness report. A failed check must run again."""
	report = json.loads(connection.readiness_report or "[]")
	if not report or readiness_view(report)["failed"]:
		frappe.throw(
			_("The check of your data did not end, so run the check again before you start."),
			title=_("Check Your Data First"),
		)
	from quickbooks_integration.setup.readiness import STOCK_SHORTAGE

	short = [item for item in report if item.get("key") == STOCK_SHORTAGE]
	if short:
		# ERPNext never allows negative stock (D5): the move waits for these rows (Part 3, section 9).
		frappe.throw(
			_(
				"{0} items go below zero in the copied history. Fix them on this screen, or move balances only."
			).format(len(short)),
			title=_("Stock Goes Below Zero"),
		)
	from quickbooks_integration.setup.rate_precision import is_open, report_item

	rates = report_item(report)
	if is_open(rates):
		# ERPNext rounds the rate on save, so the decimals must be right before the move (OI-9).
		frappe.throw(
			_(
				"QuickBooks unit prices need {0} decimals. Accept the fix of the prices on this screen first."
			).format(rates["decimals"]),
			title=_("Unit Prices With More Decimals"),
		)
	connection.db_set("readiness_accepted", 1)
	connection.readiness_accepted = 1


def masters_done(connection_name: str) -> bool:
	"""True when no masters run is open: a stopped run is resumed by the masters step."""
	from quickbooks_integration.migrate.masters import OPEN_STATUSES, STEP_PREFIX

	return not frappe.db.exists(
		"QuickBooks Sync Run",
		{"connection": connection_name, "step": ("like", f"{STEP_PREFIX}%"), "status": ("in", OPEN_STATUSES)},
	)


# ------------------------------------------------------------ the view


def migrate_view(connection) -> dict:
	"""Everything the step shows: the data check, the matches, the four checklist rows, and the result."""
	from quickbooks_integration.migrate.steps import migrate_state

	state = migrate_state(connection)
	report = json.loads(connection.readiness_report or "[]")
	# One read of the lock, so the view agrees with itself (round 5 of phase 11).
	holder = lock_holder(connection.name)
	running = holder not in (None, "tax")
	is_started = started(connection.name)
	reason = stop_reason(connection, state, running, is_started)
	return {
		"readiness": readiness_view(report) if report else None,
		# Check Your Data: the rows under their headings, and the notes (design of 20 Dec 2026).
		"check_groups": check_groups(report, connection) if report else [],
		"check_notes": note_items(report) if report else [],
		"readiness_running": not report and readiness_queued(connection.name),
		"checked_on": frappe.db.get_default(CHECKED_KEY.format(connection.name)) if report else None,
		"needs_match": state["needs_match"],
		"pairs": state["pairs"],
		"match_accepted": bool(jobs.latest_result(connection.name, "match-accepted")),
		"job_running": running,
		# The tax load holds the same lock: Resume waits for it (round 4 of phase 11).
		"tax_loading": holder == "tax",
		"started": is_started,
		"checklist": checklist(connection, state, running, reason),
		"failure": reason,
		"result": books_result(connection),
		"review_count": review_count(connection.name),
		# The last Fix of stock that goes below zero, for View and Undo (Part 3, section 9).
		"stock_fix": stock_fix_view(connection.name),
		# The supplier tax IDs that QuickBooks masks: a row on the last screen (18 December 2026).
		"tax_ids": tax_id_step(connection),
	}


def tax_id_step(connection) -> dict | None:
	from quickbooks_integration.setup.tax_ids import step_view

	return step_view(connection)


def stock_fix_view(connection_name: str) -> dict | None:
	from quickbooks_integration.setup.stock_fix import fix_view

	return fix_view(connection_name)


def stop_reason(connection, state: dict, running: bool, is_started: bool) -> str | None:
	"""Why the chain stopped, so the step offers Resume. None while a job runs: an old failure does
	not show during a resumed run (round 2 of phase 11). A started chain with no job and no end
	always has a reason, so the step never waits for a job that does not run."""
	if running:
		return None
	# A failure from before the start of the chain, or from before the last finished check of the
	# books, is history (final UX pass of phase 13).
	marks = [
		frappe.db.get_value(
			"QuickBooks Sync Run",
			{"connection": connection.name, "step": step, "status": "Completed"},
			"creation",
			order_by="creation desc",
		)
		for step in (CHAIN_START, "reconcile")
	]
	since = max((mark for mark in marks if mark), default=None)
	reason = failed_since(connection.name, since) or counts_failure(r1_since(connection.name, since))
	if reason:
		return reason
	finished = connection.migration_complete and latest_reconciliation(connection.name)
	if is_started and not finished:
		return _("The migration stopped before it ended.")
	return None


def failed_since(connection_name: str, since) -> str | None:
	"""The error of the newest failed job run of the chain that came after its start. A job that
	fails before its first run stores the step "masters" with no entity; a run that a resumed chain
	reuses keeps its creation, so the time of the failure is `modified` (round 4 of phase 11)."""
	filters = {"connection": connection_name, "status": "Failed"}
	if since:
		filters["modified"] = (">", since)
	runs = []
	for step_filter in (("like", "masters%"), ("like", "opening%"), ("in", ("match", "reconcile"))):
		runs += frappe.get_all(
			"QuickBooks Sync Run",
			filters={**filters, "step": step_filter},
			fields=["modified", "error"],
			order_by="modified desc",
			limit=1,
		)
	if not runs:
		return None
	newest = max(runs, key=lambda r: r.modified)
	return plain_error(newest.error)


def r1_since(connection_name: str, since) -> dict | None:
	"""The newest counts check, if it came after the start of the chain."""
	filters = {"connection": connection_name, "step": "R1", "status": "Completed"}
	if since:
		filters["creation"] = (">", since)
	detail = frappe.db.get_value("QuickBooks Sync Run", filters, "detail", order_by="creation desc")
	return json.loads(detail) if detail else None


def chain_running(connection_name: str) -> bool:
	"""True while a job of the migration chain holds the lock. The tax load takes the same lock
	with the holder "tax"; it is not the migration (round 3 of phase 11)."""
	return lock_holder(connection_name) not in (None, "tax")


def lock_holder(connection_name: str) -> str | None:
	"""The holder of the connection lock, read from Redis, not from the request cache."""
	return frappe.cache.get_value(jobs.lock_key(connection_name), use_local_cache=False)


def counts_failure(r1: dict | None) -> str | None:
	"""A failed counts check stops the chain with no failed job: its reason (round 1)."""
	if not r1 or r1.get("result") != "FAIL":
		return None
	rows = [row for row in r1.get("rows") or [] if not row.get("ok")]
	if not rows:
		return _(
			"Some QuickBooks records are not in ERPNext yet. Fix the failed records on the QuickBooks Sync page, then click Resume."
		)
	from quickbooks_integration.engine.monitor_types import type_label

	# Plain words, and what to do (final UX pass of phase 13).
	parts = [
		# "29 of 30 customer records are in ERPNext" (closing UX review of phase 13).
		_("{0} of {1} {2} records are in ERPNext").format(
			row["erpnext"], row["qbo"], type_label(row["entity"]).lower()
		)
		for row in rows[:5]
	]
	# The full check of the books is not on the screen yet at this point (round 4 of phase 13).
	return _("{0}. Fix the failed records on the QuickBooks Sync page, then click Resume.").format(
		"; ".join(parts)
	)


# The masters runs that the Map taxes step makes before any migration (accounts and tax codes).
TAX_LOAD_STEPS = ("masters:Account", "masters:TaxAgency", "masters:TaxRate", "masters:TaxCode")


def started(connection_name: str) -> bool:
	"""True once the chain started: its start run, or a masters run that the Map taxes step does not
	make. A job that fails before its first entity stores the step "masters" (round 4 of phase 11).
	The tax load alone does not count, so a new setup shows Start migration, not "stopped" (video
	run of 22 Nov 2026)."""
	if frappe.db.exists("QuickBooks Sync Run", {"connection": connection_name, "step": CHAIN_START}):
		return True
	return bool(
		frappe.db.exists(
			"QuickBooks Sync Run",
			[
				["connection", "=", connection_name],
				["step", "like", "masters%"],
				["step", "not in", TAX_LOAD_STEPS],
			],
		)
	)


def opening_runs(connection_name: str) -> dict:
	"""{step: status of its newest run} for the opening steps. A Completed run of an older chain
	does not count when a newer run of the step failed or runs (round 4 of phase 11)."""
	runs = {}
	for run in frappe.get_all(
		"QuickBooks Sync Run",
		filters={"connection": connection_name, "step": ("like", "opening:%")},
		fields=["step", "status"],
		order_by="modified desc",
	):
		runs.setdefault(run.step.partition(":")[2], run.status)
	return runs


def checklist(connection, state: dict, running: bool, reason: str | None) -> list[dict]:
	"""The four rows of the chain. A row is done when its own runs ended; while a job runs, the
	first row that is not done is running; with a stop reason, it is failed (round 2)."""
	from quickbooks_integration.migrate.masters import OPEN_STATUSES
	from quickbooks_integration.migrate.opening import STEP_NAMES
	from quickbooks_integration.migrate.opening_jobs import opening_totals

	r1 = state["r1"]
	masters = state["masters"] or []
	totals = {row["step"]: row for row in opening_totals(connection)}
	runs = opening_runs(connection.name)

	def step_done(step: str) -> bool:
		return runs.get(step) == "Completed"

	balance_steps = STEP_NAMES[: STEP_NAMES.index("history")]
	complete = bool(connection.migration_complete)
	# The last step "extras" (budgets, recurring templates, attachments) belongs to the last part
	# that moves data: older transactions, or the opening balances without them (round 3).
	has_history = bool(connection.history_start_date)
	done = {
		"masters": bool(r1 and r1.get("result") == "PASS")
		and not any(r.get("status") in OPEN_STATUSES for r in masters),
		"opening": complete
		or (all(step_done(step) for step in balance_steps) and (has_history or step_done("extras"))),
		"history": complete or (step_done("history") and step_done("extras")),
		"reconcile": complete and bool(latest_reconciliation(connection.name)) and not running,
	}
	keys = ["masters", "opening", "history", "reconcile"]
	if not connection.history_start_date:
		keys.remove("history")
	current = next((key for key in keys if not done[key]), None)

	def status(key: str) -> str:
		if key not in keys:
			return SKIPPED
		if done[key]:
			return DONE
		if key != current:
			return WAITING
		if running:
			return RUNNING
		return FAILED if reason else WAITING

	# The counts check gives the records of each list in ERPNext; before it, the runs so far.
	masters_records = (
		sum(row.get("erpnext") or 0 for row in r1.get("rows") or [])
		if r1
		else sum((r.get("records_created") or 0) + (r.get("records_updated") or 0) for r in masters)
	)
	opening_records = sum(
		totals[f"opening:{step}"]["records_created"] for step in balance_steps if f"opening:{step}" in totals
	)
	history_records = (totals.get("opening:history") or {}).get("records_created") or 0
	return [
		row("masters", _("Customers, suppliers, and items"), status("masters"), masters_records),
		row("opening", _("Opening balances"), status("opening"), opening_records),
		row("history", _("Older transactions"), status("history"), history_records),
		row("reconcile", _("Check that the books match"), status("reconcile"), 0),
	]


def row(key: str, label: str, status: str, records: int) -> dict:
	return {"key": key, "label": label, "status": status, "records": records}


def latest_reconciliation(connection_name: str) -> dict | None:
	return jobs.latest_result(connection_name, "reconcile")


def review_count(connection_name: str) -> int:
	return frappe.db.count("QuickBooks Review Item", {"connection": connection_name, "status": "Open"})
