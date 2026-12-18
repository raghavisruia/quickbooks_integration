"""Ledger entries of the history days that no QBO API record carries (D6, D19, phase 8).

A sales tax payment, a tax adjustment, and the start of an item's stock exist in the QBO general
ledger and in no entity that the API reads (recorded in the CA sandbox). The history import reads
them from the GeneralLedger report (SPEC 5.5), one month at a time. The start of an item whose
stock does not move again in the history days becomes a Stock Reconciliation on its date against
the account that QBO posts it to. Each other entry goes to review with its amount on each account,
so check R2 shows it as an amount in review and the user posts it by hand.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, getdate

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.migrate.opening_base import log_fault

ENTITY = "LedgerEntry"
GL_ONLY = ("Sales Tax Payment", "Tax Payment", "Tax Adjustment", "Inventory Starting Value")
# QBO keeps inventory adjustments only for US companies (SPEC 6.2): elsewhere an "Inventory
# Adjust" line is the start of an item's stock.
NON_US_GL_ONLY = ("Inventory Adjust",)
ITEM_STARTS = ("Inventory Starting Value", "Inventory Adjust")
START_MEMO = "Opening inventory for "


def months(opening_date: str, today: str) -> list[tuple[str, str]]:
	"""SPEC 5.5: one report for each month of the history days."""
	start, end, found = getdate(add_days(opening_date, 1)), getdate(today), []
	while start <= end:
		found.append((str(start), str(min(get_last_day(start), end))))
		start = get_first_day(add_months(start, 1))
	return found


def read_entries(client, opening_date: str, today: str) -> list[dict]:
	from quickbooks_integration.regions.base import qbo_is_us

	us = qbo_is_us(client.connection)
	types = GL_ONLY + (() if us else NON_US_GL_ONLY)
	# A US company has an API record for each inventory adjustment, except the start of an item
	# added with a quantity inside the history days (sandbox mock, S3).
	starts = NON_US_GL_ONLY if us else ()
	entries = []
	for start, end in months(opening_date, today):
		body = client.report("GeneralLedger", {"start_date": start, "end_date": end})
		columns = [c.get("ColTitle") for c in (body.get("Columns") or {}).get("Column") or []]
		collect((body.get("Rows") or {}), None, columns, types, entries, starts)
	return entries


def collect(
	rows: dict, account: str | None, columns: list[str], types: tuple, entries: list, starts: tuple = ()
) -> None:
	for row in rows.get("Row") or []:
		header = (row.get("Header") or {}).get("ColData")
		inner = account
		if header:
			inner = header[0].get("id") or account
		if row.get("Rows"):
			collect(row["Rows"], inner, columns, types, entries, starts)
		data = row.get("ColData")
		if not data or row.get("type") != "Data" or len(data) != len(columns):
			continue
		cells = dict(zip(columns, data, strict=True))
		kind = cells.get("Transaction Type") or {}
		memo = (cells.get("Memo/Description") or {}).get("value") or ""
		start = kind.get("value") in starts and memo.startswith(START_MEMO)
		if (kind.get("value") not in types and not start) or not flt(
			(cells.get("Amount") or {}).get("value")
		):
			continue
		entries.append(
			{
				"account": inner,
				"date": (cells.get("Date") or {}).get("value"),
				"type": kind.get("value"),
				"txn_id": kind.get("id"),
				"memo": memo,
				"amount": flt((cells.get("Amount") or {}).get("value")),
			}
		)


def run(ctx, starts_only: bool = False) -> int:
	"""Post or report each ledger-only entry of the history days. Return the count. With
	`starts_only`, only the starts of item stock: they run before the records, so a sale finds its
	stock (sandbox mock, S3)."""
	history = ctx.data.get("history") or {}
	groups = {}
	for entry in history.get("ledger_entries") or []:
		if starts_only and not (entry["type"] in ITEM_STARTS and entry["memo"].startswith(START_MEMO)):
			continue
		# An entry with no transaction id keeps its own group (round 1 of phase 8).
		txn = entry["txn_id"] or f"{entry['memo']}-{entry['amount']}"
		groups.setdefault(f"{entry['type']}-{txn}-{entry['date']}", []).append(entry)
	for key, entries in groups.items():
		row = record_map.find(ctx.connection.name, ENTITY, key)
		if row and row.status in record_map.DONE_STATUSES:
			continue
		frappe.db.savepoint("qbo_ledger_entry")
		try:
			post_group(ctx, key, entries, history)
		except Exception as e:
			# A fault of the app, not of the record, keeps its traceback (phase 10 review).
			log_fault(e)
			# One entry that fails must not stop the import: it goes to review (D19).
			frappe.db.rollback(save_point="qbo_ledger_entry")
			to_review(ctx, key, entries, debits(ctx, entries), str(e)[:200])
	return len(groups)


def post_group(ctx, key: str, entries: list[dict], history: dict) -> None:
	accounts = debits(ctx, entries)
	name = item_start(ctx, entries, accounts, history) if entries[0]["type"] in ITEM_STARTS else None
	if name:
		# The Stock Reconciliation has its own row (submit_new); this row marks the entry as done.
		record_map.store(ctx.connection.name, ENTITY, {"Id": key}, "Synced", reason=name)
		return
	to_review(ctx, key, entries, accounts)


def to_review(ctx, key: str, entries: list[dict], accounts: dict, error: str | None = None) -> None:
	summary = _(
		"QuickBooks has a {0} of {1} that no API record carries, so post it in ERPNext by hand."
	).format(_(entries[0]["type"]), entries[0]["date"])
	if error:
		summary = _("{0} The app could not post it: {1}").format(summary, error)
	total = sum(a for a in accounts.values() if a > 0)
	detail = {"scope": "history", "accounts": accounts, "date": entries[0]["date"]}
	send_to_review(ctx.connection.name, ENTITY, key, summary, total, detail, "Unsupported Structure")
	record_map.store(ctx.connection.name, ENTITY, {"Id": key}, "In Review", reason=summary[:500])


def debits(ctx, entries: list[dict]) -> dict:
	"""The GeneralLedger gives each amount with the natural sign of its account: a debit is
	positive for an asset or an expense, and negative for a liability, equity, or income."""
	accounts = {}
	for entry in entries:
		from quickbooks_integration.mappers.masters.account import ledger_for

		account = ctx.mapped("Account", entry["account"])
		account = account and ledger_for(account)
		if not account:
			continue
		root = frappe.get_cached_value("Account", account, "root_type")
		debit = entry["amount"] if root in ("Asset", "Expense") else -entry["amount"]
		accounts[account] = round(accounts.get(account, 0) + debit, 2)
	return {account: amount for account, amount in accounts.items() if amount}


def item_start(ctx, entries: list[dict], accounts: dict, history: dict) -> str | None:
	"""The start of an item's stock: a Stock Reconciliation on its date, when the item does not
	move again in the history days, so its quantity is today's quantity in the QBO report."""
	memo = next((e["memo"] for e in entries if e["memo"].startswith(START_MEMO)), "")
	item = (
		frappe.db.get_value("Item", {"item_name": memo[len(START_MEMO) :], "is_stock_item": 1})
		if memo
		else None
	)
	qbo_id = item and frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": ctx.connection.name, "qbo_entity": "Item", "document_name": item},
		"qbo_id",
	)
	stock = [a for a in accounts if frappe.get_cached_value("Account", a, "account_type") == "Stock"]
	other = [a for a in accounts if a not in stock]
	if not qbo_id or len(stock) != 1 or len(other) != 1:
		return None
	from quickbooks_integration.migrate.opening_base import submit_new
	from quickbooks_integration.migrate.opening_stock import warehouse

	quantity, _value = (history.get("inventory") or {}).get(qbo_id) or (0, 0)
	if quantity <= 0 or moves(history, qbo_id) or other_stock_entries(ctx, entries, stock[0], history):
		# Today's quantity is not the start (round 2 of phase 8): the start quantity of the
		# valuation report goes in as a receipt instead (sandbox mock, S3).
		receipt = start_receipt(ctx, entries, item, memo[len(START_MEMO) :], stock[0], other[0], accounts)
		return receipt and submit_new(receipt, ctx.connection.name, f"item-start-{qbo_id}")

	doc = {
		"doctype": "Stock Reconciliation",
		"purpose": "Stock Reconciliation",
		"company": ctx.company,
		"set_posting_time": 1,
		"posting_date": entries[0]["date"],
		"posting_time": "00:00:01",
		"expense_account": other[0],
		"cost_center": ctx.cost_center,
		"items": [
			{
				"item_code": item,
				"warehouse": warehouse(ctx),
				"qty": quantity,
				"valuation_rate": accounts[stock[0]] / quantity,
			}
		],
	}
	return submit_new(doc, ctx.connection.name, f"item-start-{qbo_id}")


