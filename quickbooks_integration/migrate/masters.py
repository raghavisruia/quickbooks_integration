"""The masters step of the migration (SPEC 7.5 step 4, P3-S09, P3-S10).

Each entity is one Sync Run with the step name `masters:<Entity>`. The run keeps a cursor: the
number of records it has handled. A run that stops in the middle (a slice limit, a crash) keeps
the status Running, and the next run continues from its cursor. A record whose record map row
already holds its sync token is skipped, so a second full run creates and updates nothing.
"""

import frappe
from frappe.utils import cint, get_datetime, now_datetime

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import (
	CREATED,
	EXCLUDED,
	IN_REVIEW,
	UNCHANGED,
	UPDATED,
	MapperContext,
	Outcome,
)
from quickbooks_integration.engine.registry import registry

STEP_PREFIX = "masters:"
OPEN_STATUSES = ("Running", "Partial")
COUNTERS = {CREATED: "records_created", UPDATED: "records_updated", IN_REVIEW: "records_in_review"}
STATUS_BY_ACTION = {EXCLUDED: "Excluded", IN_REVIEW: "In Review"}


def master_entries() -> list:
	return [entry for entry in registry.ordered("master") if entry.module]


def read_data(client) -> dict:
	"""Every master list from QuickBooks, by entity, in batch requests (P10-S01)."""
	from quickbooks_integration.api.batch import query_many
	from quickbooks_integration.api.query import select_all

	return query_many(
		client,
		{
			entry.entity: (entry.entity, lambda start, entity=entry.entity: select_all(entity, start))
			for entry in master_entries()
		},
	)


def run_masters(
	connection, data: dict, max_records: int | None = None, on_progress=None, chain: str | None = None
) -> list:
	"""Map every master entity in dependency order. Return the Sync Run of each entity.

	`chain` names one job chain. An entity that this chain finished is not walked again.
	"""
	ctx = MapperContext.for_connection(connection)
	ctx.data = data
	runs = []
	budget = max_records
	for entry in master_entries():
		if chain and chain_finished(connection.name, entry.entity, chain):
			continue
		run = run_entity(ctx, entry, data.get(entry.entity, []), budget, on_progress, chain)
		runs.append(run)
		if budget is not None:
			budget -= cint(run.get("handled_now"))
			if run.status == "Running":
				break
	return runs


def chain_finished(connection: str, entity: str, chain: str) -> bool:
	return bool(
		frappe.db.exists(
			"QuickBooks Sync Run",
			{
				"connection": connection,
				"step": STEP_PREFIX + entity,
				"status": "Completed",
				"cursor_after": chain,
			},
		)
	)


def run_entity(ctx, entry, records: list[dict], max_records: int | None = None, on_progress=None, chain=None):
	handler = frappe.get_attr(entry.module)
	module = frappe.get_module(entry.module.rsplit(".", 1)[0])
	# QBO gives no fixed order. Sorting by Id first makes the order the same on each read, so
	# a resumed run's cursor points at the same records (the entity sort below is stable).
	by_id = sorted(records, key=lambda r: (len(str(r["Id"])), str(r["Id"])))
	ordered = module.sort_records(by_id) if hasattr(module, "sort_records") else by_id
	run = open_run(ctx.connection.name, entry.entity)
	run.records_read = len(ordered)
	run.cursor_after = chain
	# A resumed run starts at the top. QBO gives no fixed order, so a position is not stable.
	# A current record costs no write and does not count against the slice budget.
	handled = 0
	stopped = False
	# Records before the old cursor were counted by an earlier slice of this run. A record there
	# that this run tried already (Failed, Excluded) is not tried again, so the chain ends.
	resume_before = cint(run.cursor)
	for index in range(len(ordered)):
		if max_records is not None and handled >= max_records:
			stopped = True
			break
		if index < resume_before and tried_in_run(ctx, entry.entity, ordered[index], run):
			continue
		if map_one(ctx, entry.entity, handler, ordered[index], ordered, run, count=index >= resume_before):
			handled += 1
		run.cursor = str(index + 1)
		if on_progress:
			on_progress(run)
	run.handled_now = handled
	if not stopped and hasattr(module, "after_entity"):
		module.after_entity(ctx, ordered)
	if not stopped:
		run.status = "Completed"
		run.ended_at = now_datetime()
	run.save(ignore_permissions=True)
	return run


