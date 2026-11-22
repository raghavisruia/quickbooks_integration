"""Opening ledger (SPEC 7.5 step 5, D7, D9, P4-S01, P4-S02).

The trial balance as of the opening date gives the balance of each account. Balance sheet
accounts go into one opening Journal Entry. Income and expense accounts hold the year to date
(the report starts at the fiscal year start), so they go into one ordinary Journal Entry dated
on the opening date: ERPNext refuses income and expense accounts in an opening entry. Earlier
years are in the QBO retained earnings line. The receivable, payable, and stock accounts are
left out, because the invoice, party, and stock steps post them. The employee balances that
the party step posts are left out of their accounts. Each entry balances against the
temporary opening account.
"""

import frappe

from quickbooks_migrate_sync.mappers.masters.account import ledger_for
from quickbooks_migrate_sync.migrate.opening_base import existing, money, submit_new

LEFT_OUT_TYPES = ("Receivable", "Payable", "Stock")


def ledger_lines(ctx) -> tuple[list[dict], list[dict]]:
	"""(balance sheet lines, income and expense lines) from the trial balance."""
	from quickbooks_migrate_sync.migrate.opening_parties import employee_balances

	# The party step posts the employee balances with the Employee party (D12).
	employee = {}
	for (_employee_id, account), amount in employee_balances(ctx).items():
		employee[account] = employee.get(account, 0) + amount
	balance_sheet, profit_loss = [], []
	for qbo_id, trial_balance in ctx.data["trial_balance"].items():
		account = ledger_for(ctx.require("Account", qbo_id))
		balance = money(trial_balance - employee.get(account, 0))
		if not balance:
			continue
		root_type, account_type = frappe.get_cached_value("Account", account, ["root_type", "account_type"])
		if account_type in LEFT_OUT_TYPES:
			continue
		if (frappe.get_cached_value("Account", account, "account_currency") or ctx.currency) != ctx.currency:
			foreign_balance(ctx, qbo_id, account, money(balance))
			continue
		line = {"account": account, "balance": money(balance)}
		(profit_loss if root_type in ("Income", "Expense") else balance_sheet).append(line)
	return balance_sheet, profit_loss


def foreign_balance(ctx, qbo_id: str, account: str, balance: float) -> None:
	"""An account in a second currency: the trial balance gives only the home amount, and an
	opening entry needs the amount in the account currency too. The balance goes to review on the
	account and on the temporary opening account, so R2 and R5 subtract it (D19, phase 10 review)."""
	from frappe import _

	from quickbooks_migrate_sync.engine.review import send_to_review

	summary = _(
		"The account {0} is in {1}, and the trial balance gives only the home amount {2}, so post its opening balance with the exchange rate by hand."
	).format(account, frappe.get_cached_value("Account", account, "account_currency"), balance)
	detail = {"accounts": {account: balance, ctx.temp_account: -balance}, "ledger_difference": 1}
	send_to_review(
		ctx.connection.name,
		"Account",
		f"foreign-balance-{qbo_id}",
		summary,
		balance,
		detail,
		"Unsupported Structure",
	)


def run(ctx) -> list[str]:
	"""Post the two entries. A second run finds them and posts nothing (P4-S12)."""
	balance_sheet, profit_loss = ledger_lines(ctx)
	made = []
	for key, lines, opening in (("opening-ledger", balance_sheet, "Yes"), ("opening-ytd", profit_loss, "No")):
		if not lines or existing("Journal Entry", ctx.connection.name, key):
			continue
		made.append(submit_new(entry(ctx, lines, opening), ctx.connection.name, key))
	return made


def entry(ctx, lines: list[dict], opening: str) -> dict:
	rows = [row(ctx, line["account"], line["balance"]) for line in lines]
	total = money(sum(line["balance"] for line in lines))
	if total:
		rows.append(row(ctx, ctx.temp_account, -total))
	return {
		"doctype": "Journal Entry",
		"voucher_type": "Opening Entry" if opening == "Yes" else "Journal Entry",
		"is_opening": opening,
		"company": ctx.company,
		"posting_date": ctx.opening_date,
		"user_remark": frappe._("QuickBooks opening balances as of {0}.").format(ctx.opening_date),
		"accounts": rows,
	}


def row(ctx, account: str, balance: float) -> dict:
	return {
		"account": account,
		"debit_in_account_currency": balance if balance > 0 else 0,
		"credit_in_account_currency": -balance if balance < 0 else 0,
		"cost_center": ctx.cost_center,
	}
