"""The data of the QuickBooks Sync page (SPEC 8, D16, D23, P6-S16, Phase 12).

The page reads the record map rows of a connection: the count of each status tab and group, one
page of rows with the filters applied on the server, and the alerts (paused, a failed check, the
call budget above 90 %). A bulk retry tries the failed rows again. The words of each row and the
export are in engine/monitor_rows.py.
"""

from urllib.parse import quote

import re

import frappe
from frappe import _
from frappe.utils import add_to_date, cint

from quickbooks_integration.engine.monitor_rows import clean_reason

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
	"transaction_date",
	"pending_operation",
	"modified",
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
	date_based_on: str | None = None,
) -> dict:
	"""The filters of the rows, on the server (P12-S08). `record_type` is a plain-word type of the page;
	`direction` is "to_qb" or "from_qb"; `tab` is a key of TABS. `date_based_on` says which date the
	From Date and To Date filter: the activity date (the default) or the transaction date."""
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
	if date_field(date_based_on) == "transaction_date":
		if from_date and to_date:
			filters["transaction_date"] = ("between", [from_date, to_date])
		elif from_date:
			filters["transaction_date"] = (">=", from_date)
		elif to_date:
			filters["transaction_date"] = ("<=", to_date)
	elif from_date and to_date:
		filters["last_synced"] = ("between", [from_date, f"{to_date} 23:59:59"])
	elif from_date:
		filters["last_synced"] = (">=", from_date)
	elif to_date:
		filters["last_synced"] = ("<=", f"{to_date} 23:59:59")
	return filters


# The dates of the Filter By select of the page: the activity date (when the app synced the record), or
# the date of the transaction.
DATE_FIELDS = ("last_synced", "transaction_date")


def date_field(date_based_on: str | None) -> str:
	return date_based_on if date_based_on in DATE_FIELDS else "last_synced"


def order_of(date_based_on: str | None = None) -> str:
	"""The rows come newest first by the date that the page filters by."""
	return f"{date_field(date_based_on)} desc, modified desc"


# The most document names that the Amount search sends to the row query.
AMOUNT_MATCHES = 1000
# The words of the Direction column, as the page shows them and as the export writes them.
# The words of the Activity column, and the older direction words, for the search box.
DIRECTION_LABELS = {
	"ERPNext": ("send to quickbooks", "→ qb", "to quickbooks"),
	"QuickBooks": ("copy to erpnext", "← qb", "from quickbooks"),
}


def parse_search(search) -> dict:
	"""The text of each search box of the table, by column. An old page sends one string: the
	text of the Document box."""
	if not search:
		return {}
	if isinstance(search, str):
		search = frappe.parse_json(search) if search.lstrip().startswith("{") else {"document": search}
	return {key: str(value).strip() for key, value in (search or {}).items() if str(value or "").strip()}


