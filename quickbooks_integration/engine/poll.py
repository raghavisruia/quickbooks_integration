"""The CDC poll of a connection (SPEC 7.4 inbound flow, D15, D16, D18, D24, section 9).

A scheduler job queues a poll for each connection in a sync mode, at the poll interval
(sync_health.py: every 6 hours while webhooks work, else the interval of the connection, longer
after failed polls, and none while QuickBooks refuses the sign-in). The poll
reads the changes since the cursor, maps the masters first and then the transactions in date
order, and moves the cursor only after the whole batch is committed. A cursor older than the CDC
look-back reads with queries and keeps a warning. At 90% of the monthly call budget the interval
doubles; at 100% the poll stops with a message (D16). A paused connection runs no poll.
"""

import zoneinfo

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	convert_utc_to_system_timezone,
	get_datetime,
	get_system_timezone,
	now_datetime,
)

from quickbooks_integration.api.budget import get_budget_state
from quickbooks_integration.api.cdc import cursor_too_old, read_by_query, read_changes
from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import inbound
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.engine.registry import registry

# The lock lives in sync_lock.py; the jobs and tests import it from here as well.
from quickbooks_integration.engine.sync_lock import (
	JOB_LOCK_SECONDS,
	lock_key,
	release_after_commit,
	release_sync_lock,
	take_sync_lock,
)
from quickbooks_integration.engine.sync_user import as_sync_user

SYNC_MODES = ("One-way Sync", "Two-way Sync")
# CDC does not support these, so the daily full pass reads them (SPEC 5.3).
NO_CDC = ("TaxCode", "TaxRate", "TaxAgency", "CompanyCurrency")
DEFAULT_INTERVAL = 15
SLOW_DOWN, STOP = 0.9, 1.0
MAX_RETRIES = 5
POLL_TIMEOUT = 3600


def not_polling(connection) -> str | None:
	"""The reason a connection runs no poll now, or None."""
	if connection.mode not in SYNC_MODES:
		return _("The connection is not in a sync mode.")
	if cint(connection.paused):
		return _("The connection is paused.")
	from quickbooks_integration.engine.sync_health import sign_in_stopped

	if stopped := sign_in_stopped(connection.name):
		return stopped
	if get_budget_state(connection)["ratio"] >= STOP:
		return _("The monthly call budget is used up, so polling stops until next month or a larger budget.")
	return None


def interval_minutes(connection) -> int:
	"""The poll interval (14 Dec 2026): the safety net while webhooks work, else the interval of the
	connection; longer after failed polls in a row; doubled at 90% of the call budget (D16)."""
	from quickbooks_integration.engine.sync_health import (
		SAFETY_NET_MINUTES,
		backoff,
		poll_failures,
		webhooks_work,
	)

	minutes = (
		SAFETY_NET_MINUTES
		if webhooks_work(connection)
		else cint(connection.poll_interval_minutes) or DEFAULT_INTERVAL
	)
	minutes = backoff(minutes, poll_failures(connection.name))
	return minutes * 2 if get_budget_state(connection)["ratio"] >= SLOW_DOWN else minutes


def schedule_polls() -> None:
	"""Scheduler (each few minutes): queue the poll of each connection that is due."""
	for name in frappe.get_all(
		"QuickBooks Connection", filters={"mode": ("in", SYNC_MODES), "paused": 0}, pluck="name"
	):
		connection = frappe.get_doc("QuickBooks Connection", name)
		# A poll that failed counts as a try too, so it waits for the interval (and the D16 slow-down).
		last = max_time(connection.last_successful_poll, last_poll_try(name))
		if not_polling(connection) or (
			last and get_datetime(last) > add_to_date(now_datetime(), minutes=-interval_minutes(connection))
		):
			continue
		queue_poll(name)


def last_poll_try(connection_name: str):
	return frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection_name, "run_type": ("in", ("CDC Poll", "Full Pass"))},
		"creation",
		order_by="creation desc",
	)


