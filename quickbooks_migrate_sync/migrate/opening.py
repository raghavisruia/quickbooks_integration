"""The opening steps in sequence (SPEC 7.5 steps 5 to 8). Each step is a Sync Run."""

import frappe
from frappe.utils import now_datetime

from quickbooks_migrate_sync.migrate import (
	extras,
	history,
	opening_invoices,
	opening_ledger,
	opening_parties,
	opening_stock,
)
from quickbooks_migrate_sync.migrate.opening_base import OpeningContext

# name, function(ctx, max_records). A step that can hold many records takes a slice size.
STEPS = (
	("ledger", lambda ctx, n=None: opening_ledger.run(ctx)),
	("invoices", lambda ctx, n=None: opening_invoices.run(ctx, "invoices", n)),
	("bills", lambda ctx, n=None: opening_invoices.run(ctx, "bills", n)),
	("parties", lambda ctx, n=None: opening_parties.run(ctx, n)),
	("stock", lambda ctx, n=None: opening_stock.run(ctx)),
	# Step 10 of SPEC 7.5. It does nothing without a history start date.
	("history", lambda ctx, n=None: history.run(ctx, n)),
	# Phase 9: budgets, recurring templates, and attachments (D28 to D30).
	("extras", lambda ctx, n=None: extras.run(ctx, n)),
)
STEP_NAMES = tuple(name for name, _function in STEPS)


def run_step(connection, data: dict, step: str, max_records: int | None = None):
	"""Run one step, or one slice of it, and keep one Sync Run for the step. Return (run, more),
	where `more` says that the slice stopped before the end of the step."""
	ctx = OpeningContext(connection, data)
	made = dict(STEPS)[step](ctx, max_records)
	name = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection.name, "step": f"opening:{step}", "status": "Running"},
		order_by="creation desc",
	)
	run = (
		frappe.get_doc("QuickBooks Sync Run", name)
		if name
		else frappe.get_doc(
			{
				"doctype": "QuickBooks Sync Run",
				"connection": connection.name,
				"run_type": "Migration Step",
				"step": f"opening:{step}",
				"started_at": now_datetime(),
				"records_created": 0,
			}
		)
	)
	run.records_created = (run.records_created or 0) + len(made)
	# The history step also counts the records in review and the failed ones.
	counts = getattr(ctx, "counts", None) or {}
	run.records_in_review = (run.records_in_review or 0) + counts.get("In Review", 0)
	run.records_failed = (run.records_failed or 0) + counts.get("Failed", 0)
	warnings = (data.get("history") or {}).get("warnings") if step == "history" else None
	if warnings:
		run.detail = frappe.as_json({"warnings": warnings})
	run.status = "Running" if ctx.more else "Completed"
	run.ended_at = None if ctx.more else now_datetime()
	run.save(ignore_permissions=True)
	return run, ctx.more


def run_opening(connection, data: dict) -> list:
	"""Run every step at once (tests and the gate). A second run creates no document (P4-S12)."""
	return [run_step(connection, data, step)[0] for step in STEP_NAMES]


def opening_dates(connection) -> tuple[str, str]:
	"""(opening date, start of its fiscal year) of the connection."""
	from erpnext.accounts.utils import get_fiscal_year

	opening = str(connection.opening_date)
	year_start = get_fiscal_year(opening, company=connection.company)[1]
	return opening, str(year_start)
