"""Report basis (SPEC 5.7): each report call sends accounting_method=Accrual, and a report on
any other basis raises an error."""

import copy

from quickbooks_migrate_sync.api.client import QuickBooksClient, check_report_basis
from quickbooks_migrate_sync.api.errors import QuickBooksReportBasisError
from quickbooks_migrate_sync.api.reports import aging_detail, trial_balance
from quickbooks_migrate_sync.tests.replay import load_fixture
from quickbooks_migrate_sync.tests.scenarios import RECORDED_OPENING_DATE, RECORDED_YEAR_START
from quickbooks_migrate_sync.tests.test_masters import US_REALM
from quickbooks_migrate_sync.tests.utils import ReplayTestCase, make_connection


def recorded(scenario: str, report: str) -> dict:
	return next(
		i
		for i in load_fixture("US", scenario)["interactions"]
		if i["request"]["path"].endswith(f"reports/{report}")
	)


class TestReportBasis(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# The dev site may hold a sandbox connection of this realm, so the test uses Production.
		cls.connection = make_connection(US_REALM, environment="Production")

	def client(self):
		return QuickBooksClient(self.connection)

	def test_a_cash_basis_response_raises_an_error(self):
		"""The recorded TrialBalance response has ReportBasis "Cash". The client asks for Accrual. If QBO
		answers on the cash basis, the client raises an error and the caller gets no values."""
		interaction = copy.deepcopy(recorded("report_cash_basis", "TrialBalance"))
		self.assertEqual(interaction["response"]["body"]["Header"]["ReportBasis"], "Cash")
		interaction["request"]["query"]["accounting_method"] = "Accrual"
		self.transport.add_interaction(interaction)
		with self.assertRaises(QuickBooksReportBasisError):
			trial_balance(self.client(), RECORDED_YEAR_START, RECORDED_OPENING_DATE)

	def test_each_report_call_sends_accrual(self):
		"""The client adds accounting_method=Accrual, and a caller's other value does not change it."""
		self.transport.add_interaction(recorded("opening", "TrialBalance"))
		trial_balance(self.client(), RECORDED_YEAR_START, RECORDED_OPENING_DATE)
		self.transport.add_interaction(recorded("opening", "TrialBalance"))
		self.client().report(
			"TrialBalance",
			{
				"start_date": RECORDED_YEAR_START,
				"end_date": RECORDED_OPENING_DATE,
				"accounting_method": "Cash",
			},
		)
		self.assertEqual(
			[r.params.get("accounting_method") for r in self.transport.requests], ["Accrual", "Accrual"]
		)

	def test_a_report_with_no_basis_is_accepted_only_where_qbo_sends_none(self):
		"""The aged reports have no basis, so their recorded header has no ReportBasis. A TrialBalance
		header with no ReportBasis raises an error."""
		self.transport.add_interaction(recorded("opening", "AgedReceivableDetail"))
		self.assertTrue(aging_detail(self.client(), "AgedReceivableDetail", RECORDED_OPENING_DATE))
		body = copy.deepcopy(recorded("opening", "TrialBalance")["response"]["body"])
		del body["Header"]["ReportBasis"]
		with self.assertRaises(QuickBooksReportBasisError):
			check_report_basis("TrialBalance", body)


class TestRecordedForeignBalance(ReplayTestCase):
	def test_p4_s07_a_recorded_gb_invoice_in_usd_opens_at_its_usd_balance(self):
		"""P4-S07 (round 2 B1): the GB aged report gives the open balance in GBP. For the recorded USD
		invoice, the USD amount is that balance / the invoice rate, and it equals the USD balance."""
		from types import SimpleNamespace

		from quickbooks_migrate_sync.migrate.opening_base import amounts
		from quickbooks_migrate_sync.migrate.opening_data import read_opening

		for interaction in load_fixture("GB", "opening")["interactions"]:
			self.transport.add_interaction(interaction)
		realm = load_fixture("GB", "opening")["interactions"][0]["request"]["path"].split("/")[2]
		client = QuickBooksClient(
			make_connection(realm, environment="Production", home_currency="GBP", country="GB")
		)
		data = read_opening(client, RECORDED_OPENING_DATE, RECORDED_YEAR_START)
		foreign = [
			r for r in data["invoices"] if (r.get("CurrencyRef") or {}).get("value") not in (None, "GBP")
		]
		self.assertTrue(foreign, "the recorded GB data has an invoice in another currency")
		record = foreign[0]
		row = next(r for r in data["receivable"] if r["type_id"] == record["Id"])
		home, amount, rate = amounts(
			SimpleNamespace(currency="GBP"), row, record["CurrencyRef"]["value"], record["ExchangeRate"]
		)
		self.assertAlmostEqual(home, record["HomeBalance"], delta=0.01)
		self.assertAlmostEqual(amount, record["Balance"], delta=0.05)
		self.assertAlmostEqual(amount * rate, home, places=2)
