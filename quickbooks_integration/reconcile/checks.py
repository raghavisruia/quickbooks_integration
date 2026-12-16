"""Checks R2 to R6 as of the opening date (SPEC 10). Each returns rows and PASS or FAIL.

Each row has the QBO value, the ERPNext value, the amount in review, and the difference that
is not explained: QBO value - amount in review - ERPNext value. All values are in the company
currency, as the QBO home amounts are. The stock and cost of goods sold accounts use the
tolerance from D14.
"""

import frappe
from erpnext.accounts.party import get_party_account
from erpnext.accounts.utils import get_balance_on
from erpnext.stock.utils import get_stock_balance
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, flt

from quickbooks_integration.engine.review import open_amounts
from quickbooks_integration.mappers.masters.account import ledger_for
from quickbooks_integration.migrate.opening_base import unmapped_party_key

TOLERANCE_TYPES = ("Stock", "Cost of Goods Sold")
PARTY_SIDES = (("receivable", "Customer", "Customer", 1), ("payable", "Vendor", "Supplier", -1))


def history(ctx) -> bool:
	"""True for the checks as of today, which also subtract the history items in review."""
	return bool(ctx.data.get("today"))


def result(check: str, rows: list[dict]) -> dict:
	return {"check": check, "result": "PASS" if all(r["ok"] for r in rows) else "FAIL", "rows": rows}


def row(
	label: str, qbo: float, erpnext: float, tolerance: float = 0.0, in_review: float = 0.0, **extra
) -> dict:
	difference = flt(qbo - in_review - erpnext, 2)
	return {
		"label": label,
		"qbo": flt(qbo, 2),
		"erpnext": flt(erpnext, 2),
		"in_review": flt(in_review, 2),
		"difference": difference,
		"ok": abs(difference) <= tolerance,
		**extra,
	}


def ledger(ctx) -> dict:
	"""R2: each QBO trial balance account, less the amount in review, equals its ERPNext balance.
	A migrated account with an ERPNext balance and no trial balance row also shows.

	QuickBooks closes each fiscal year into retained earnings. ERPNext keeps the earlier years in
	the income and expense accounts until a Period Closing Voucher closes them. So the check reads
	the income and expense accounts from the start of the fiscal year, as the QBO trial balance
	does, and adds the profit of the earlier years to the retained earnings row."""
	rows, seen = [], set()
	tolerance = flt(ctx.connection.stock_value_tolerance)
	review = review_by_account(ctx)
	year_start = year_start_of(ctx)
	for qbo_id, balance in ctx.data["trial_balance"].items():
		mapped = ctx.mapped("Account", qbo_id)
		# A QBO parent's own balance is on the ledger child of its group.
		account = ledger_for(mapped, create=False) if mapped else None
		seen.add(account)
		label = account or mapped or _("QuickBooks account {0} (not migrated)").format(qbo_id)
		rows.append(account_row(ctx, label, account, balance, tolerance, review, year_start))
	for account in migrated_accounts(ctx):
		if account not in seen and account != ctx.temp_account:
			erpnext_row = account_row(ctx, account, account, 0, tolerance, review, year_start)
			if erpnext_row["erpnext"] or erpnext_row["in_review"]:
				rows.append(erpnext_row)
	add_earlier_profit(rows, earlier_profit(ctx, year_start))
	return result("R2", rows)


def account_row(
	ctx, label: str, account, qbo: float, tolerance: float, review: dict, year_start: str | None = None
) -> dict:
	erpnext = balance_of(ctx, account, year_start) if account else 0
	account_type = frappe.get_cached_value("Account", account, "account_type") if account else None
	allowed = tolerance if account_type in TOLERANCE_TYPES else 0
	return row(label, qbo, erpnext, allowed, review.get(account, 0), account=account)


def balance_of(ctx, account: str, year_start: str | None = None) -> float:
	"""The balance on the check date. An income or expense account counts from the year start."""
	balance = get_balance_on(account, ctx.opening_date, company=ctx.company, in_account_currency=False)
	if year_start and frappe.get_cached_value("Account", account, "report_type") == "Profit and Loss":
		balance -= get_balance_on(
			account, add_days(year_start, -1), company=ctx.company, in_account_currency=False
		)
	return balance


