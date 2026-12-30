"""Jobs of the opening steps and the reconciliation (SPEC 7.5 steps 5 to 8 and 11, SPEC 9).

Each job takes the lock of the connection, like the masters chain, so two jobs never write the
same runs and documents together.
"""

import frappe
from frappe import _

from quickbooks_integration.migrate.jobs import (
	JOB_TIMEOUT,
	LOCK_TTL,
	SLICE,
	fail_runs,
	lock_key,
	release_after_commit,
	take_lock,
)
from quickbooks_integration.migrate.masters import OPEN_STATUSES


def queue(
	connection,
	method: str,
	holder: str,
	step: int = 0,
	part: int = 0,
	chain: str | None = None,
	user: str | None = None,
) -> dict:
	"""Queue one job of the chain. The first job takes the lock of the connection with a new chain
	id. Each later job refreshes the lock only while it still holds the chain id (SPEC 9)."""
	if chain is None:
		chain = f"{holder}-{frappe.generate_hash(length=10)}"
		take_lock(connection.name, chain, _("A migration job is running, so wait for it to end."))
	elif not refresh_lock(connection.name, chain):
		lost_lock(connection.name, holder)
		return {"queued": False}
	frappe.enqueue(
		f"quickbooks_integration.migrate.opening_jobs.{method}",
		queue="long",
		timeout=JOB_TIMEOUT,
		job_id=f"qbo-{holder}::{connection.name}::{chain}::{step}::{part}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
		step=step,
		part=part,
		chain=chain,
		user=user or frappe.session.user,
	)
	return {"queued": True}


def lost_lock(connection_name: str, step: str) -> None:
	"""A chain that lost its lock stops. When no other chain holds the lock, its open runs fail with
	the reason, so the page shows it. When a newer chain holds the lock, the open runs are that
	chain's, so they stay as they are."""
	if frappe.cache.get_value(lock_key(connection_name)) is not None:
		return
	# With no open run, a newer chain has ended already: a new Failed run would be a false alert.
	open_runs = frappe.db.exists(
		"QuickBooks Sync Run",
		{"connection": connection_name, "step": ("like", f"{step}%"), "status": ("in", OPEN_STATUSES)},
	)
	if not open_runs:
		return
	fail_runs(
		connection_name,
		step,
		frappe.ValidationError(
			_("The job lock ended or another job took it, so this run stopped. Start it again.")
		),
	)


def refresh_lock(connection_name: str, chain: str) -> bool:
	"""Keep the lock alive for this chain. A chain that lost its lock stops."""
	if frappe.cache.get_value(lock_key(connection_name)) != chain:
		return False
	frappe.cache.set_value(lock_key(connection_name), chain, expires_in_sec=LOCK_TTL)
	return True


def queue_opening(connection) -> dict:
	from quickbooks_integration.migrate.jobs import latest_result
	from quickbooks_integration.migrate.steps import refuse_during_sync

	refuse_during_sync(connection)
	r1 = latest_result(connection.name, "R1")
	if not r1 or r1.get("result") != "PASS":
		frappe.throw(
			_("The customers, suppliers, and items are not all in ERPNext yet, so move them first."),
			title=_("Records Not Moved"),
		)
	return queue(connection, "opening_job", "opening")


def queue_reconciliation(connection) -> dict:
	if not connection.migration_complete:
		frappe.throw(
			_("The opening balances are not in ERPNext yet, so move them first."),
			title=_("Migration Not Complete"),
		)
	return queue(connection, "reconcile_job", "reconcile")