def search_of(search) -> tuple[list, list | None]:
	"""The filters of the search boxes of the table: AND filters, and the OR filters of the Document
	box (the ERPNext document or the QuickBooks ID). The boxes filter the table and the export, not
	the counts of the cards. A text that matches no value gives no row."""
	from quickbooks_integration.engine.monitor_types import AMOUNT_FIELDS, TYPE_LABELS

	terms = parse_search(search)
	filters, or_filters = [], None
	if text := terms.get("document"):
		or_filters = [["document_name", "like", f"%{text}%"], ["qbo_id", "like", f"%{text}%"]]
	if text := terms.get("last_synced"):
		# The page sends a full date as YYYY-MM-DD; a part of a date matches the stored text.
		if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
			filters.append(["last_synced", "between", [text, f"{text} 23:59:59"]])
		else:
			filters.append(["last_synced", "like", f"%{text}%"])
	if text := terms.get("transaction_date"):
		if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
			filters.append(["transaction_date", "=", text])
		else:
			filters.append(["transaction_date", "like", f"%{text}%"])
	if text := terms.get("type"):
		words = text.lower()
		from quickbooks_integration.engine.monitor_types import erpnext_type

		# The ERPNext DocType of the Record column, and the QuickBooks words of its tooltip.
		entities = [
			e
			for e, label in TYPE_LABELS.items()
			if words in _(label).lower() or words in e.lower() or words in _(erpnext_type(e) or "").lower()
		]
		filters.append(["qbo_entity", "in", entities or [""]])
	if text := terms.get("origin"):
		words = text.lower()
		origins = [o for o, labels in DIRECTION_LABELS.items() if any(words in w or words in _(w).lower() for w in labels)]
		filters.append(["origin", "in", origins or [""]])
	if text := terms.get("status"):
		words = text.lower()
		statuses = [s for s in STATUSES if words in s.lower() or words in _(s).lower()]
		# "Not sent" is a queued row whose job is gone.
		if words in _("Not sent").lower():
			statuses.append("Queued")
		filters.append(["status", "in", statuses or [""]])
	if text := terms.get("party"):
		filters.append(["document_name", "in", party_matches(text) or [""]])
	if text := terms.get("doc_status"):
		filters.append(["document_name", "in", doc_status_matches(text) or [""]])
	if text := terms.get("amount"):
		number = text.replace(",", "").lstrip("$€£ ")
		names = []
		for doctype, (field, _currency) in AMOUNT_FIELDS.items():
			names += frappe.get_all(doctype, filters={field: ("like", f"%{number}%")}, pluck="name", limit=AMOUNT_MATCHES)
		filters.append(["document_name", "in", names[:AMOUNT_MATCHES] or [""]])
	return filters, or_filters


def party_matches(text: str) -> list[str]:
	"""The documents whose party (customer, supplier, or employee) matches the text of the Party box,
	and the party records whose name matches it."""
	from quickbooks_integration.engine.monitor_rows import PARTY_DOCTYPES, PARTY_FIELDS
	from quickbooks_integration.engine.monitor_types import AMOUNT_FIELDS

	names = []
	for doctype in PARTY_DOCTYPES:
		names += frappe.get_all(doctype, filters={"name": ("like", f"%{text}%")}, pluck="name", limit=AMOUNT_MATCHES)
	for doctype in AMOUNT_FIELDS:
		meta = frappe.get_meta(doctype)
		field = next((f for f in PARTY_FIELDS if meta.has_field(f)), None)
		if field:
			names += frappe.get_all(doctype, filters={field: ("like", f"%{text}%")}, pluck="name", limit=AMOUNT_MATCHES)
	return names[:AMOUNT_MATCHES]


def doc_status_matches(text: str) -> list[str]:
	"""The documents whose state (Draft, Submitted, Cancelled) matches the text of the Transaction
	Status box."""
	from quickbooks_integration.engine.monitor_rows import DOC_STATES
	from quickbooks_integration.engine.monitor_types import TYPE_LABELS, erpnext_type

	words = text.lower()
	states = [state for state, word in DOC_STATES.items() if words in word.lower() or words in _(word).lower()]
	if not states:
		return []
	doctypes = {erpnext_type(entity) for entity in TYPE_LABELS} - {None}
	names = []
	for doctype in sorted(doctypes):
		if frappe.get_meta(doctype).is_submittable:
			names += frappe.get_all(doctype, filters={"docstatus": ("in", states)}, pluck="name", limit=AMOUNT_MATCHES)
	return names[:AMOUNT_MATCHES]


def as_list(conditions: dict) -> list:
	"""The filters of filters_of as a list, so a search can add a second filter on one field."""
	return [[field, *value] if isinstance(value, tuple) else [field, "=", value] for field, value in conditions.items()]


