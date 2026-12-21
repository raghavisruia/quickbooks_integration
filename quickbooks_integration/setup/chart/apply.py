"""What the applied chart review does (design of 20 Dec 2026, OI-19).

The account mapper (mappers/masters/account.py) asks this module where an account goes, whether it
is left out, and which number it gets. When ERPNext already holds the accounts (a run again, or after
the move), `apply_job` moves them to the groups of the plan, and a Journal Entry moves the entries of
an account that shares its number with another one to that account (then the account is turned off).
"""

import frappe
from frappe import _

from quickbooks_integration.setup.chart.effects import (
	default_accounts,
	left_out,
	merge_target,
	unused_turned_off,
)
from quickbooks_integration.setup.chart.groups import ChartGroups
from quickbooks_integration.setup.chart.plan import QBO_PREFIX, numbers_of, placement, read_plan


def plan_of(ctx) -> dict | None:
	"""The applied plan of the connection, read once for a run. None before the user applied it."""
	if "chart_plan" not in ctx._cache:
		applied = ctx.connection.get("chart_applied_on") or frappe.db.get_value(
			"QuickBooks Connection", ctx.connection.name, "chart_applied_on"
		)
		plan = read_plan(ctx.connection) if applied else None
		if plan is not None and not plan["qbo"]:
			plan["qbo"] = []
		ctx._cache["chart_plan"] = plan
		ctx._cache["chart_groups"] = ChartGroups(ctx.company) if plan else None
	return ctx._cache["chart_plan"]


def group_for(ctx, record: dict) -> str | None:
	"""The ERPNext group of a top-level account, or of an account that the user moved. None: the mapper
	keeps its own rule (the QuickBooks parent, or the root group)."""
	plan = plan_of(ctx)
	if not plan:
		return None
	moved = plan["moves"].get(QBO_PREFIX + record["Id"])
	if record.get("SubAccount") and not moved:
		return None
	row = {
		"Id": record["Id"],
		"AccountType": record.get("AccountType"),
		"AccountSubType": record.get("AccountSubType"),
		"Classification": record.get("Classification"),
	}
	group_id = moved or placement(row, plan, ctx._cache["chart_groups"])
	return resolve(ctx, plan, group_id)


def resolve(ctx, plan: dict, group_id: str | None) -> str | None:
	if not group_id:
		return None
	if group_id.startswith(QBO_PREFIX):
		return ctx.require("Account", group_id[len(QBO_PREFIX) :])
	return ctx._cache["chart_groups"].make(group_id, plan["groups"])


def is_left_out(ctx, record: dict) -> bool:
	plan = plan_of(ctx)
	return bool(plan) and record["Id"] in left_out(plan)


def merged_into(ctx, record: dict) -> str | None:
	plan = plan_of(ctx)
	return merge_target(plan, record["Id"]) if plan else None


def number_for(ctx, record: dict) -> str | None:
	plan = plan_of(ctx)
	return numbers_of(plan).get(record["Id"]) if plan else None


def default_for(ctx, account_type: str) -> str | None:
	"""The QuickBooks Id of the account that the user chose as the company default of this type."""
	plan = plan_of(ctx)
	return default_accounts(plan).get(account_type) if plan else None


# ------------------------------------------------------------ applying


def has_accounts(connection) -> bool:
	return bool(
		frappe.db.exists(
			"QuickBooks Record Map",
			{"connection": connection.name, "qbo_entity": "Account", "document_name": ("is", "set")},
		)
	)


def apply_now(connection, plan: dict) -> None:
	"""The part that works before the accounts exist: turn off the unused standard accounts."""
	for name in unused_turned_off(plan):
		if frappe.db.exists("Account", name):
			frappe.db.set_value("Account", name, "disabled", 1)


def apply_job(connection_name: str) -> None:
	"""Move the accounts that ERPNext already holds to the groups of the plan."""
	from quickbooks_integration.engine.mapper import MapperContext

	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	plan = read_plan(connection)
	apply_now(connection, plan)
	ctx = MapperContext.for_connection(connection)
	ctx._cache["chart_plan"] = plan
	ctx._cache["chart_groups"] = ChartGroups(connection.company)
	numbers = numbers_of(plan)
	for record in plan["qbo"]:
		name = ctx.lookup("Account", record["Id"])
		if not name:
			continue
		values = {}
		main = merge_target(plan, record["Id"])
		if main and move_entries(ctx, name, ctx.lookup("Account", main)):
			values["disabled"] = 1
		if record["Id"] in left_out(plan):
			values["disabled"] = 1
		parent = group_for(ctx, record)
		if parent and parent != name:
			values["parent_account"] = parent
		if numbers.get(record["Id"]):
			values["account_number"] = numbers[record["Id"]]
		if values:
			doc = frappe.get_doc("Account", name)
			doc.update(values)
			doc.flags.ignore_permissions = True
			doc.save()
	set_defaults(ctx, plan)


def move_entries(ctx, source: str, target: str | None) -> bool:
	"""A Journal Entry moves the balance of one account to another. True when the source has no balance
	left (so it can be turned off). An account of customers or suppliers needs a party on each row, so
	its balance stays for the user."""
	from frappe.utils import flt, nowdate

	if not target or source == target:
		return False
	rows = frappe.get_all(
		"GL Entry",
		filters={"account": source, "is_cancelled": 0},
		fields=[{"SUM": "debit", "as": "dr"}, {"SUM": "credit", "as": "cr"}],
	)
	balance = flt(rows[0].dr) - flt(rows[0].cr) if rows else 0
	if not balance:
		return True
	kinds = frappe.get_all("Account", filters={"name": ("in", [source, target])}, pluck="account_type")
	if {"Receivable", "Payable"} & set(kinds):
		return False
	side = "credit_in_account_currency" if balance > 0 else "debit_in_account_currency"
	other = "debit_in_account_currency" if balance > 0 else "credit_in_account_currency"
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": ctx.company,
			"posting_date": nowdate(),
			"user_remark": _("The review of the chart of accounts: one account number on two accounts."),
			"accounts": [
				{"account": source, side: abs(balance)},
				{"account": target, other: abs(balance)},
			],
		}
	)
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	return True


def set_defaults(ctx, plan: dict) -> None:
	fields = {
		"Accounts Receivable": "default_receivable_account",
		"Accounts Payable": "default_payable_account",
	}
	updates = {}
	for kind, qbo_id in default_accounts(plan).items():
		name = ctx.lookup("Account", qbo_id)
		if name and kind in fields:
			updates[fields[kind]] = name
	if updates:
		frappe.db.set_value("Company", ctx.company, updates)


def not_made_reason() -> str:
	return _("Left out in the review of the chart of accounts.")