def start_receipt(ctx, entries, item, qbo_name, stock_account, other_account, accounts) -> dict | None:
	"""A Material Receipt of the start quantity, at the start of its day, from the start row of
	the InventoryValuationDetail report with the same date and value."""
	from quickbooks_integration.migrate.opening_stock import warehouse

	history = ctx.data.get("history") or {}
	value = accounts[stock_account]
	start = next(
		(
			s
			for s in (history.get("item_starts") or {}).get(qbo_name) or []
			if s[0] == entries[0]["date"] and abs(flt(s[2]) - value) < 0.01
		),
		None,
	)
	if not start or flt(start[1]) <= 0:
		return None
	return {
		"doctype": "Stock Entry",
		"stock_entry_type": "Material Receipt",
		"purpose": "Material Receipt",
		"company": ctx.company,
		"set_posting_time": 1,
		"posting_date": entries[0]["date"],
		"posting_time": "00:00:01",
		"items": [
			{
				"item_code": item,
				"t_warehouse": warehouse(ctx),
				"qty": flt(start[1]),
				"basic_rate": value / flt(start[1]),
				"expense_account": other_account,
				"cost_center": ctx.cost_center,
			}
		],
	}


def other_stock_entries(ctx, entries: list[dict], account: str, history: dict) -> bool:
	"""Another ledger-only entry of the history days on the same stock account."""
	from quickbooks_integration.mappers.masters.account import ledger_for

	own = {id(e) for e in entries}
	item = next((e["memo"] for e in entries if e["memo"].startswith(START_MEMO)), "")
	for entry in history.get("ledger_entries") or []:
		if id(entry) in own:
			continue
		# The start of another item does not change this item's quantity (round 3 of phase 8).
		if entry["type"] in ITEM_STARTS and entry["memo"].startswith(START_MEMO) and entry["memo"] != item:
			continue
		mapped = ctx.mapped("Account", entry["account"])
		if mapped and ledger_for(mapped) == account:
			return True
	return False


def moves(history: dict, qbo_id: str) -> bool:
	"""An imported record of the history days has a line of the item."""
	for records in (history.get("records") or {}).values():
		for record in records:
			for line in record.get("Line") or []:
				detail = line.get(line.get("DetailType") or "") or {}
				if (detail.get("ItemRef") or {}).get("value") == str(qbo_id):
					return True
	return False
