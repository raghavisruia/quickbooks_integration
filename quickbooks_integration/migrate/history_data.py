"""The QBO data of the history import (SPEC 7.5 step 10, D6). The recorder reads the same.

Each transaction entity of D27 is read by `TxnDate` after the opening date. InventoryAdjustment
has no query (SPEC 5.4), so CDC reads it; CDC looks back 30 days at most, so an older
adjustment is a readiness item. For the checks as of today the data also has the trial balance,
the aged reports, and the inventory valuation as of that day.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from quickbooks_integration.api.query import BODY_KEYS, query_where, select_where
from quickbooks_integration.api.reports import aging_detail, inventory_valuation, trial_balance

# The import order of SPEC 5.5: documents first, then payments by date, then deposits. Purchases
# come before sales, so stock exists before an invoice takes it.
HISTORY_ENTITIES = (
	"Estimate",
	"PurchaseOrder",
	"Bill",
	"VendorCredit",
	"Purchase",
	# Before the sales of the same day: a fix of the pre-check adds stock on the first day below
	# zero, and the pre-check counts stock in before stock out on one day (sandbox mock, S2).
	"InventoryAdjustment",
	"Invoice",
	"SalesReceipt",
	"CreditMemo",
	"RefundReceipt",
	"JournalEntry",
	"Payment",
	"BillPayment",
	"Transfer",
	"CreditCardPayment",
	"Deposit",
)
CDC_ENTITIES = ("InventoryAdjustment",)
CDC_DAYS = 29


def read_history(client, opening_date: str, today: str, year_start: str) -> dict:
	from quickbooks_integration.api.batch import query_many
	from quickbooks_integration.migrate.history_ledger import read_entries

	# Up to today: a record dated later comes in through the sync (phase 6). The queries go in
	# batch requests (P10-S01).
	where = f"TxnDate > '{opening_date}' and TxnDate <= '{today}'"
	found = query_many(
		client,
		{
			entity: (
				BODY_KEYS.get(entity, entity),
				lambda start, entity=entity: select_where(entity, where, start),
			)
			for entity in HISTORY_ENTITIES
			if entity not in CDC_ENTITIES
		},
	)
	records = {}
	for entity in HISTORY_ENTITIES:
		records[entity] = (
			read_by_cdc(client, entity, opening_date, today) if entity in CDC_ENTITIES else found[entity]
		)
	return {
		"opening_date": opening_date,
		"today": today,
		"warnings": cdc_warnings(opening_date, today),
		"records": records,
		"trial_balance": trial_balance(client, year_start, today),
		"inventory": inventory_valuation(client, today),
		"receivable": aging_detail(client, "AgedReceivableDetail", today),
		"payable": aging_detail(client, "AgedPayableDetail", today),
		# The entries that no API record carries (migrate/history_ledger.py, phase 8).
		"ledger_entries": read_entries(client, opening_date, today),
		"item_starts": item_starts(client, opening_date, today),
	}


def item_starts(client, opening_date: str, today: str) -> dict[str, list[list]]:
	"""QBO item name to the starts of its stock in the history days: [date, qty, cost]. No API
	record carries a start, so its quantity comes from the InventoryValuationDetail report
	(sandbox mock, S3)."""
	from quickbooks_integration.migrate.opening_layers import read_detail_between

	starts: dict[str, list[list]] = {}
	try:
		detail = read_detail_between(client, str(add_days(opening_date, 1)), today)
	except Exception:
		# Without the report a start goes to review, as before: the move must not stop here.
		frappe.log_error(title=_("QuickBooks item starts not read"))
		return starts
	for name, rows in detail.items():
		for row in rows:
			if row.get("Num") == "START" and flt(row.get("Qty")) > 0:
				starts.setdefault(name, []).append(
					[row.get("Date"), flt(row.get("Qty")), flt(row.get("Inventory Cost"))]
				)
	return starts


def read_by_cdc(client, entity: str, opening_date: str, today: str) -> list[dict]:
	since = max(getdate(opening_date), getdate(add_days(today, -CDC_DAYS)))
	response = client.cdc([entity], f"{since}T00:00:00")
	rows = []
	for block in response.get("CDCResponse") or []:
		for query in block.get("QueryResponse") or []:
			rows += query.get(BODY_KEYS.get(entity, entity)) or []
	return [
		r for r in rows if r.get("status") != "Deleted" and opening_date < (r.get("TxnDate") or "") <= today
	]


def cdc_warnings(opening_date: str, today: str) -> list[str]:
	"""CDC looks back 29 days, so the inventory adjustments before that are not imported."""
	first_read = add_days(today, -CDC_DAYS)
	if getdate(opening_date) >= getdate(first_read):
		return []
	return [
		_(
			"QuickBooks returns inventory adjustments of the last {0} days only, so an adjustment from {1} to {2} is not imported. Enter it by hand."
		).format(CDC_DAYS, add_days(opening_date, 1), add_days(first_read, -1))
	]


def add_future(client, changes: dict, after: str) -> tuple[dict, list[str]]:
	"""Round 2 of phase 6 (D6): the migration read up to a day (or, with no history, up to the opening
	date), and CDC returns a record only when it changes. So the first poll after the migration also
	reads each transaction dated after that day, with no upper date. InventoryAdjustment has no
	query, so CDC reads it from 29 days back (the look-back); the warnings name what CDC cannot
	reach."""
	from frappe.utils import today

	from quickbooks_integration.api.cdc import dedupe

	merged = {entity: list(rows) for entity, rows in changes.items()}
	for entity in HISTORY_ENTITIES:
		if entity in CDC_ENTITIES:
			merged.setdefault(entity, []).extend(adjustments_after(client, entity, after, today()))
		else:
			merged.setdefault(entity, []).extend(query_where(client, entity, f"TxnDate > '{after}'"))
	# CDC selects by change date, so the warning names the change date (phase 6 follow-up 2). A
	# company with no inventory tracking has no adjustments.
	warnings = []
	if tracks_inventory(client):
		warnings.append(
			_(
				"An inventory adjustment dated after {0} that QuickBooks last changed more than {1} days ago is not read. Check those adjustments by hand."
			).format(after, CDC_DAYS)
		)
	return dedupe(merged), warnings


def tracks_inventory(client) -> bool:
	"""The QBO company tracks the quantity on hand, from the profile that the setup stored."""
	connection = getattr(client, "connection", None)
	if not connection:
		return True
	features = frappe.db.get_value("QuickBooks Connection", connection.name, "enabled_features")
	return bool(frappe.parse_json(features or "{}").get("inventory"))


def adjustments_after(client, entity: str, after: str, today: str) -> list[dict]:
	"""The records of a CDC-only entity changed in the look-back and dated after `after`, also dated
	after today."""
	response = client.cdc([entity], f"{add_days(today, -CDC_DAYS)}T00:00:00")
	rows = []
	for block in response.get("CDCResponse") or []:
		for query in block.get("QueryResponse") or []:
			rows += query.get(BODY_KEYS.get(entity, entity)) or []
	return [r for r in rows if r.get("status") != "Deleted" and (r.get("TxnDate") or "") > after]
