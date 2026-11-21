"""The Company step of the wizard (D37, P2-S04)."""

import re

import frappe
from frappe import _

from quickbooks_migrate_sync.setup.connection_rules import migration_started

PATH_NEW = "New Company"
PATH_EXISTING = "Existing Company"


def set_company(
	connection,
	path: str,
	company: str | None = None,
	company_name: str | None = None,
	abbr: str | None = None,
) -> dict:
	"""Path 1 creates a Company from the QBO profile. Path 2 links an existing one. Safe to run again."""
	if path not in (PATH_NEW, PATH_EXISTING):
		frappe.throw(_("The company path must be New Company or Existing Company."), title=_("Invalid Path"))
	if not connection.home_currency:
		frappe.throw(
			_("Read the QuickBooks company first, so the currency is known."), title=_("Profile Missing")
		)
	if path == PATH_EXISTING or (connection.company and connection.company_path == PATH_NEW):
		# Path 2 reads a company. A second run of path 1 reuses the company it created.
		check_company_permission("read")
	else:
		check_company_permission("create")
	if path == PATH_EXISTING:
		name = select_existing_company(connection, company)
	else:
		name = create_company_from_profile(connection, company_name, abbr)
	other = frappe.db.get_value("QuickBooks Connection", {"company": name, "name": ("!=", connection.name)})
	if other:
		frappe.throw(
			_("{0} is linked to connection {1}, so select another company or remove that link.").format(
				name, other
			),
			title=_("Company Already Linked"),
		)
	values = {"company": name, "company_path": path}
	if connection.company and connection.company != name:
		values.update(company_change_values(connection))
	connection.db_set(values)
	return {"company": name, "path": path}


def check_company_permission(ptype: str) -> None:
	"""One titled sentence before the work starts, not Frappe's untitled refusal in the middle."""
	if not frappe.has_permission("Company", ptype):
		frappe.throw(
			_(
				"This step needs the {0} permission on Company, so ask a System Manager for that access."
			).format(_(ptype)),
			frappe.PermissionError,
			title=_("Company Permission Missing"),
		)


def company_change_values(connection) -> dict:
	"""A new company clears the defaults and the tax templates of the old one.

	After the migration starts, the company is fixed, because documents exist in it.
	"""
	if migration_started(connection):
		frappe.throw(
			_("The migration into {0} has started, so the company cannot change now.").format(
				connection.company
			),
			title=_("Company Fixed"),
		)
	for name in frappe.get_all("QuickBooks Tax Map", filters={"connection": connection.name}, pluck="name"):
		frappe.db.set_value(
			"QuickBooks Tax Map",
			name,
			{
				"sales_template": None,
				"purchase_template": None,
				"item_tax_template": None,
				"tax_account": None,
				"status": "Needs Mapping",
			},
		)
	return {"temporary_opening_account": None, "default_warehouse": None}


def select_existing_company(connection, company: str | None) -> str:
	# One message for a missing company and a company the user cannot read, so the
	# message does not show which company names exist.
	if (
		not company
		or not frappe.db.exists("Company", company)
		or not frappe.has_permission("Company", "read", doc=company)
	):
		frappe.throw(
			_("No company {0} is available to you, so select another company for path 2.").format(
				company or ""
			),
			title=_("Company Not Available"),
		)
	currency = frappe.db.get_value("Company", company, "default_currency")
	if currency != connection.home_currency:
		frappe.throw(
			_("{0} uses {1} and QuickBooks uses {2}, so select a company with the same currency.").format(
				company, currency, connection.home_currency
			),
			title=_("Currency Differs"),
		)
	return company


def create_company_from_profile(connection, company_name: str | None = None, abbr: str | None = None) -> str:
	"""Create the Company with the QBO name, country, and currency, or reuse one with that name."""
	name = (company_name or connection.qbo_company_name or "").strip()
	if not name:
		frappe.throw(
			_("Read the QuickBooks company first, so the company name is known."), title=_("Profile Missing")
		)
	if frappe.db.exists("Company", name):
		# A second run reuses the company that this connection created. Any other company with
		# that name may hold live data, so it goes through path 2 and its match step.
		if connection.company == name and connection.company_path == PATH_NEW:
			return name
		frappe.throw(
			_("A company {0} exists already, so select it on path 2 or enter another name.").format(name),
			title=_("Company Exists"),
		)
	doc = frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": name,
			"abbr": (abbr or make_abbr(name)).upper(),
			"default_currency": connection.home_currency,
			"country": country_name(connection.country),
			"create_chart_of_accounts_based_on": "Standard Template",
			"chart_of_accounts": "Standard",
		}
	)
	doc.insert()
	return doc.name


def make_abbr(name: str) -> str:
	words = re.findall(r"[A-Za-z0-9]+", name)
	abbr = "".join(w[0] for w in words)[:5] or "QBO"
	base, count = abbr, 1
	while frappe.db.exists("Company", {"abbr": abbr}):
		count += 1
		abbr = f"{base}{count}"
	return abbr


def country_name(code: str | None) -> str:
	"""ERPNext links a Country by name. QBO gives the ISO code."""
	if not code:
		frappe.throw(
			_("The QuickBooks company has no country, so read the profile again."), title=_("Country Missing")
		)
	name = frappe.db.get_value("Country", {"code": code.lower()}, "name")
	if not name:
		frappe.throw(
			_("No country has the code {0}, so select the company by hand.").format(code),
			title=_("Unknown Country"),
		)
	return name
