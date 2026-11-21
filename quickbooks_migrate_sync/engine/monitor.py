"""The data of the Sync Monitor page (SPEC 8, D16, D23, P6-S16).

The page reads the record map rows of a connection: a count for each status tab, one page of rows
with the filters applied on the server, an Excel export of the filtered rows, the call budget,
and the alerts (the budget, an old cursor). A bulk retry tries the failed rows again.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint

STATUSES = ("Queued", "Synced", "Failed", "In Review", "Conflict", "Excluded")
FIELDS = [
	"name",
	"qbo_entity",
	"qbo_id",
	"document_type",
	"document_name",
	"origin",
	"status",
	"reason",
	"retryable",
	"retry_count",
	"last_synced",
]
PAGE_LENGTH = 50


def filters_of(
	connection: str,
	status: str | None = None,
	entity: str | None = None,
	origin: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
) -> dict:
	filters = {"connection": connection}
	if status and status != "All":
		filters["status"] = status
	if entity:
		filters["qbo_entity"] = entity
	if origin:
		filters["origin"] = origin
	if from_date and to_date:
		filters["last_synced"] = ("between", [from_date, f"{to_date} 23:59:59"])
	elif from_date:
		filters["last_synced"] = (">=", from_date)
	elif to_date:
		filters["last_synced"] = ("<=", f"{to_date} 23:59:59")
	return filters


def summary(connection: str, **filters) -> dict:
	"""The count of each tab under the same filters, the budget, and the alerts."""
	from quickbooks_migrate_sync.api.budget import get_budget_state
	from quickbooks_migrate_sync.engine.poll import SLOW_DOWN, STOP

	base = {k: v for k, v in filters.items() if k != "status"}
	counts = {"All": frappe.db.count("QuickBooks Record Map", filters_of(connection, **base))}
	for status in STATUSES:
		counts[status] = frappe.db.count(
			"QuickBooks Record Map", filters_of(connection, status=status, **base)
		)
	doc = frappe.get_doc("QuickBooks Connection", connection)
	budget = get_budget_state(doc)
	alerts = []
	if budget["budget"] and budget["ratio"] >= STOP:
		alerts.append(
			{
				"theme": "red",
				"title": _(
					"The monthly call budget is used up, so polling stops until next month or a larger budget."
				),
			}
		)
	elif budget["budget"] and budget["ratio"] >= SLOW_DOWN:
		alerts.append(
			{
				"theme": "yellow",
				"title": _("90% of the monthly call budget is used, so the poll interval doubles."),
			}
		)
	last_run = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection, "run_type": ("in", ("CDC Poll", "Full Pass"))},
		["detail", "status", "error", "ended_at"],
		order_by="creation desc",
		as_dict=True,
	)
	if last_run:
		for warning in frappe.parse_json(last_run.detail or "{}").get("warnings") or []:
			alerts.append({"theme": "yellow", "title": warning})
		if last_run.status == "Failed":
			alerts.append({"theme": "red", "title": _("The last poll stopped: {0}").format(last_run.error)})
	return {
		"counts": counts,
		"budget": budget,
		"alerts": alerts,
		"mode": doc.mode,
		"paused": cint(doc.paused),
		"last_poll": doc.last_successful_poll,
		"qbo_base": qbo_base(doc),
	}


def rows(connection: str, start: int = 0, page_length: int = PAGE_LENGTH, **filters) -> dict:
	"""One page of rows, filtered and paged on the server."""
	conditions = filters_of(connection, **filters)
	base = qbo_base(frappe.get_doc("QuickBooks Connection", connection))
	data = frappe.get_all(
		"QuickBooks Record Map",
		filters=conditions,
		fields=FIELDS,
		order_by="last_synced desc, modified desc",
		start=cint(start),
		page_length=min(cint(page_length) or PAGE_LENGTH, 500),
	)
	for row in data:
		row["qbo_url"] = qbo_url(base, row.qbo_entity, row.qbo_id)
		# The calls that brought the record: a CDC read carries no document, so the log link uses
		# the time around the last sync.
		if row.last_synced:
			row["log_from"] = str(add_to_date(row.last_synced, minutes=-60))
			row["log_to"] = str(add_to_date(row.last_synced, minutes=1))
	return {"rows": data, "total": frappe.db.count("QuickBooks Record Map", conditions)}


def export(connection: str, **filters) -> bytes:
	"""The filtered rows as an Excel file."""
	from frappe.utils.xlsxutils import make_xlsx

	data = frappe.get_all(
		"QuickBooks Record Map",
		filters=filters_of(connection, **filters),
		fields=FIELDS,
		order_by="last_synced desc",
	)
	header = [
		_("Record Map"),
		_("QuickBooks Entity"),
		_("QuickBooks ID"),
		_("Document Type"),
		_("Document"),
		_("Origin"),
		_("Status"),
		_("Reason"),
		_("Retryable"),
		_("Retry Count"),
		_("Last Synced"),
	]
	table = [header] + [[row.get(field) for field in FIELDS] for row in data]
	return make_xlsx(table, _("QuickBooks Sync")).getvalue()


def retry(connection: str, names: list[str], wait: bool = True) -> dict:
	"""Bulk retry of failed transactions: each row is read from QBO and mapped again, under the sync
	lock of the connection, so a poll cannot post the same record at the same time."""
	from quickbooks_migrate_sync.engine.poll import release_after_commit, take_sync_lock
	from quickbooks_migrate_sync.engine.retry import retry_row

	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	# A web request (the form badge) waits a few seconds at most; the bulk job waits for a poll.
	token = wait_for_lock(connection) if wait else wait_for_lock(connection, tries=3, pause=2)
	if not token:
		# A poll holds the lock for long: record that the retry did not run, so the user sees it.
		frappe.get_doc("QuickBooks Connection", connection).add_comment(
			"Comment",
			_("A bulk retry of {0} records did not run: a sync job held the lock. Retry them again.").format(
				len(names)
			),
		)
		return {}
	try:
		doc = frappe.get_doc("QuickBooks Connection", connection)
		rows = frappe.get_all(
			"QuickBooks Record Map",
			filters={"name": ("in", names), "connection": connection, "status": "Failed"},
			fields=["name", "qbo_entity", "qbo_id", "origin", "pending_operation"],
		)
		return {row.name: retry_row(doc, row) for row in rows}
	finally:
		release_after_commit(connection, token)


# The page of each entity in the QBO web app. A list entity opens its list.
QBO_PAGES = {
	"Invoice": "invoice",
	"SalesReceipt": "salesreceipt",
	"CreditMemo": "creditmemo",
	"RefundReceipt": "refundreceipt",
	"Payment": "recvpayment",
	"Estimate": "estimate",
	"Bill": "bill",
	"VendorCredit": "vendorcredit",
	"BillPayment": "billpayment",
	"Purchase": "expense",
	"PurchaseOrder": "purchaseorder",
	"JournalEntry": "journal",
	"Deposit": "deposit",
	"Transfer": "transfer",
	"CreditCardPayment": "creditcardpayment",
	"InventoryAdjustment": "inventoryadjustment",
}
PARTY_PAGES = {"Customer": "customerdetail", "Vendor": "vendordetail", "Employee": "employeedetail"}
LIST_PAGES = {"Account": "chartofaccounts", "Item": "items", "TaxCode": "salestax", "TaxRate": "salestax"}


def qbo_url(base: str, entity: str, qbo_id: str) -> str:
	if entity in QBO_PAGES:
		return f"{base}/{QBO_PAGES[entity]}?txnId={qbo_id}"
	if entity in PARTY_PAGES:
		return f"{base}/{PARTY_PAGES[entity]}?nameId={qbo_id}"
	return f"{base}/{LIST_PAGES.get(entity, 'homepage')}"


def wait_for_lock(connection: str, tries: int = 20, pause: int = 15) -> str | None:
	"""A bulk job can wait for a running poll: up to 5 minutes. A poll can hold the lock longer; then
	the job records that it did not run, and the user starts it again."""
	import time

	from quickbooks_migrate_sync.engine.poll import take_sync_lock

	for _n in range(tries):
		token = take_sync_lock(connection)
		if token:
			return token
		time.sleep(pause)
	return None


def qbo_base(connection) -> str:
	"""The QBO web app, for the links of the rows."""
	return (
		"https://app.sandbox.qbo.intuit.com/app"
		if connection.environment == "Sandbox"
		else "https://app.qbo.intuit.com/app"
	)
