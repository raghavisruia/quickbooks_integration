"""Fiscal years for the migration.

ERPNext posts a document only on a date inside an active Fiscal Year of the company. The
migration posts from the opening date to today, so before it starts, every date in that range
gets a fiscal year. A missing year is created for the company only, with the first month of the
QuickBooks fiscal year. A year that exists already, for the company or for every company, stays
as it is. A new year that would overlap one of those is cut short to fit (a short year).
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, add_months, add_years, getdate, today

MONTHS = (
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
)


def ensure_fiscal_years(connection) -> list[str]:
	"""Create the missing fiscal years from the opening date to today. Return their names."""
	if not connection.company or not connection.opening_date:
		return []
	first_month = start_month(connection)
	end = getdate(today())
	cursor = getdate(connection.opening_date)
	created = []
	while cursor <= end:
		year = covering_year(connection.company, cursor)
		if year:
			cursor = add_days(getdate(year.year_end_date), 1)
			continue
		start, finish = new_year_dates(connection.company, cursor, first_month)
		created.append(create_year(connection.company, start, finish))
		cursor = add_days(finish, 1)
	return created


def ensure_year_for(connection, date) -> str | None:
	"""Create the fiscal year that holds `date` when it is missing. Return its name, or None.

	An open invoice or bill keeps its own date, which can be years before the opening date
	(ensure_fiscal_years starts there), so each one needs this check before it posts."""
	if not connection.company or not date or covering_year(connection.company, date):
		return None
	start, finish = new_year_dates(connection.company, date, start_month(connection))
	return create_year(connection.company, start, finish)


def start_month(connection) -> int:
	"""The first month (1 to 12) of the QuickBooks fiscal year. January when QuickBooks gives none."""
	features = json.loads(connection.enabled_features or "{}")
	name = features.get("fiscal_year_start_month")
	return MONTHS.index(name) + 1 if name in MONTHS else 1


def covering_year(company: str, date):
	"""The active fiscal year of the company that holds the date, or None."""
	from erpnext.accounts.utils import get_fiscal_year

	return get_fiscal_year(date, company=company, as_dict=True, raise_on_missing=False) or None


def new_year_dates(company: str, date, first_month: int):
	"""The QuickBooks-aligned year that holds the date, cut where an existing year begins or ends."""
	date = getdate(date)
	start = getdate(f"{date.year}-{first_month:02d}-01")
	if start > date:
		start = getdate(add_years(start, -1))
	finish = getdate(add_days(add_months(start, 12), -1))
	for other in years_of(company):
		other_start, other_end = getdate(other.year_start_date), getdate(other.year_end_date)
		if other_end < date and other_end >= start:
			start = add_days(other_end, 1)
		if other_start > date and other_start <= finish:
			finish = add_days(other_start, -1)
	return getdate(start), getdate(finish)


def years_of(company: str) -> list:
	"""The active fiscal years that apply to the company: its own and those of every company."""
	from erpnext.accounts.utils import _get_fiscal_years

	return _get_fiscal_years(company)


def create_year(company: str, start, finish) -> str:
	"""Insert a fiscal year for the company. A year that is not twelve whole months is a short year."""
	full = getdate(add_days(add_months(start, 12), -1)) == getdate(finish)
	doc = frappe.get_doc(
		{
			"doctype": "Fiscal Year",
			"year": year_name(company, start, finish),
			"year_start_date": start,
			"year_end_date": finish,
			"is_short_year": 0 if full else 1,
			"companies": [{"company": company}],
		}
	)
	doc.insert(ignore_permissions=True)
	frappe.cache.delete_value("fiscal_years")
	return doc.name


def year_name(company: str, start, finish) -> str:
	"""2025 for a calendar year, 2025-2026 for another year. The company abbreviation when taken."""
	label = str(start.year) if start.year == finish.year else f"{start.year}-{finish.year}"
	if not frappe.db.exists("Fiscal Year", label):
		return label
	abbr = frappe.get_cached_value("Company", company, "abbr") or company
	named = f"{label} ({abbr})"
	if frappe.db.exists("Fiscal Year", named):
		frappe.throw(
			_("A fiscal year {0} exists already, so add the year from {1} to {2} for {3} by hand.").format(
				named, start, finish, company
			),
			title=_("Fiscal Year Exists"),
		)
	return named
