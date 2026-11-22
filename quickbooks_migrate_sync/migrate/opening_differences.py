"""Differences inside QBO that the app reports and does not post (D14, D19, phase 8).

QBO can hold a balance that no report row of the import carries: a stock ledger that differs from
the inventory report (GB, AU, CA sandboxes), or a receivable balance with no customer row in the
aged report (AU sandbox). The gap comes from QBO data only (the trial balance less the report
rows), so a part that the app itself posts wrong still shows in R2 (round 1 of phase 8). A review
item holds the gap on the account and on the temporary opening account; R2 and R5 subtract it, and
the user posts it by hand.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from quickbooks_migrate_sync.engine.review import send_to_review
from quickbooks_migrate_sync.migrate.opening_base import money

ENTITY = "Account"


def key_of(qbo_id: str) -> str:
	return f"ledger-difference-{qbo_id}"


def report(ctx, qbo_id: str, account: str, gap: float, tolerance: float, summary: str) -> None:
	"""Open (or update) the item of this account, or close it when the gap is within the tolerance."""
	gap = money(gap)
	if abs(gap) <= max(flt(tolerance), 0.005):
		close_own(ctx, qbo_id)
		return
	if closed_with(ctx, qbo_id, gap):
		# The user closed the item of this gap already (posted by hand): a second run keeps it
		# closed, and an open item of another amount closes (phase 8 follow-up 4).
		close_own(ctx, qbo_id)
		return
	detail = {"accounts": {account: gap, ctx.temp_account: -gap}, "ledger_difference": 1}
	text = _("{0} QuickBooks has {1} more on {2} than its report rows.").format(summary, gap, account)
	send_to_review(ctx.connection.name, ENTITY, key_of(qbo_id), text, gap, detail, "Total Mismatch")


def closed_with(ctx, qbo_id: str, gap: float) -> bool:
	return bool(
		frappe.db.exists(
			"QuickBooks Review Item",
			{
				"connection": ctx.connection.name,
				"qbo_entity": ENTITY,
				"qbo_id": key_of(qbo_id),
				"status": ("in", ("Resolved", "Ignored")),
				"qbo_total": gap,
			},
		)
	)


def close_own(ctx, qbo_id: str) -> None:
	for name in frappe.get_all(
		"QuickBooks Review Item",
		filters={
			"connection": ctx.connection.name,
			"qbo_entity": ENTITY,
			"qbo_id": key_of(qbo_id),
			"status": "Open",
		},
		pluck="name",
	):
		frappe.db.set_value(
			"QuickBooks Review Item",
			name,
			{
				"status": "Resolved",
				"reason": _("A later run found no difference."),
				"resolved_on": now_datetime(),
				# The amount 0 marks an item that the app closed: the same gap later opens a new
				# item (closed_with counts only the items that the user closed, round 3 of phase 8).
				"qbo_total": 0,
			},
		)


def accounts_of_type(ctx, account_type: str) -> list[tuple[str, str]]:
	"""(QBO id, ERPNext ledger account) of each trial balance account of this type."""
	from quickbooks_migrate_sync.mappers.masters.account import ledger_for

	found = []
	for qbo_id in ctx.data.get("trial_balance") or {}:
		account = ctx.mapped("Account", qbo_id)
		account = account and ledger_for(account)
		if account and frappe.get_cached_value("Account", account, "account_type") == account_type:
			found.append((qbo_id, account))
	return found


def row_currency(ctx, row: dict, kind: str) -> str:
	"""The currency of an aged row: its own column, else its QBO record, else the home currency."""
	if row.get("currency"):
		return row["currency"]
	records = {r["Id"]: r for r in ctx.data.get(kind) or []}
	record = records.get(row.get("type_id")) or {}
	return (record.get("CurrencyRef") or {}).get("value") or ctx.currency


def report_party_accounts(ctx) -> None:
	"""A receivable or payable balance that no aged row holds. QBO keeps one A/R and one A/P
	account for each currency, so the rows of a currency belong to the account of that currency."""
	from quickbooks_migrate_sync.migrate.opening_parties import employee_balances

	employees = {}
	for (_employee, account), amount in employee_balances(ctx).items():
		employees[account] = employees.get(account, 0) + amount
	for account_type, side, kind, sign in (
		("Receivable", "receivable", "invoices", 1),
		("Payable", "payable", "bills", -1),
	):
		by_currency = {}
		for qbo_id, account in accounts_of_type(ctx, account_type):
			currency = frappe.get_cached_value("Account", account, "account_currency") or ctx.currency
			by_currency.setdefault(currency, []).append((qbo_id, account))
		for currency, accounts in by_currency.items():
			if len(accounts) != 1:
				# Two accounts of one type and currency: the rows cannot be divided, so R2 shows any gap.
				for qbo_id, _account in accounts:
					close_own(ctx, qbo_id)
				continue
			qbo_id, account = accounts[0]
			rows = sum(
				flt(r["open_balance"])
				for r in ctx.data.get(side) or []
				if row_currency(ctx, r, kind) == currency
			)
			gap = flt(ctx.data["trial_balance"][qbo_id]) - sign * rows - employees.get(account, 0)
			report(
				ctx,
				qbo_id,
				account,
				gap,
				0,
				_("No open customer or supplier row holds a part of this balance."),
			)


def report_stock_accounts(ctx) -> None:
	"""D14: the inventory report and the QBO stock ledger disagree by more than the tolerance."""
	accounts = accounts_of_type(ctx, "Stock")
	if len(accounts) != 1:
		for qbo_id, _account in accounts:
			close_own(ctx, qbo_id)
		return
	qbo_id, account = accounts[0]
	report_total = sum(flt(value) for _qty, value in (ctx.data.get("inventory") or {}).values())
	gap = flt(ctx.data["trial_balance"][qbo_id]) - report_total
	report(
		ctx,
		qbo_id,
		account,
		gap,
		ctx.connection.stock_value_tolerance,
		_("The QuickBooks inventory report and the QuickBooks ledger disagree, so check the stock value."),
	)
