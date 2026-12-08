"""QBO budgets become ERPNext Budgets with the QBO monthly amounts (D28, P9-S01).

An ERPNext v16 Budget holds one account for one cost center and a range of fiscal years, with a
distribution row for each month. So a QBO budget gives one Budget for each account (and class).
Each month row has the QBO amount of that month. QBO uses a budget for reports only, so each
Budget warns and does not stop an expense that goes over it. A budget line for a customer or a
location has no place in an ERPNext Budget, so that budget goes to review.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.migrate.opening_base import log_fault

ENTITY = "Budget"
WARN = "Warn"
# QBO BudgetEntryType: (Budget distribution frequency, months in a period).
PERIODS = {"Monthly": ("Monthly", 1), "Quarterly": ("Quarterly", 3), "Annually": ("Yearly", 12)}


DONE = ("Synced", "In Review", "Excluded")


def run(ctx) -> list[str]:
	"""Make the Budget of each account of each QBO budget. Return the names of the new ones. A
	budget or an account that cannot post goes to review alone; a row that the user ignored
	(Excluded) stays as it is on a second run (round 1 of phase 9)."""
	made = []
	for budget in (ctx.data.get("extras") or {}).get("budgets") or []:
		if done(ctx, budget["Id"]):
			continue
		if not budget.get("Active", True) or budget.get("BudgetType") != "ProfitAndLoss":
			record_map.store(
				ctx.connection.name,
				ENTITY,
				budget,
				"Excluded",
				reason=_(
					"An ERPNext Budget holds income and expense accounts only, so a {0} budget stays in QuickBooks."
				).format(budget.get("BudgetType") or _("(no type)")),
			)
			continue
		try:
			check_budget(budget)
			years = fiscal_years(ctx, budget["StartDate"], budget["EndDate"])
		except frappe.ValidationError as e:
			to_review(ctx, budget["Id"], budget, e)
			continue
		for (account_id, class_id), months in group(budget).items():
			key = f"{budget['Id']}:{account_id}:{class_id or ''}"
			if done(ctx, key):
				continue
			frappe.db.savepoint("qbo_budget")
			try:
				name = make(ctx, budget, account_id, class_id, months, years)
			except Exception as e:
				# A fault of the app, not of the record, keeps its traceback (phase 10 review).
				log_fault(e)
				frappe.db.rollback(save_point="qbo_budget")
				to_review(ctx, key, budget, e)
				continue
			if name:
				record_map.store(
					ctx.connection.name,
					ENTITY,
					{"Id": key, "SyncToken": budget.get("SyncToken")},
					"Synced",
					"Budget",
					name,
				)
				made.append(name)
	return made


def done(ctx, key: str) -> bool:
	row = record_map.find(ctx.connection.name, ENTITY, key)
	return bool(row and row.status in DONE)


def to_review(ctx, key: str, budget: dict, error: Exception) -> None:
	summary = _(
		"The QuickBooks budget {0} could not post: {1} Make the Budget by hand, then ignore this item."
	).format(budget.get("Name"), failure_reason(error)[:300])
	send_to_review(ctx.connection.name, ENTITY, key, summary, 0, {"scope": "budget"})
	record_map.store(ctx.connection.name, ENTITY, {"Id": key}, "In Review", reason=summary[:500])
	counts = getattr(ctx, "counts", None)
	if counts is not None:
		counts["In Review"] = counts.get("In Review", 0) + 1


def check_budget(budget: dict) -> None:
	if (budget.get("BudgetEntryType") or "Monthly") not in PERIODS:
		# Once for the budget, not once for each account (round 3 of phase 9).
		frappe.throw(
			_("The budget entry type {0} has no ERPNext form.").format(budget.get("BudgetEntryType")),
			title=_("Budget Not Supported"),
		)
	if any(d.get("CustomerRef") or d.get("DepartmentRef") for d in budget.get("BudgetDetail") or []):
		frappe.throw(
			_("A line is for a customer or a location, and an ERPNext Budget has no such field."),
			title=_("Budget Not Supported"),
		)


def group(budget: dict) -> dict:
	"""{(account, class): {first day of the month: amount}}."""
	found = {}
	for detail in budget.get("BudgetDetail") or []:
		key = ((detail.get("AccountRef") or {}).get("value"), (detail.get("ClassRef") or {}).get("value"))
		month = str(get_first_day(detail["BudgetDate"]))
		months = found.setdefault(key, {})
		months[month] = months.get(month, 0) + flt(detail.get("Amount"))
	return found


def fiscal_years(ctx, start: str, end: str) -> tuple[str, str]:
	from erpnext.accounts.utils import get_fiscal_year

	first = get_fiscal_year(start, company=ctx.company, as_dict=True)
	last = get_fiscal_year(end, company=ctx.company, as_dict=True)
	if getdate(first.year_start_date) != getdate(start) or getdate(last.year_end_date) != getdate(end):
		frappe.throw(
			_("The budget dates {0} to {1} are not whole ERPNext fiscal years, so post it by hand.").format(
				start, end
			),
			title=_("Budget Not Supported"),
		)
	return first.name, last.name


def make(ctx, budget: dict, account_id: str, class_id: str | None, months: dict, years: tuple) -> str | None:
	total = flt(sum(months.values()), 2)
	if total <= 0:
		# An ERPNext Budget needs an amount over 0; a QBO line of 0 sets no limit.
		return None
	from quickbooks_integration.mappers.masters.account import ledger_for

	# QBO enters a budget by month, by quarter, or by year; the Budget keeps the same periods.
	# check_budget refused any other entry type.
	frequency, step = PERIODS[budget.get("BudgetEntryType") or "Monthly"]
	account = ledger_for(ctx.require("Account", account_id))
	cost_center = cost_center_of(ctx, class_id)
	doc = frappe.get_doc(
		{
			"doctype": "Budget",
			"company": ctx.company,
			"budget_against": "Cost Center",
			"cost_center": cost_center,
			"account": account,
			"from_fiscal_year": years[0],
			"to_fiscal_year": years[1],
			"budget_amount": total,
			"distribution_frequency": frequency,
			"distribute_equally": 0,
			"applicable_on_booking_actual_expenses": 1,
			"action_if_annual_budget_exceeded": WARN,
			"action_if_accumulated_monthly_budget_exceeded": WARN,
		}
	)
	doc.flags.ignore_permissions = True
	# The insert makes equal rows; the save after it keeps the QBO amount of each period.
	doc.insert()
	doc.set("budget_distribution", [])
	start, end = getdate(doc.budget_start_date), getdate(doc.budget_end_date)
	while start <= end:
		after = add_months(start, step)
		amount = flt(sum(v for k, v in months.items() if start <= getdate(k) < after), 2)
		doc.append(
			"budget_distribution",
			{
				"start_date": start,
				"end_date": min(get_last_day(add_months(start, step - 1)), end),
				"amount": amount,
				"percent": flt(amount * 100 / total, 6),
			},
		)
		start = after
	doc.save()
	doc.submit()
	return doc.name


def cost_center_of(ctx, class_id: str | None) -> str:
	"""D26: a QBO class is a Cost Center when the connection says so; else the company default."""
	if class_id and (ctx.connection.class_target or "Cost Center") == "Cost Center":
		return ctx.require("Class", class_id)
	if class_id:
		frappe.throw(
			_("The budget line is for a class, and the class target is not Cost Center."),
			title=_("Budget Not Supported"),
		)
	return ctx.cost_center
