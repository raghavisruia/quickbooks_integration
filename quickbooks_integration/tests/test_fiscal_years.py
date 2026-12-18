"""The migration adds the missing fiscal years from the opening date to today, for the company only.

The years are in the 1990s, so no fiscal year of the site covers them.
"""

import json
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup import fiscal_years

COMPANY = "QMS Fiscal Co"


class TestFiscalYears(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("Company", COMPANY):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": COMPANY,
					"abbr": "QMSF",
					"default_currency": "USD",
					"country": "Canada",
				}
			).insert()

	def setUp(self):
		super().setUp()
		# The class transaction keeps rows between test methods, so each test starts clean.
		for name in frappe.get_all("Fiscal Year Company", filters={"company": COMPANY}, pluck="parent"):
			frappe.delete_doc("Fiscal Year", name, force=True)
		frappe.cache.delete_value("fiscal_years")

	def connection(self, opening: str, first_month: str | None = "January"):
		features = {"fiscal_year_start_month": first_month} if first_month else {}
		return frappe._dict(company=COMPANY, opening_date=opening, enabled_features=json.dumps(features))

	def years(self) -> list[tuple]:
		names = frappe.get_all("Fiscal Year Company", filters={"company": COMPANY}, pluck="parent")
		rows = frappe.get_all(
			"Fiscal Year",
			filters={"name": ("in", names or [""])},
			fields=["year_start_date", "year_end_date", "is_short_year"],
			order_by="year_start_date",
		)
		return [(str(r.year_start_date), str(r.year_end_date), r.is_short_year) for r in rows]

	def run_until(self, connection, day: str) -> list[str]:
		with mock.patch.object(fiscal_years, "today", return_value=day):
			return fiscal_years.ensure_fiscal_years(connection)

	def test_calendar_years_from_the_opening_date_to_today_and_a_second_run_adds_none(self):
		created = self.run_until(self.connection("1990-05-31"), "1992-03-10")
		self.assertEqual(len(created), 3)
		self.assertEqual(
			self.years(),
			[
				("1990-01-01", "1990-12-31", 0),
				("1991-01-01", "1991-12-31", 0),
				("1992-01-01", "1992-12-31", 0),
			],
		)
		# Only this company gets the years.
		for name in created:
			companies = [r.company for r in frappe.get_doc("Fiscal Year", name).companies]
			self.assertEqual(companies, [COMPANY])
		self.assertEqual(self.run_until(self.connection("1990-05-31"), "1992-03-10"), [])

	def test_the_quickbooks_first_month_sets_the_year(self):
		created = self.run_until(self.connection("1990-05-31", "July"), "1991-08-01")
		self.assertEqual(
			self.years(),
			[
				("1989-07-01", "1990-06-30", 0),
				("1990-07-01", "1991-06-30", 0),
				("1991-07-01", "1992-06-30", 0),
			],
		)
		self.assertIn("1989-1990", created)

	def test_no_first_month_means_january(self):
		self.run_until(self.connection("1990-05-31", None), "1990-06-01")
		self.assertEqual(self.years(), [("1990-01-01", "1990-12-31", 0)])

	def test_an_existing_year_stays_and_the_new_years_are_cut_short_around_it(self):
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": "QMSF 1991-1992",
				"year_start_date": "1991-04-01",
				"year_end_date": "1992-03-31",
				"companies": [{"company": COMPANY}],
			}
		).insert()
		frappe.cache.delete_value("fiscal_years")
		self.run_until(self.connection("1990-05-31"), "1992-06-01")
		self.assertEqual(
			self.years(),
			[
				("1990-01-01", "1990-12-31", 0),
				("1991-01-01", "1991-03-31", 1),
				("1991-04-01", "1992-03-31", 0),
				("1992-04-01", "1992-12-31", 1),
			],
		)

	def test_a_taken_name_gets_the_company_abbreviation(self):
		other = "QMS Fiscal Other Co"
		if not frappe.db.exists("Company", other):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": other,
					"abbr": "QMSFO",
					"default_currency": "USD",
					"country": "Canada",
				}
			).insert()
		if not frappe.db.exists("Fiscal Year", "1990"):
			frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": "1990",
					"year_start_date": "1990-01-01",
					"year_end_date": "1990-12-31",
					"companies": [{"company": other}],
				}
			).insert()
		frappe.cache.delete_value("fiscal_years")
		created = self.run_until(self.connection("1990-05-31"), "1990-06-01")
		self.assertEqual(created, ["1990 (QMSF)"])

	def test_no_company_or_no_opening_date_does_nothing(self):
		self.assertEqual(
			fiscal_years.ensure_fiscal_years(frappe._dict(company=None, opening_date="1990-01-01")), []
		)
		self.assertEqual(
			fiscal_years.ensure_fiscal_years(frappe._dict(company=COMPANY, opening_date=None)), []
		)

	def test_the_migration_start_adds_the_years_before_it_queues_a_step(self):
		source = open(frappe.get_app_path("quickbooks_integration", "setup", "migration.py")).read()
		start = source.index("def start_migration")
		body = source[start : source.index("\ndef ", start + 1)]
		self.assertLess(body.index("ensure_fiscal_years(connection)"), body.index("**queue_masters("))
		self.assertLess(body.index("ensure_fiscal_years(connection)"), body.index("**queue_opening("))


class TestYearForOneDate(TestFiscalYears):
	"""An open invoice keeps its own date, which can be years before the opening date."""

	def test_an_open_invoice_date_before_the_opening_year_gets_its_year(self):
		connection = self.connection("1991-12-31")
		self.run_until(connection, "1992-01-10")
		name = fiscal_years.ensure_year_for(connection, "1989-09-12")
		self.assertTrue(name)
		self.assertIn(("1989-01-01", "1989-12-31", 0), self.years())

	def test_a_date_inside_an_existing_year_adds_none(self):
		connection = self.connection("1991-12-31")
		self.run_until(connection, "1992-01-10")
		self.assertIsNone(fiscal_years.ensure_year_for(connection, "1991-06-01"))

	def test_the_year_follows_the_quickbooks_first_month(self):
		connection = self.connection("1991-12-31", "April")
		name = fiscal_years.ensure_year_for(connection, "1988-02-15")
		self.assertTrue(name)
		self.assertIn(("1987-04-01", "1988-03-31", 0), self.years())
