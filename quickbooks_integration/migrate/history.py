"""The history import (SPEC 7.5 step 10, D6, P5-S23).

With a history start date, each QBO transaction dated after the opening date becomes an ERPNext
document through the same inbound mappers as the sync. The records go in date order. On one
date the entity order of SPEC 5.5 applies (documents, then payments, then deposits), so a
payment comes after the invoices it pays. A record that an earlier slice or run posted or sent
to review is skipped, so the import continues after a stop and a second run creates nothing.
"""

import frappe
from frappe.utils import get_datetime

from quickbooks_integration.engine import inbound, record_map
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.migrate.history_data import HISTORY_ENTITIES

RANK = {entity: n for n, entity in enumerate(HISTORY_ENTITIES)}


def ordered(records: dict) -> list[tuple[str, dict]]:
	rows = [(entity, record) for entity, entity_records in records.items() for record in entity_records]
	dates = {(entity, str(record["Id"])): record.get("TxnDate") or "" for entity, record in rows}
	return sorted(
		rows,
		key=lambda r: (
			sort_date(r[1], dates),
			RANK.get(r[0], 99),
			int(r[1]["Id"]) if str(r[1]["Id"]).isdigit() else 0,
		),
	)


def sort_date(record: dict, dates: dict) -> str:
	"""QuickBooks lets a payment apply to an invoice with a later date. Such a payment sorts on the
	date of the newest document that it links, so the import posts that document first."""
	linked = (
		dates.get((link.get("TxnType"), str(link.get("TxnId"))), "")
		for line in record.get("Line") or []
		for link in line.get("LinkedTxn") or []
	)
	return max([record.get("TxnDate") or "", *linked])


def tried(row, record: dict, started_at) -> bool:
	"""A record that failed in this import already: the next slice must not take it again."""
	return bool(
		row
		and row.status == inbound.FAILED
		and str(row.qbo_sync_token or "") == str(record.get("SyncToken") or "")
		and started_at
		and row.last_synced
		and get_datetime(row.last_synced) >= get_datetime(started_at)
	)


def done_rows(connection: str, entities) -> dict:
	"""(entity, QBO ID) to its record map row, in one query, so a slice does not read the rows of
	the records that earlier slices handled one at a time."""
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={"connection": connection, "qbo_entity": ("in", list(entities))},
		fields=[
			"qbo_entity",
			"qbo_id",
			"status",
			"qbo_sync_token",
			"last_synced",
			"document_type",
			"document_name",
		],
	)
	return {(r.qbo_entity, r.qbo_id): r for r in rows}


def run(ctx, max_records: int | None = None) -> list[str]:
	"""Import the history records. With `max_records`, stop after that many were handled and set
	`ctx.more`. The counts of each status go to `ctx.counts`."""
	history = ctx.data.get("history")
	if not history:
		return []
	mapper_ctx = MapperContext.for_connection(ctx.connection)
	ctx.counts = getattr(ctx, "counts", None) or {}
	rows = done_rows(ctx.connection.name, history["records"])
	# The starts of item stock come first, so a sale of the same item finds its stock (S3).
	from quickbooks_integration.migrate import history_ledger

	history_ledger.run(ctx, starts_only=True)
	made, handled = [], 0
	for entity, record in ordered(history["records"]):
		row = rows.get((entity, str(record["Id"])))
		if row and (inbound.held(row, record) or tried(row, record, history.get("started_at"))):
			continue
		if max_records is not None and handled >= max_records:
			ctx.more = True
			break
		handled += 1
		status = inbound.process(mapper_ctx, entity, record)
		ctx.counts[status] = ctx.counts.get(status, 0) + 1
		if status == inbound.SYNCED:
			made.append(f"{entity} {record['Id']}")
	if not ctx.more:
		# The records are in: the ledger entries that no record carries come last (phase 8).
		history_ledger.run(ctx)
	return made