def max_time(*values):
	values = [get_datetime(v) for v in values if v]
	return max(values) if values else None


def queue_poll(connection_name: str, full: bool = False) -> None:
	"""The long queue and its timeout: a large batch (a 30-day backlog, a full pass) is one
	transaction, and the default queue would stop it after 300 seconds every time."""
	frappe.enqueue(
		"quickbooks_integration.engine.poll.poll",
		queue="long",
		timeout=POLL_TIMEOUT,
		job_id=f"qbo-poll::{connection_name}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection_name,
		full=full,
	)


def full_pass_key(connection_name: str) -> str:
	return f"qbo_full_pass_due:{connection_name}"


def daily_full_pass() -> None:
	"""Scheduler (daily): mark a full pass due for each connection in a sync mode (SPEC 7.4 step 9).
	The next poll honours the mark, so a poll that runs at that moment cannot drop the pass."""
	for name in frappe.get_all(
		"QuickBooks Connection", filters={"mode": ("in", SYNC_MODES), "paused": 0}, pluck="name"
	):
		frappe.cache.set_value(full_pass_key(name), 1, expires_in_sec=3 * 24 * 3600)
		queue_poll(name)


def poll_entities() -> list[str]:
	return [entry.entity for entry in registry.ordered() if entry.entity not in NO_CDC]


@as_sync_user
def poll(connection_name: str, full: bool = False) -> dict:
	"""Read and map the changes since the cursor. Return the counts and any warning."""
	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	reason = not_polling(connection)
	if reason:
		return {"skipped": reason}
	token = take_sync_lock(connection_name)
	if not token:
		return {"skipped": _("Another sync job of the connection runs now.")}
	try:
		return poll_locked(connection, full or bool(frappe.cache.get_value(full_pass_key(connection_name))))
	finally:
		release_after_commit(connection_name, token)


def poll_locked(connection, full: bool) -> dict:
	from quickbooks_integration.api.client import QuickBooksClient

	since = get_datetime(connection.cdc_cursor or connection.last_successful_poll or connection.cutover_date)
	if full:
		since = min(since, add_days(now_datetime(), -1))
	frappe.db.savepoint("qbo_poll")
	try:
		client = QuickBooksClient(connection)
		warning = None
		if cursor_too_old(since):
			changes, server_time = read_by_query(client, poll_entities(), qbo_time(since))
			warning = _("The last poll is more than 30 days old, so the poll read the changes with queries.")
		else:
			changes, server_time = read_changes(client, poll_entities(), qbo_time(since))
			if not full:
				from quickbooks_integration.engine.sync_health import judge_webhooks

				judge_webhooks(connection, changes, since)
		future_after = frappe.db.get_default(future_key(connection.name))
		if future_after:
			from quickbooks_integration.migrate.history_data import add_future

			changes, future_warnings = add_future(client, changes, future_after)
			warning = " ".join(text for text in [warning, *future_warnings] if text) or None
		read = sum(len(rows) for rows in changes.values())
		# An empty poll writes no Sync Run row (14 Dec 2026): it would only fill the list.
		run = start_run(connection.name, read, warning, full) if (read or full or warning) else None
		if run:
			apply_changes(connection, changes, run)
		if full:
			from quickbooks_integration.setup.taxes import sync_tax_maps

			sync_tax_maps(connection, client)
			frappe.cache.delete_value(full_pass_key(connection.name))
		finish_run(run, connection.name, server_time)
		if future_after:
			frappe.db.set_default(future_key(connection.name), None)
	except Exception as e:
		# The cursor does not move, so the next poll reads the same changes again.
		frappe.db.rollback(save_point="qbo_poll")
		failed_run(connection.name, full, e)
		from quickbooks_integration.engine.sync_health import poll_failed

		poll_failed(connection.name)
		frappe.log_error(title=f"QuickBooks poll of {connection.name} failed")
		return {"error": failure_reason(e)}
	from quickbooks_integration.engine.sync_health import poll_worked

	poll_worked(connection.name)
	return {"run": run.name if run else None, "warning": warning}