def year_start_of(ctx) -> str | None:
	"""The start of the fiscal year of the check date: the start of the QBO trial balance."""
	from erpnext.accounts.utils import get_fiscal_year

	if ctx.data.get("year_start") and not history(ctx):
		return str(ctx.data["year_start"])
	year = get_fiscal_year(ctx.opening_date, company=ctx.company, as_dict=True, raise_on_missing=False)
	return str(year.year_start_date) if year else None


def earlier_profit(ctx, year_start: str | None) -> float:
	"""The net of every income and expense entry before the year start (debit positive). A Period
	Closing Voucher moves it to an equity account, so a closed year adds nothing here."""
	if not year_start:
		return 0.0
	gle = frappe.qb.DocType("GL Entry")
	account = frappe.qb.DocType("Account")
	total = (
		frappe.qb.from_(gle)
		.join(account)
		.on(account.name == gle.account)
		.select(Sum(gle.debit) - Sum(gle.credit))
		.where(
			(gle.company == ctx.company)
			& (gle.is_cancelled == 0)
			& (gle.posting_date < year_start)
			& (account.report_type == "Profit and Loss")
		)
		.run()
	)
	return flt(total[0][0] if total else 0, 2)


def add_earlier_profit(rows: list[dict], profit: float) -> None:
	"""Add the profit of earlier years to the ERPNext value of the retained earnings row: the
	equity account named Retained Earnings, or else the one equity row that it explains."""
	if not profit:
		return
	equity = [
		r
		for r in rows
		if r.get("account") and frappe.get_cached_value("Account", r["account"], "root_type") == "Equity"
	]
	named = [
		r
		for r in equity
		if "retained earnings"
		in (frappe.get_cached_value("Account", r["account"], "account_name") or "").lower()
	]
	explained = [r for r in equity if abs(r["difference"] - profit) < 0.005]
	target = named[0] if len(named) == 1 else explained[0] if len(explained) == 1 else None
	if not target:
		return
	# An equity account has no tolerance (TOLERANCE_TYPES).
	target["erpnext"] = flt(target["erpnext"] + profit, 2)
	target["difference"] = flt(target["qbo"] - target["in_review"] - target["erpnext"], 2)
	target["ok"] = not target["difference"]
	target["earlier_profit"] = flt(profit, 2)


def migrated_accounts(ctx) -> list[str]:
	"""The ledger account of each QBO account that the masters step mapped."""
	names = frappe.get_all(
		"QuickBooks Record Map",
		filters={"connection": ctx.connection.name, "qbo_entity": "Account", "status": "Synced"},
		pluck="document_name",
	)
	return [account for account in (ledger_for(name, create=False) for name in names) if account]


def review_by_account(ctx) -> dict:
	"""The amount in review on each account: the account of the item, or the party's account."""
	totals = {}
	for item in open_amounts(ctx.connection.name, history(ctx)):
		# A history item gives the amount on each account it posts to (engine/review_amounts.py).
		if item.get("accounts"):
			for account, amount in item["accounts"].items():
				totals[account] = totals.get(account, 0) + flt(amount)
			continue
		account = item.get("account")
		if not account and item.get("party") and item.get("party_type") in ("Customer", "Supplier"):
			account = get_party_account(item["party_type"], item["party"], ctx.company)
		if account:
			totals[account] = totals.get(account, 0) + flt(item.get("amount"))
	return totals


def parties(ctx) -> dict:
	"""R3: each customer's and supplier's open balance on the opening date in the QBO aged reports,
	less the amount in review, equals its ERPNext balance."""
	expected = {}
	for side, entity, party_type, sign in PARTY_SIDES:
		for aging_row in ctx.data[side]:
			add(
				expected,
				ctx,
				entity,
				party_type,
				aging_row.get("party_id"),
				sign * flt(aging_row["open_balance"]),
			)
	review = {}
	for item in open_amounts(ctx.connection.name, history(ctx)):
		party = item.get("party") or item.get("party_label")
		if party and item.get("party_type") in ("Customer", "Supplier"):
			key = (item["party_type"], party)
			review[key] = review.get(key, 0) + flt(item.get("amount"))
	rows = []
	for (party_type, party), amount in expected.items():
		# A party that is not migrated has a label, not an ERPNext name, and no balance.
		erpnext = (
			get_balance_on(
				party_type=party_type,
				party=party,
				company=ctx.company,
				date=ctx.opening_date,
				in_account_currency=False,
			)
			if frappe.db.exists(party_type, party)
			else 0
		)
		rows.append(
			row(
				_("{0}: {1}").format(_(party_type), party),
				amount,
				erpnext,
				in_review=review.get((party_type, party), 0),
			)
		)
	return result("R3", rows)