def count_of(conditions: list, or_filters: list | None) -> int:
	"""The count of the rows of the filters and of the search."""
	return frappe.get_all(
		"QuickBooks Record Map",
		filters=conditions,
		or_filters=or_filters,
		fields=[{"COUNT": "*", "as": "n"}],
	)[0].n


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
				"title": _("The last check of QuickBooks failed: {0}").format(
					clean_reason(last_run.error) or ""
				),
			}
		)
	from quickbooks_integration.engine.sync_health import expects_webhooks, sign_in_stopped, webhooks_late

	if stopped := sign_in_stopped(doc.name):
		# The sync stops until a new sign-in, so one alert says it, not one failed run each tick.
		if not any(a["key"] == "poll" for a in alerts):
			alerts.append({"key": "poll", "theme": "red", "reconnect": True, "title": stopped})
	if expects_webhooks(doc) and webhooks_late(doc.name):
		alerts.append(
			{
				"key": "webhooks",
				"theme": "yellow",
				"title": _(
					"QuickBooks webhooks missed some changes, so ERPNext checks QuickBooks every 15 minutes. Check the webhook setup of your Intuit app."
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
	connection: str,
	start: int = 0,
	page_length: int = PAGE_LENGTH,
	total: int | None = None,
	search: str | dict | None = None,
	**filters,
) -> dict:
	"""One page of rows, filtered and paged on the server. `total` comes from the grouped counts of the
	summary when the caller has them (round 2 of phase 12). A page past the end gives the last page,
	so a retry that empties the last page never shows an empty table under "Page 3 of 2"."""
	extra, or_filters = search_of(search)
	conditions = as_list(filters_of(connection, **filters)) + extra
	length = min(cint(page_length) or PAGE_LENGTH, 500)
	if total is None or extra or or_filters:
		total = count_of(conditions, or_filters)
	start = min(max(cint(start), 0), max(total - 1, 0) // length * length)
	data = frappe.get_all(
		"QuickBooks Record Map",
		filters=conditions,
		or_filters=or_filters,
		fields=FIELDS,
		order_by=order_of(filters.get("date_based_on")),
		start=start,
		page_length=length,
	)
	describe(data, frappe.get_doc("QuickBooks Connection", connection))
	return {"rows": data, "total": total, "start": start}


def describe(data: list, doc) -> None:
	"""The words, the amount, and the links of each row, for the page and for the export."""
	from quickbooks_integration.engine.monitor_rows import decorate
	from quickbooks_integration.engine.monitor_types import add_amounts, add_labels, record_type, type_label

	base = qbo_base(doc)
	add_amounts(data)
	add_labels(data)
	for row in data:
		row["qbo_url"] = qbo_url(base, row.qbo_entity, row.qbo_id)
		# The Record column says the ERPNext DocType; the QuickBooks words are its tooltip.
		row["type"] = record_type(row)
		row["qbo_type"] = type_label(row.qbo_entity)
		# The calls that brought the record: a CDC read carries no document, so the log link uses
		# the time around the last sync.
		if row.last_synced:
			row["log_from"] = str(add_to_date(row.last_synced, minutes=-60))
			row["log_to"] = str(add_to_date(row.last_synced, minutes=1))
	decorate(data, doc)


def retry(connection: str, names: list[str]) -> dict:
	"""Bulk retry: each failed row (and each queued push with no job) is read from QBO or sent again,
	under the sync lock of the connection, so a poll cannot post the same record at the same time.
	The open sync page of the user reads its rows again when the job ends."""
	from quickbooks_integration.engine.monitor_rows import notify, retryable
	from quickbooks_integration.engine.poll import release_after_commit
	from quickbooks_integration.engine.retry import retry_row

	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	# The retry runs as a job (the page and the form queue it), so it can wait for a poll.
	token = wait_for_lock(connection)
	if not token:
		# A poll holds the lock for long: record that the retry did not run, so the user sees it.
		message = (
			_("A retry of 1 record did not run: a sync job held the lock. Retry it again.")
			if len(names) == 1
			else _("A retry of {0} records did not run: a sync job held the lock. Retry them again.").format(
				len(names)
			)
		)
		frappe.get_doc("QuickBooks Connection", connection).add_comment("Comment", message)
		notify(connection, message)
		return {}
	try:
		doc = frappe.get_doc("QuickBooks Connection", connection)
		rows = frappe.get_all(
			"QuickBooks Record Map",
			filters={"name": ("in", retryable(connection, names))},
			fields=["name", "qbo_entity", "qbo_id", "origin", "pending_operation"],
		)
		return {row.name: retry_row(doc, row) for row in rows}
	finally:
		release_after_commit(connection, token)
		notify(connection)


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
