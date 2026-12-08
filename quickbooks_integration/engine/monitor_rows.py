"""The words of each row of the QuickBooks Sync page and of its export (Phase 12, W8).

One state has one word on every screen: the label, the color, and the sentence of a row come from
`document_sync.row_status`, the renderer of the document form. So a cancelled document reads
"Cancelled" or "Failed to cancel" on the page too. The page adds one state that the stored status
cannot give: "Not sent", for a queued row whose job does not run any more.
"""

import re

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

# A push job ends in seconds. A row that stays Queued for longer has no job that will send it.
STALE_MINUTES = 30
EXPORT_LIMIT = 10000
UPDATE_EVENT = "qbo_sync_monitor_update"
# The tab labels of the page; the JS has the same labels (a test keeps them equal).
TAB_LABELS = {
	"all": "All",
	"failed": "Failed",
	"in_review": "In review",
	"queued": "Queued",
	"synced": "Synced",
	"excluded": "Excluded",
}
# The Activity column of the page and of the export, in the fixed words of the Errors page.
ACTIVITY_WORDS = {"ERPNext": "Send to QuickBooks", "QuickBooks": "Copy to ERPNext"}
REVIEW_STATUSES = ("In Review", "Conflict")


def decorate(rows: list, connection) -> None:
	"""Add the label, the theme, the sentence, `can_retry`, and the review item of each row."""
	from quickbooks_integration.api.document_sync import row_status

	can_write = bool(frappe.has_permission("QuickBooks Connection", "write", connection.name))
	states = docstatus_of(rows)
	items = review_items(rows)
	stale_before = add_to_date(now_datetime(), minutes=-STALE_MINUTES)
	for row in rows:
		row["reason"] = clean_reason(row.get("reason"))
		docstatus = states.get((row.get("document_type"), row.get("document_name")), 0)
		status = row_status(row, docstatus, connection.mode)
		# The form reads the time from last_synced only for a synced row; the page keeps it for each row.
		status.pop("last_synced", None)
		row.update(status)
		row["can_retry"] = row.status == "Failed"
		if is_stale(row, stale_before):
			row.update(not_sent(can_write))
		row["review_item"] = items.get(row.name)


def is_stale(row, stale_before) -> bool:
	"""A queued push that waits longer than a sync takes: its job is gone (a worker stopped)."""
	return (
		row.status == "Queued"
		and bool(row.get("pending_operation"))
		and bool(row.get("modified"))
		and get_datetime(row.modified) < stale_before
	)


def not_sent(can_write: bool) -> dict:
	fix = _("Click Retry.") if can_write else _("A QuickBooks Manager can retry it.")
	return {
		"label": _("Not sent"),
		"theme": "orange",
		"text": _("This record waits longer than a sync takes, so its sync job is not running.") + " " + fix,
		"can_retry": True,
	}


def clean_reason(reason: str | None) -> str | None:
	"""A stored error can start with its exception class name, which is not for the user."""
	return re.sub(r"^\w+(Error|Exception): ", "", reason) if reason else reason


def retryable(connection: str, names: list[str]) -> list[str]:
	"""The rows of `names` that a retry can act on: a failure, or a queued push with no job."""
	stale_before = add_to_date(now_datetime(), minutes=-STALE_MINUTES)
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={"name": ("in", names), "connection": connection, "status": ("in", ("Failed", "Queued"))},
		fields=["name", "status", "pending_operation", "modified"],
	)
	return [row.name for row in rows if row.status == "Failed" or is_stale(row, stale_before)]


def notify(connection: str, message: str | None = None) -> None:
	"""Tell the open sync page of the user that a retry ended, or that it did not run."""
	frappe.publish_realtime(
		UPDATE_EVENT,
		{"connection": connection, "message": message},
		user=frappe.session.user,
		after_commit=True,
	)


def export(connection: str, search: str | None = None, **filters) -> list[list]:
	"""The rows of the tab as a table: the columns and the words of the page, without the pages."""
	from quickbooks_integration.engine import monitor

	doc = frappe.get_doc("QuickBooks Connection", connection)
	extra, or_filters = monitor.search_of(search)
	data = frappe.get_all(
		"QuickBooks Record Map",
		filters=monitor.as_list(monitor.filters_of(connection, **filters)) + extra,
		or_filters=or_filters,
		fields=monitor.FIELDS,
		order_by="last_synced desc, modified desc",
		limit=EXPORT_LIMIT + 1,
	)
	if len(data) > EXPORT_LIMIT:
		frappe.throw(
			_("This export holds more than {0} records. Narrow the filters to {0} records or fewer.").format(
				EXPORT_LIMIT
			),
			title=_("Export Too Large"),
		)
	monitor.describe(data, doc)
	header = [
		_("Date"),
		_("Activity"),
		_("Record"),
		_("Transaction ID"),
		_("Amount"),
		_("Currency"),
		_("Status"),
		_("Reason"),
		_("QuickBooks ID"),
	]
	return [header] + [export_line(row) for row in data]


def export_line(row) -> list:
	return [
		row.last_synced,
		_(ACTIVITY_WORDS.get(row.origin, "")) if row.origin else "",
		row.type,
		row.document_label or document_words(row),
		row.amount,
		row.currency,
		row.label,
		row.text or "",
		row.qbo_id,
	]


def document_words(row) -> str:
	"""A record with no ERPNext document: its type and QuickBooks number, as on the page."""
	if row.qbo_id:
		return _("{0} #{1} in QuickBooks").format(row.type, row.qbo_id)
	return _("{0} in QuickBooks").format(row.type)


def export_name(company: str | None, tab: str | None) -> str:
	label = _(TAB_LABELS.get(tab or "all", "All"))
	return " - ".join(part for part in (_("QuickBooks Sync"), company, label) if part) + ".xlsx"


def docstatus_of(rows: list) -> dict:
	"""The docstatus of each row's document, for the words of a cancelled document."""
	by_type = {}
	for row in rows:
		if row.get("document_type") and row.get("document_name"):
			by_type.setdefault(row.document_type, []).append(row.document_name)
	states = {}
	for doctype, names in by_type.items():
		if not frappe.get_meta(doctype).is_submittable:
			continue
		for found in frappe.get_all(doctype, filters={"name": ("in", names)}, fields=["name", "docstatus"]):
			states[(doctype, found.name)] = found.docstatus
	return states


def review_items(rows: list) -> dict:
	"""The open review item of each row in review, when the user can read review items."""
	names = [row.name for row in rows if row.status in REVIEW_STATUSES]
	if not names or not frappe.has_permission("QuickBooks Review Item", "read"):
		return {}
	items = frappe.get_list(
		"QuickBooks Review Item",
		filters={"record_map": ("in", names), "status": "Open"},
		fields=["name", "record_map"],
	)
	return {item.record_map: item.name for item in items}
