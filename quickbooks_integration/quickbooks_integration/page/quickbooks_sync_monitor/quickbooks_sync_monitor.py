"""Whitelisted methods of the QuickBooks Sync Monitor page (engine/monitor.py).

Reading needs read on the connection, so an Accounts Manager can read the page (SPEC 7.2). The
retry needs write on the connection.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.xlsxutils import make_xlsx

from quickbooks_integration.engine import monitor, monitor_rows


def _read(connection: str) -> None:
	frappe.has_permission("QuickBooks Connection", "read", connection, throw=True)


def resolve(connection: str | None, company: str | None) -> str | None:
	"""The connection of the page: the one named, the one of the company, or the first one."""
	if connection:
		return connection
	if company:
		return frappe.db.get_value("QuickBooks Connection", {"company": company})
	rows = frappe.get_list("QuickBooks Connection", pluck="name", order_by="creation asc", limit=1)
	return rows[0] if rows else None


@frappe.whitelist(methods=["GET", "POST"])
def get_monitor(
	connection: str | None = None,
	status: str | None = None,
	entity: str | None = None,
	origin: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	start: int = 0,
	company: str | None = None,
	tab: str | None = None,
	record_type: str | None = None,
	direction: str | None = None,
	page_length: int = monitor.PAGE_LENGTH,
	search: str | None = None,
	date_based_on: str | None = None,
) -> dict:
	"""The page of the QuickBooks Sync screen (W8): the alerts, the stat cards, the tab counts, and
	one page of rows. The filters run on the server (P12-S08)."""
	from quickbooks_integration.engine.monitor_types import type_options

	connection = resolve(connection, company)
	if not connection:
		frappe.has_permission("QuickBooks Connection", "read", throw=True)
		return {"connection": None, "rows": [], "total": 0}
	_read(connection)
	filters = {
		"entity": entity,
		"origin": origin,
		"from_date": from_date,
		"to_date": to_date,
		"record_type": record_type,
		"direction": direction,
		"date_based_on": date_based_on,
	}
	length = cint(page_length) if cint(page_length) in monitor.PAGE_LENGTHS else monitor.PAGE_LENGTHS[0]
	summary = monitor.summary(connection, **filters)
	# The grouped counts of the summary give the total of the tab: no second COUNT (round 2).
	total = None if status else summary["tabs"].get(tab or "all")
	return {
		"connection": connection,
		"company": frappe.db.get_value("QuickBooks Connection", connection, "company"),
		# The companies that the Company filter offers: those with a connection.
		"companies": frappe.get_all(
			"QuickBooks Connection", filters={"company": ("is", "set")}, pluck="company", order_by="creation asc"
		),
		"summary": summary,
		**monitor.rows(
			connection,
			start=start,
			page_length=length,
			status=status,
			tab=tab,
			total=total,
			search=search,
			**filters,
		),
		"page_length": length,
		# The export has a limit: the page knows it before the press (the button says why it waits).
		"export_limit": monitor_rows.EXPORT_LIMIT,
		"type_options": type_options(),
		"can_write": bool(frappe.has_permission("QuickBooks Connection", "write", connection)),
	}


@frappe.whitelist(methods=["GET"])
def export_rows(
	connection: str | None = None,
	status: str | None = None,
	entity: str | None = None,
	origin: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	company: str | None = None,
	tab: str | None = None,
	record_type: str | None = None,
	direction: str | None = None,
	search: str | None = None,
	date_based_on: str | None = None,
) -> None:
	connection = resolve(connection, company)
	if not connection:
		frappe.throw(_("No QuickBooks company is set up yet."), title=_("No Connection"))
	_read(connection)
	frappe.has_permission("QuickBooks Record Map", "export", throw=True)
	table = monitor_rows.export(
		connection,
		status=status,
		entity=entity,
		origin=origin,
		from_date=from_date,
		to_date=to_date,
		tab=tab,
		record_type=record_type,
		direction=direction,
		search=search,
		date_based_on=date_based_on,
	)
	# The file is named after the company and the tab, so two files in one folder say which is which.
	company = frappe.db.get_value("QuickBooks Connection", connection, "company")
	frappe.response.update(
		{
			"filename": monitor_rows.export_name(company, tab),
			"filecontent": make_xlsx(table, _("QuickBooks Sync")).getvalue(),
			"type": "binary",
		}
	)


@frappe.whitelist(methods=["POST"])
def resume_sync(connection: str) -> dict:
	"""The Resume action of the "Sync is paused" alert (P12-S10)."""
	doc = frappe.get_doc("QuickBooks Connection", connection)
	return doc.set_paused(0)


@frappe.whitelist(methods=["POST"])
def retry_rows(connection: str, names: str | list) -> dict:
	"""The bulk retry runs as a job: each row calls QBO, and a web request must stay short. The
	open page reads its rows again when the job ends (monitor_rows.notify)."""
	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	rows = json.loads(names) if isinstance(names, str) else names
	# Only names of rows, and one page at most (phase 10 review).
	if not isinstance(rows, list) or len(rows) > 500 or not all(isinstance(n, str) for n in rows):
		frappe.throw(_("Select up to 500 rows to try again."), title=_("Too Many Rows"))
	# Only the rows that a retry can act on count: the toast says the real number.
	rows = monitor_rows.retryable(connection, rows)
	if not rows:
		return {"queued": 0}
	frappe.enqueue(
		"quickbooks_integration.engine.monitor.retry",
		queue="long",
		# The same rows give the same job, so a second click joins it (round 3 of phase 12).
		job_id=f"qbo-bulk-retry::{connection}::{hashlib.sha256(','.join(sorted(rows)).encode()).hexdigest()[:12]}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection=connection,
		names=rows,
	)
	return {"queued": len(rows)}
