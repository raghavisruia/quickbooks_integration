"""R2 on the QuickBooks basis: income and expense accounts from the fiscal year start, and the
profit of earlier years on the retained earnings row (QuickBooks closes each year, ERPNext does
not until a Period Closing Voucher)."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.reconcile import checks

ACCOUNTS = {
	"Retained Earnings - NI": ("Equity", "Retained Earnings", "Balance Sheet"),
	"Owner's Investment - NI": ("Equity", "Owner's Investment", "Balance Sheet"),
	"Capital - NI": ("Equity", "Capital", "Balance Sheet"),
	"Consulting Income - NI": ("Income", "Consulting Income", "Profit and Loss"),
	"Checking - NI": ("Asset", "Checking", "Balance Sheet"),
}


def cached(doctype, name, field):
	root, account_name, report = ACCOUNTS[name]
	return {"root_type": root, "account_name": account_name, "report_type": report, "account_type": None}[
		field
	]


def ctx(data: dict, opening_date: str = "2026-12-14"):
	return frappe._dict(data=data, opening_date=opening_date, company="Nova Inc")


class TestReconcileFiscalBasis(IntegrationTestCase):
	def rows(self, *values):
		return [checks.row(name, qbo, erpnext, account=name) for name, qbo, erpnext in values]

	def test_the_earlier_profit_goes_to_the_retained_earnings_row_and_clears_it(self):
		rows = self.rows(
			("Retained Earnings - NI", -40839.98, -20904.60), ("Owner's Investment - NI", -62000, -62000)
		)
		with mock.patch.object(frappe, "get_cached_value", side_effect=cached):
			checks.add_earlier_profit(rows, -19935.38)
		self.assertEqual(rows[0]["erpnext"], -40839.98)
		self.assertEqual(rows[0]["difference"], 0)
		self.assertTrue(rows[0]["ok"])
		self.assertEqual(rows[0]["earlier_profit"], -19935.38)
		self.assertNotIn("earlier_profit", rows[1])

	def test_a_real_difference_on_retained_earnings_still_shows(self):
		rows = self.rows(("Retained Earnings - NI", -40839.98, -20800.00))
		with mock.patch.object(frappe, "get_cached_value", side_effect=cached):
			checks.add_earlier_profit(rows, -19935.38)
		self.assertFalse(rows[0]["ok"])
		self.assertEqual(rows[0]["difference"], -104.6)

	def test_with_no_named_account_the_one_row_it_explains_gets_it(self):
		rows = self.rows(("Capital - NI", -500.0, -200.0), ("Owner's Investment - NI", -62000, -62000))
		with mock.patch.object(frappe, "get_cached_value", side_effect=cached):
			checks.add_earlier_profit(rows, -300.0)
		self.assertTrue(rows[0]["ok"])
		self.assertEqual(rows[0]["earlier_profit"], -300.0)

	def test_no_earlier_profit_or_no_clear_row_changes_nothing(self):
		rows = self.rows(("Capital - NI", -500.0, -200.0))
		with mock.patch.object(frappe, "get_cached_value", side_effect=cached):
			checks.add_earlier_profit(rows, 0)
			checks.add_earlier_profit(rows, -999.0)
		self.assertFalse(rows[0]["ok"])
		self.assertNotIn("earlier_profit", rows[0])

	def test_an_income_account_counts_from_the_year_start_and_a_balance_sheet_account_does_not(self):
		balances = {
			("Consulting Income - NI", "2026-12-14"): -58850.0,
			("Consulting Income - NI", "2025-12-31"): -29425.0,
			("Checking - NI", "2026-12-14"): 90000.0,
		}

		def balance_on(account, date, **kwargs):
			return balances.get((account, str(date)), 0.0)

		with (
			mock.patch.object(frappe, "get_cached_value", side_effect=cached),
			mock.patch.object(checks, "get_balance_on", side_effect=balance_on),
		):
			c = ctx({"today": "2026-12-14"})
			self.assertEqual(checks.balance_of(c, "Consulting Income - NI", "2026-01-01"), -29425.0)
			self.assertEqual(checks.balance_of(c, "Checking - NI", "2026-01-01"), 90000.0)
			self.assertEqual(checks.balance_of(c, "Consulting Income - NI", None), -58850.0)

	def test_the_opening_check_uses_the_year_start_of_its_trial_balance(self):
		self.assertEqual(
			checks.year_start_of(ctx({"year_start": "2025-01-01"}, opening_date="2025-05-31")), "2025-01-01"
		)
		year = frappe._dict(year_start_date="2026-01-01")
		with mock.patch("erpnext.accounts.utils.get_fiscal_year", return_value=year):
			# The check as of today reads the year of today, as the history trial balance does.
			self.assertEqual(
				checks.year_start_of(ctx({"year_start": "2025-01-01", "today": "2026-12-14"})), "2026-01-01"
			)
		with mock.patch("erpnext.accounts.utils.get_fiscal_year", return_value=False):
			self.assertIsNone(checks.year_start_of(ctx({"today": "2026-12-14"})))
			self.assertEqual(checks.earlier_profit(ctx({}), None), 0.0)