def tried_in_run(ctx, entity: str, record: dict, run) -> bool:
	row = record_map.find(ctx.connection.name, entity, record["Id"])
	return bool(
		row
		and row.last_synced
		and run.creation
		and get_datetime(row.last_synced) >= get_datetime(run.creation)
	)


def map_one(ctx, entity: str, handler, record: dict, records: list[dict], run, count: bool = True) -> bool:
	"""Map one record in a savepoint. A failure is stored on the record map row, and the run goes on.
	Return False for a current record, which needs no work."""
	row = record_map.find(ctx.connection.name, entity, record["Id"])
	if record_map.is_current(row, record):
		if count:
			run.records_skipped = cint(run.records_skipped) + 1
		return False
	frappe.db.savepoint("qbo_master")
	try:
		from quickbooks_integration.engine.field_map import scope

		with scope(ctx.connection.name, entity, record):
			outcome = (
				link_pair(ctx, handler, record, row)
				if record_map.is_pair(row)
				else handler(ctx, record, records)
			)
		status = STATUS_BY_ACTION.get(outcome.action, "Synced")
		# The store is in the savepoint too: a clash on a unique index fails this record only.
		record_map.store(
			ctx.connection.name, entity, record, status, outcome.doctype, outcome.name, outcome.reason
		)
	except Exception as e:
		frappe.db.rollback(save_point="qbo_master")
		ctx.forget(entity, record["Id"])
		reason = failure_reason(e)
		record_map.store(ctx.connection.name, entity, record, "Failed", reason=reason)
		run.records_failed = cint(run.records_failed) + 1
		frappe.log_error(
			title=f"QuickBooks {entity} {record['Id']} failed",
			reference_doctype="QuickBooks Connection",
			reference_name=ctx.connection.name,
		)
		return True
	ctx.remember(entity, record["Id"], outcome.name)
	# Each handled record counts once: created, updated, in review, or skipped (unchanged
	# or excluded), so the counts of a run add up to the records read.
	field = COUNTERS.get(outcome.action, "records_skipped")
	run.set(field, cint(run.get(field)) + 1)
	return True


def link_pair(ctx, handler, record: dict, row):
	"""An accepted pair links an existing record and never changes its fields. A module with
	`link_pair` adds what this company needs, such as an item's Item Default."""
	module = frappe.get_module(handler.__module__)
	if hasattr(module, "link_pair"):
		module.link_pair(ctx, record, row.document_name)
	return Outcome(UNCHANGED, row.document_type, row.document_name, record_map.MATCHED)


def open_run(connection: str, entity: str):
	"""The unfinished run of the entity, or a new one."""
	name = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection, "step": STEP_PREFIX + entity, "status": ("in", OPEN_STATUSES)},
		order_by="creation desc",
	)
	if name:
		return frappe.get_doc("QuickBooks Sync Run", name)
	return frappe.get_doc(
		{
			"doctype": "QuickBooks Sync Run",
			"connection": connection,
			"run_type": "Migration Step",
			"step": STEP_PREFIX + entity,
			"status": "Running",
			"started_at": now_datetime(),
			"cursor": "0",
			**dict.fromkeys(
				(
					"records_created",
					"records_updated",
					"records_skipped",
					"records_failed",
					"records_in_review",
				),
				0,
			),
		}
	).insert(ignore_permissions=True)


def progress(connection: str) -> list[dict]:
	"""The latest run of each master entity, for the Migrate step."""
	rows = []
	for entry in master_entries():
		run = frappe.get_all(
			"QuickBooks Sync Run",
			filters={"connection": connection, "step": STEP_PREFIX + entry.entity},
			fields=[
				"name",
				"status",
				"records_read",
				"records_created",
				"records_updated",
				"records_skipped",
				"records_failed",
				"records_in_review",
				"cursor",
				"ended_at",
				"error",
			],
			order_by="creation desc",
			limit=1,
		)
		rows.append({"entity": entry.entity, **(run[0] if run else {})})
	return rows