def add(expected: dict, ctx, entity: str, party_type: str, qbo_id: str | None, amount) -> None:
	party = ctx.mapped(entity, qbo_id)
	if entity == "Customer" and party and frappe.db.exists("Project", party):
		party = frappe.db.get_value("Project", party, "customer")
	key = (party_type, party or unmapped_party_key(entity, qbo_id))
	expected[key] = expected.get(key, 0) + flt(amount)


def stock_in_review(ctx) -> dict:
	"""QBO item id to the quantity and value in review: an opening stock row (`qbo_item`), or the
	stock lines of a history transaction in review (`items`)."""
	review = {}
	for item in open_amounts(ctx.connection.name, history(ctx)):
		lines = item.get("items") or ([item] if item.get("qbo_item") else [])
		for line in lines:
			total = review.setdefault(line["qbo_item"], {"qty": 0, "amount": 0})
			total["qty"] += flt(line.get("qty"))
			total["amount"] += flt(line.get("amount"))
	return review


def stock(ctx) -> dict:
	"""R4: each stock item's quantity is equal and its value is within the tolerance (D14). Two QBO
	items that share one ERPNext item (path 2) compare as one row, as the stock step posts them."""
	from quickbooks_integration.migrate.opening_stock import warehouse

	tolerance = flt(ctx.connection.stock_value_tolerance)
	review = stock_in_review(ctx)
	totals = {}
	for qbo_id, (qty, value) in ctx.data["inventory"].items():
		item = ctx.mapped("Item", qbo_id)
		in_review = review.get(qbo_id) or {}
		total = totals.setdefault(
			item or _("QuickBooks item {0}").format(qbo_id),
			{"item": item, "qty": 0, "value": 0, "review_qty": 0, "review_value": 0},
		)
		total["qty"] += qty
		total["value"] += value
		total["review_qty"] += flt(in_review.get("qty"))
		total["review_value"] += flt(in_review.get("amount"))
	rows = []
	for label, total in totals.items():
		balance = (
			get_stock_balance(
				total["item"], warehouse(ctx), ctx.opening_date, "23:59:59", with_valuation_rate=True
			)
			if total["item"]
			else (0, 0)
		)
		erp_qty, erp_rate = flt(balance[0]), flt(balance[1])
		rows.append(
			row(_("{0}: quantity").format(label), total["qty"], erp_qty, in_review=total["review_qty"])
		)
		rows.append(
			row(
				_("{0}: value").format(label),
				total["value"],
				erp_qty * erp_rate,
				tolerance,
				total["review_value"],
			)
		)
	return result("R4", rows)


def opening_account(ctx) -> dict:
	"""R5: the temporary opening account has a zero balance after all steps."""
	balance = get_balance_on(ctx.temp_account, ctx.opening_date, company=ctx.company)
	# A party amount in review never posted, so its other side is missing here.
	in_review = 0
	for item in open_amounts(ctx.connection.name):
		if item.get("accounts"):
			# An item with amounts on each account (the stock ledger difference, phase 8).
			in_review += flt(item["accounts"].get(ctx.temp_account))
		else:
			in_review -= flt(item.get("amount"))
	# The stock value may differ from the trial balance within the tolerance (D14). That
	# difference stays in the temporary opening account.
	tolerance = flt(ctx.connection.stock_value_tolerance)
	return result("R5", [row(ctx.temp_account, 0, balance, tolerance, in_review)])


def idempotency(ctx) -> dict:
	"""R6: a second full run of the opening steps creates 0 documents. The run happens inside a
	savepoint that is always rolled back, so the check changes nothing."""
	from quickbooks_integration.migrate.opening import run_opening

	frappe.db.savepoint("qbo_r6")
	try:
		created = sum(run.records_created for run in run_opening(ctx.connection, ctx.data))
	finally:
		frappe.db.rollback(save_point="qbo_r6")
	return result("R6", [row(_("Documents that a second run creates"), 0, created)])