def opening_job(
	connection_name: str, step: int = 0, part: int = 0, chain: str | None = None, user: str | None = None
) -> None:
	"""Worker: one step (or one slice of a step) of the opening. The framework commits each job,
	so a long opening never runs in one transaction, and a stopped chain continues where it was.
	The last job marks the migration complete after its commit, then reconciles."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.migrate.opening import STEP_NAMES, run_step
	from quickbooks_integration.migrate.opening_data import read_migration

	key = opening_data_key(connection_name)
	if chain and not refresh_lock(connection_name, chain):
		lost_lock(connection_name, "opening")
		return
	try:
		connection = frappe.get_doc("QuickBooks Connection", connection_name)
		data = frappe.cache.get_value(key) if step or part else None
		if data is None:
			data = read_migration(QuickBooksClient(connection), connection)
			frappe.cache.set_value(key, data, expires_in_sec=6 * 3600)
		_run, more = run_step(connection, data, STEP_NAMES[step], SLICE)
		if more:
			queue(connection, "opening_job", "opening", step, part + 1, chain, user)
			return
		if step + 1 < len(STEP_NAMES):
			queue(connection, "opening_job", "opening", step + 1, 0, chain, user)
			return
		cursor = data.get("read_at")
		future_after = future_mark(data)
		if future_after:
			from quickbooks_integration.engine.poll import future_key

			# Written in this job's transaction: an after-commit write would never commit.
			frappe.db.set_default(future_key(connection_name), future_after)
		if cursor:
			from quickbooks_integration.engine.attachments import PULL_KEY

			# The daily pull of attachments starts where the migration read; in this job's
			# transaction too (round 2 of phase 9).
			frappe.db.set_default(PULL_KEY.format(connection_name), cursor)
		# The flag and the reconciliation come after this job's documents are committed.
		# The reconciliation checks the data that the migration read, so the cache keeps it until then.
		frappe.db.after_commit.add(lambda: finish_opening(connection_name, chain, user, cursor))
	except Exception as e:
		frappe.db.rollback()
		fail_runs(connection_name, "opening", e)
		release_after_commit(connection_name, user)


def opening_data_key(connection_name: str) -> str:
	return f"qbo_opening_data:{connection_name}"


def finish_opening(
	connection_name: str,
	chain: str | None,
	user: str | None,
	cursor: str | None = None,
) -> None:
	mark_complete(connection_name, cursor)
	frappe.enqueue(
		"quickbooks_integration.migrate.opening_jobs.reconcile_job",
		queue="long",
		timeout=JOB_TIMEOUT,
		job_id=f"qbo-reconcile::{connection_name}::{chain}",
		deduplicate=True,
		# This function runs after the commit already, so the job can go to the queue now.
		enqueue_after_commit=False,
		connection_name=connection_name,
		chain=chain,
		user=user,
	)


def future_mark(data: dict) -> str | None:
	"""The date after which the first poll reads each transaction. A history import read up to its
	day. Without one, nothing after the opening date was read, so the poll reads from there (D5, D6)."""
	return (data.get("history") or {}).get("today") or data.get("opening_date")


def mark_complete(connection_name: str, cursor: str | None = None) -> None:
	"""Mark the migration complete. The first CDC cursor is the time the migration read its data,
	so the first poll reads only what changed since (D6), not everything since the cutover. Both
	go through the side connection, which commits at once (this runs after the job's commit)."""
	from quickbooks_integration.reconcile.run import set_connection_values

	values = {"migration_complete": 1}
	if cursor:
		values["cdc_cursor"] = cursor
	set_connection_values(connection_name, values)


def reconcile_job(
	connection_name: str, step: int = 0, part: int = 0, chain: str | None = None, user: str | None = None
) -> None:
	from quickbooks_integration.reconcile.run import run as reconcile

	if chain and not refresh_lock(connection_name, chain):
		lost_lock(connection_name, "reconcile")
		return
	key = opening_data_key(connection_name)
	try:
		reconcile(connection_name, data=frappe.cache.get_value(key), raise_on_fail=False)
		frappe.cache.delete_value(key)
	except Exception as e:
		frappe.db.rollback()
		fail_runs(connection_name, "reconcile", e)
	release_after_commit(connection_name, user)


def reconcile_state(connection) -> dict:
	"""The last reconciliation, the opening runs, and the job state, for the wizard."""
	import json

	from quickbooks_integration.migrate.jobs import last_failure, masters_job_running

	detail = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection.name, "step": "reconcile", "status": "Completed"},
		["detail", "creation"],
		order_by="creation desc",
		as_dict=True,
	)
	opening = opening_totals(connection)
	return {
		"reconciliation": json.loads(detail.detail) if detail else None,
		"reconciled_on": detail.creation if detail else None,
		"opening": opening,
		"migration_complete": connection.migration_complete,
		"job_running": masters_job_running(connection.name),
		"failure": last_failure(connection.name),
	}


def opening_totals(connection) -> list[dict]:
	"""One row for each opening step, in step order: the totals of all its completed runs. The
	history step shows only with a history start date (D5)."""
	from quickbooks_integration.migrate.opening import STEP_NAMES

	rows = []
	for step in STEP_NAMES:
		if step == "history" and not connection.history_start_date:
			continue
		runs = frappe.get_all(
			"QuickBooks Sync Run",
			# A running step shows its progress so far.
			filters={
				"connection": connection.name,
				"step": f"opening:{step}",
				"status": ("in", ("Completed", "Running")),
			},
			fields=["records_created", "records_in_review", "detail"],
			order_by="creation desc",
		)
		if runs:
			rows.append(
				{
					"step": f"opening:{step}",
					"records_created": sum(r.records_created or 0 for r in runs),
					"records_in_review": sum(r.records_in_review or 0 for r in runs),
					# The newest run's warnings (the history import notes what it cannot read).
					"warnings": frappe.parse_json(runs[0].detail or "{}").get("warnings") or [],
				}
			)
	return rows
