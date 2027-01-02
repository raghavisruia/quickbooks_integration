"""Site setup before the tests: the before_tests hook in hooks.py runs it.

ERPNext v16 has no before_tests hook, and the runner runs only the hooks of the app under test.
A new site (as in CI) has ERPNext but no setup: no company, no fiscal year, and no fixtures such
as the warehouse type Transit. So this hook completes the ERPNext setup once, as the setup wizard
does. A site that has a company keeps its setup.
"""

import frappe
from frappe.utils import getdate


def before_tests():
	frappe.clear_cache()
	if not frappe.db.a_row_exists("Company"):
		complete_setup()
	make_recorded_fiscal_years()
	frappe.db.commit()


def make_recorded_fiscal_years():
	# The recorded QuickBooks data are dated 2025 and 2026. The setup makes only the fiscal year of
	# today, so after 2026 nothing in the recordings can post without these years.
	for year in ("2025", "2026"):
		if not frappe.db.exists("Fiscal Year", {"year_start_date": f"{year}-01-01"}):
			frappe.get_doc(
				{"doctype": "Fiscal Year", "year": year, "year_start_date": f"{year}-01-01", "year_end_date": f"{year}-12-31"}
			).insert()


def complete_setup():
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

	year = getdate().year
	setup_complete(
		{
			"currency": "USD",
			"full_name": "Test User",
			"company_name": "QBCI Test Co",
			"timezone": "America/New_York",
			"company_abbr": "QBCI",
			"industry": "Services",
			"country": "United States",
			"fy_start_date": f"{year}-01-01",
			"fy_end_date": f"{year}-12-31",
			"language": "english",
			"company_tagline": "Testing",
			"email": "test@example.com",
			"password": "test",
			"chart_of_accounts": "Standard",
		}
	)
