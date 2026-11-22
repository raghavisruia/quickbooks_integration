"""The data of the QuickBooks Sync page (SPEC 8, D16, D23, P6-S16, Phase 12).

The page reads the record map rows of a connection: the count of each status tab and group, one
page of rows with the filters applied on the server, an Excel export of the filtered rows, and
the alerts (paused, a failed check, the call budget above 90 %). A bulk retry tries the failed
rows again.
"""

import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import add_to_date, cint

STATUSES = ("Queued", "Synced", "Failed", "In Review", "Conflict", "Excluded")
# The tabs of the page (Phase 12, W8). A conflict needs the user's decision, as a review item does.
TABS = {
	"failed": ("Failed",),
	"in_review": ("In Review", "Conflict"),
	"queued": ("Queued",),
	"synced": ("Synced",),
	"excluded": ("Excluded",),
}
# The groups of the stat cards: All; Needs you; In progress; Done.
GROUPS = {"needs_you": ("failed", "in_review"), "in_progress": ("queued",), "done": ("synced", "excluded")}
DIRECTIONS = {"to_qb": "ERPNext", "from_qb": "QuickBooks"}
PAGE_LENGTHS = (20, 50, 100)
BUDGET_ALERT = 0.9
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
PAGE_LENGTH = PAGE_LENGTHS[0]


def filters_of(
	connection: str,
	status: str | None = None,
	entity: str | None = None,
	origin: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	tab: str | None = None,
	record_type: str | None = None,
	direction: str | None = None,
) -> dict:
	"""The filters of the rows, on the server (P12-S08). `record_type` is a plain-word type of the page;
	`direction` is "to_qb" or "from_qb"; `tab` is a key of TABS."""
	from quickbooks_integration.engine.monitor_types import entities_of

	filters = {"connection": connection}
	if status and status != "All":
		filters["status"] = status
	if tab in TABS:
		filters["status"] = ("in", TABS[tab])
	if entity:
		filters["qbo_entity"] = entity
	elif record_type:
		filters["qbo_entity"] = ("in", entities_of(record_type) or [""])
	if origin:
		filters["origin"] = origin
	elif direction in DIRECTIONS:
		filters["origin"] = DIRECTIONS[direction]
	if from_date and to_date:
		filters["last_synced"] = ("between", [from_date, f"{to_date} 23:59:59"])
	elif from_date:
		filters["last_synced"] = (">=", from_date)
	elif to_date:
		filters["last_synced"] = ("<=", f"{to_date} 23:59:59")
	return filters


def summary(connection: str, **filters) -> dict:
	"""The count of each tab under the same filters, the budget, and the alerts."""
	from quickbooks_integration.api.budget import get_budget_state

	base = {k: v for k, v in filters.items() if k not in ("status", "tab")}
	# One grouped query for every status, not one COUNT for each (round 1 of phase 12).
	grouped = frappe.get_all(
		"QuickBooks Record Map",
		filters=filters_of(connection, **base),
		fields=["status", {"COUNT": "*", "as": "n"}],
		group_by="status",
	)
	by_status = {row.status: row.n for row in grouped}
	counts = {"All": sum(by_status.values()), **{status: by_status.get(status, 0) for status in STATUSES}}
	# The tab counts and the four groups of the stat cards (P12-S06).
	tabs = {"all": counts["All"], **{key: sum(counts[s] for s in TABS[key]) for key in TABS}}
	groups = {"all": tabs["all"], **{group: sum(tabs[key] for key in keys) for group, keys in GROUPS.items()}}
	doc = frappe.get_doc("QuickBooks Connection", connection)
	budget = get_budget_state(doc)
	return {
		"counts": counts,
		"tabs": tabs,
		"groups": groups,
		"budget": budget,
		"alerts": alerts_of(doc, budget),
		"mode": doc.mode,
		"paused": cint(doc.paused),
		"last_poll": doc.last_successful_poll,
		"qbo_base": qbo_base(doc),
	}


def alerts_of(doc, budget: dict) -> list[dict]:
	"""An alert shows only when sync is paused, when the last poll failed, or when the call budget
	is above 90 % (P12-S10)."""
	alerts = []
	if cint(doc.paused):
		alerts.append({"key": "paused", "theme": "yellow", "title": _("Sync is paused.")})
	last_run = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": doc.name, "run_type": ("in", ("CDC Poll", "Full Pass"))},
		["status", "error"],
		order_by="creation desc",
		as_dict=True,
	)
	if last_run and last_run.status == "Failed":
		alerts.append(
			{
				"key": "poll",
				"theme": "red",
				# A refused token needs a new sign-in: the alert offers Reconnect (W8).
				# The state row holds the live status; the connection row keeps a copy (round 4).
				"reconnect": (
					frappe.db.get_value("QuickBooks Connection State", doc.name, "status") or doc.status
				)
				== "Reconnect Needed"
				or "QuickBooksAuthError" in (last_run.error or ""),
				# The stored error starts with its class name, which is not for the user.
				"title": _("The last check of QuickBooks failed: {0}").format(
					re.sub(r"^\w+(Error|Exception): ", "", last_run.error or "")
				),
			}
		)
	if budget["budget"] and budget["ratio"] > BUDGET_ALERT:
		alerts.append(
			{
				"key": "budget",
				"theme": "yellow",
				"title": _(
					"You used {0}% of this month's QuickBooks limit. ERPNext now checks QuickBooks less often."
				).format(min(100, int(budget["ratio"] * 100))),
			}
		)
	return alerts


def rows(
	connection: str, start: int = 0, page_length: int = PAGE_LENGTH, total: int | None = None, **filters
) -> dict:
	"""One page of rows, filtered and paged on the server. `total` comes from the grouped counts of the
	summary when the caller has them (round 2 of phase 12)."""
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
	from quickbooks_integration.engine.monitor_types import add_amounts, add_labels, type_label

	add_amounts(data)
	add_labels(data)
	for row in data:
		row["qbo_url"] = qbo_url(base, row.qbo_entity, row.qbo_id)
		row["type"] = type_label(row.qbo_entity)
		# The calls that brought the record: a CDC read carries no document, so the log link uses
		# the time around the last sync.
		if row.last_synced:
			row["log_from"] = str(add_to_date(row.last_synced, minutes=-60))
			row["log_to"] = str(add_to_date(row.last_synced, minutes=1))
	if total is None:
		total = frappe.db.count("QuickBooks Record Map", conditions)
	return {"rows": data, "total": total}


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


def retry(connection: str, names: list[str]) -> dict:
	"""Bulk retry of failed transactions: each row is read from QBO and mapped again, under the sync
	lock of the connection, so a poll cannot post the same record at the same time."""
	from quickbooks_integration.engine.poll import release_after_commit, take_sync_lock
	from quickbooks_integration.engine.retry import retry_row

	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	# The retry runs as a job (the page and the form queue it), so it can wait for a poll.
	token = wait_for_lock(connection)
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
		return f"{base}/{QBO_PAGES[entity]}?txnId={quote(str(qbo_id))}"
	if entity in PARTY_PAGES:
		return f"{base}/{PARTY_PAGES[entity]}?nameId={quote(str(qbo_id))}"
	return f"{base}/{LIST_PAGES.get(entity, 'homepage')}"


def wait_for_lock(connection: str, tries: int = 20, pause: int = 15) -> str | None:
	"""A bulk job can wait for a running poll: up to 5 minutes. A poll can hold the lock longer; then
	the job records that it did not run, and the user starts it again."""
	import time

	from quickbooks_integration.engine.poll import take_sync_lock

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
