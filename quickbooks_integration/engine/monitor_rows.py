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
	"all": "All Records",
	"failed": "Failed",
	"in_review": "In Review",
	"queued": "Queued",
	"synced": "Synced",
	"excluded": "Excluded",
}
# The Activity column of the page and of the export, in the fixed words of the Errors page.
ACTIVITY_WORDS = {"ERPNext": "Send to QuickBooks", "QuickBooks": "Copy to ERPNext"}
REVIEW_STATUSES = ("In Review", "Conflict")
# The Transaction Status column: the state of the ERPNext document, as on TaxJar (14 Dec 2026).
DOC_STATES = {0: "Draft", 1: "Submitted", 2: "Cancelled"}
# The party of a document: the first of these fields that its DocType has.
# A party record is its own party.
PARTY_DOCTYPES = ("Customer", "Supplier", "Employee")
PARTY_FIELDS = ("customer_name", "customer", "supplier_name", "supplier", "party_name", "party", "employee_name")


def decorate(rows: list, connection) -> None:
	"""Add the label, the theme, the sentence, `can_retry`, and the review item of each row."""
	from quickbooks_integration.api.document_sync import row_status

	can_write = bool(frappe.has_permission("QuickBooks Connection", "write", connection.name))
	states = docstatus_of(rows)
	parties = party_of(rows)
	logs = api_logs_of(rows, connection.name)
	items = review_items(rows)
	stale_before = add_to_date(now_datetime(), minutes=-STALE_MINUTES)
	for row in rows:
		row["reason"] = clean_reason(row.get("reason"))
		key = (row.get("document_type"), row.get("document_name"))
		docstatus = states.get(key, 0)
		# A record with no submittable ERPNext document has no transaction status.
		row["doc_status"] = _(DOC_STATES[states[key]]) if key in states else None
		row["party"] = parties.get(key)
		status = row_status(row, docstatus, connection.mode)
		# The form reads the time from last_synced only for a synced row; the page keeps it for each row.
		status.pop("last_synced", None)
		row.update(status)
		row["can_retry"] = row.status == "Failed"
		if key in states:
			row.update(sync_words(row, states[key], connection.mode))
		if is_stale(row, stale_before):
			row.update(not_sent(can_write))
		row["review_item"] = items.get(row.name)
		row["api_logs"] = logs.get(row.name) or []
		# The (i) icon follows the Sync Status, as on TaxJar (14 Dec 2026): a word that does not say
		# why (Failed, Excluded, …) gets the icon; Synced, Queued, and Submit to Sync say it all, and
		# their badge alone opens the hover card.
		row["show_info"] = row.label not in (_("Synced"), _("Queued"), _("Submit to Sync"))


def sync_words(row, docstatus: int, mode: str | None) -> dict:
	"""The Sync Status of the page says only the sync; the Transaction Status column says the state
	of the document (owner decision of 14 Dec 2026, as on TaxJar). The document form keeps its own
	words."""
	if docstatus == 0:
		# Nothing goes to QuickBooks before submit.
		return {"label": _("Submit to Sync"), "theme": "orange", "can_retry": False}
	if docstatus != 2 or row.status not in ("Synced", "Excluded"):
		return {}
	if row.status == "Excluded":
		# Cancelled before it went to the other system: it stays out of the sync.
		return {"label": _("Excluded"), "theme": "gray"}
	# A cancel that reached the other system is Synced with its reason (push_cancel, inbound,
	# inbound_delete); a Synced row with no reason was cancelled in ERPNext only.
	if row.get("reason") or mode == "Two-way Sync":
		return {"label": _("Synced"), "theme": "green"}
	return {
		"label": _("Not synced"),
		"theme": "orange",
		"text": row.get("reason") or _("Cancelled in ERPNext only. QuickBooks still has the record."),
	}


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
		order_by=monitor.order_of(filters.get("date_based_on")),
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
		_("Activity Date"),
		_("Transaction Date"),
		_("Activity"),
		_("Type"),
		_("ERPNext ID"),
		_("Party"),
		_("Amount"),
		_("Currency"),
		_("Transaction Status"),
		_("Sync Status"),
		_("Reason"),
		_("QuickBooks ID"),
	]
	return [header] + [export_line(row) for row in data]


def export_line(row) -> list:
	return [
		row.last_synced,
		row.transaction_date,
		_(ACTIVITY_WORDS.get(row.origin, "")) if row.origin else "",
		row.type,
		row.document_label or "",
		row.party or "",
		row.amount,
		row.currency,
		row.doc_status or "",
		row.label,
		row.text or "",
		row.qbo_id,
	]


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


def party_of(rows: list) -> dict:
	"""The customer, the supplier, or the other party of each row's document. A master record (a
	customer, an item) has none."""
	by_type = {}
	for row in rows:
		if row.get("document_type") and row.get("document_name"):
			by_type.setdefault(row.document_type, []).append(row.document_name)
	parties = {}
	for doctype, names in by_type.items():
		if doctype in PARTY_DOCTYPES:
			# A customer, a supplier, or an employee is its own party: the row names it here, now that
			# the table has no Transaction ID column (14 Dec 2026).
			for name in names:
				parties[(doctype, name)] = name
			continue
		meta = frappe.get_meta(doctype)
		field = next((f for f in PARTY_FIELDS if meta.has_field(f)), None)
		if not field:
			continue
		for found in frappe.get_all(doctype, filters={"name": ("in", names)}, fields=["name", field]):
			if found.get(field):
				parties[(doctype, found.name)] = found.get(field)
	return parties


def api_logs_of(rows: list, connection: str) -> dict:
	"""The API log rows of each record (14 Dec 2026): the calls that name its ERPNext document (a
	push, a cancel), and the calls to its QuickBooks record (the path ends in its type and ID). A
	regular check of QuickBooks reads all changes at once and names no record, so it is not here."""
	if not frappe.has_permission("QuickBooks API Log", "read"):
		return {}
	found = {}
	by_document = {}
	for row in rows:
		if row.get("document_name"):
			by_document.setdefault((row.document_type, row.document_name), []).append(row.name)
	if by_document:
		for log in frappe.get_all(
			"QuickBooks API Log",
			filters={"connection": connection, "reference_name": ("in", [name for _t, name in by_document])},
			fields=["name", "reference_doctype", "reference_name"],
			order_by="creation desc",
		):
			for row_name in by_document.get((log.reference_doctype, log.reference_name), []):
				found.setdefault(row_name, []).append(log.name)
	for row in rows:
		if row.get("qbo_entity") and row.get("qbo_id"):
			path = f"%/{row.qbo_entity.lower()}/{row.qbo_id}"
			for log in frappe.get_all(
				"QuickBooks API Log",
				filters={"connection": connection, "entity": row.qbo_entity},
				or_filters=[["endpoint", "like", path], ["endpoint", "like", f"{path}?%"]],
				pluck="name",
				order_by="creation desc",
				limit=50,
			):
				if log not in found.get(row.name, []):
					found.setdefault(row.name, []).append(log)
	return found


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