def future_key(connection_name: str) -> str:
	return f"qbo_future_after:{connection_name}"


def failed_run(connection_name: str, full: bool, error: Exception) -> None:
	"""A Failed run of the poll type, so the Sync Monitor shows "The last poll stopped"."""
	frappe.get_doc(
		{
			"doctype": "QuickBooks Sync Run",
			"connection": connection_name,
			"run_type": "Full Pass" if full else "CDC Poll",
			"step": "poll",
			"status": "Failed",
			"started_at": now_datetime(),
			"ended_at": now_datetime(),
			"error": failure_reason(error),
		}
	).insert(ignore_permissions=True)


def apply_changes(connection, changes: dict, run) -> None:
	"""Masters first, in dependency order, then the transactions in date order."""
	from quickbooks_integration.engine.echo import skip_inbound
	from quickbooks_integration.migrate.history import ordered
	from quickbooks_integration.migrate.masters import map_one

	ctx = MapperContext.for_connection(connection)
	ctx.data = {entity: rows for entity, rows in changes.items()}
	for entry in registry.ordered("master"):
		rows = [r for r in changes.get(entry.entity) or [] if r.get("status") != "Deleted"]
		handler = frappe.get_attr(entry.module)
		for record in rows:
			if skip_inbound(connection, entry.entity, record, master=True):
				count(run, inbound.SKIPPED)
				continue
			map_one(ctx, entry.entity, handler, record, rows, run)
	transactions = {e.entity: changes.get(e.entity) or [] for e in registry.ordered("transaction")}
	for entity, record in ordered(
		{e: [r for r in rows if r.get("status") != "Deleted"] for e, rows in transactions.items()}
	):
		if skip_inbound(connection, entity, record, master=False):
			count(run, inbound.SKIPPED)
			continue
		count(run, inbound.process(ctx, entity, record, sync=True))
	for entity, rows in transactions.items():
		for record in rows:
			if record.get("status") == "Deleted":
				count(run, inbound.delete(ctx, entity, record["Id"]))


def count(run, status: str) -> None:
	field = {
		inbound.SYNCED: "records_created",
		inbound.IN_REVIEW: "records_in_review",
		inbound.FAILED: "records_failed",
	}.get(status, "records_skipped")
	run.set(field, cint(run.get(field)) + 1)


def start_run(connection_name: str, read: int, warning: str | None, full: bool = False):
	return frappe.get_doc(
		{
			"doctype": "QuickBooks Sync Run",
			"connection": connection_name,
			"run_type": "Full Pass" if full else "CDC Poll",
			"step": "poll",
			"status": "Running",
			"started_at": now_datetime(),
			"records_read": read,
			"detail": frappe.as_json({"warnings": [warning] if warning else []}),
		}
	).insert(ignore_permissions=True)


def finish_run(run, connection_name: str, server_time: str) -> None:
	"""The cursor moves only after the batch is committed (SPEC 7.4 step 8)."""
	from quickbooks_integration.reconcile.run import set_connection_values

	if run:
		run.status = "Completed"
		run.ended_at = now_datetime()
		run.cursor_after = server_time
		run.save(ignore_permissions=True)
	values = {"cdc_cursor": system_time(server_time), "last_successful_poll": now_datetime()}
	if frappe.flags.in_test:
		set_connection_values(connection_name, values)
	else:
		frappe.db.after_commit.add(lambda: set_connection_values(connection_name, values))


def qbo_time(value) -> str:
	"""A site datetime (system time zone, no offset) as an ISO time with the offset, for QBO."""
	return (
		get_datetime(value)
		.replace(tzinfo=zoneinfo.ZoneInfo(get_system_timezone()), microsecond=0)
		.isoformat()
	)


def system_time(value: str):
	"""A QBO time with an offset as a site datetime in the system time zone."""
	return convert_utc_to_system_timezone(
		get_datetime(value).astimezone(zoneinfo.ZoneInfo("UTC")).replace(tzinfo=None)
	).replace(tzinfo=None)
