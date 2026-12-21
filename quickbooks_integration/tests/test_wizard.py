"""Setup wizard steps on the recorded US data: P2-S01, P2-S02, P2-S04, P2-S06."""

import json

import frappe

from quickbooks_integration.api.transport import Request, TransportError, set_transport
from quickbooks_integration.setup import wizard
from quickbooks_integration.setup.connection_test import run_connection_test
from quickbooks_integration.tests.replay import ReplayTransport
from quickbooks_integration.tests.utils import TOKEN_PATH, ReplayTestCase, add_synthetic, make_connection

# The recorded sandbox realm. Tests use the Production environment, so they never collide
# with the recorder's own Sandbox connection on the site. The replay ignores the host.
US_REALM = "9341458749322711"
US_COMPANY_NAME = "Sandbox Company US 5ea4"


class FailingTransport(ReplayTransport):
	def send(self, request: Request):
		self.requests.append(request)
		raise TransportError("connection", "name resolution failed")


class WizardTestCase(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# A dedicated USD company with no regional setup, so no DDL commits the class transaction.
		if not frappe.db.exists("Company", "QMS Wizard Co"):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": "QMS Wizard Co",
					"abbr": "QMSW",
					"default_currency": "USD",
					"country": "Canada",
				}
			).insert()
		cls.usd_company = "QMS Wizard Co"

	def setUp(self):
		super().setUp()
		self.transport = ReplayTransport.from_fixtures(("US", "company"), ("US", "masters"))
		# A live recording holds a token call only when the token had expired, so add one.
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "refresh")
		set_transport(self.transport)

	def us_connection(self, **values):
		# The class transaction keeps rows between test methods, so each test starts clean.
		for name in frappe.get_all(
			"QuickBooks Connection", filters={"environment": "Production", "realm_id": US_REALM}, pluck="name"
		):
			frappe.delete_doc("QuickBooks Connection", name, force=True)
		return make_connection(US_REALM, environment="Production", **values)


class TestWizard(WizardTestCase):
	def test_p2_s01_connection_test_success_wrong_keys_and_no_network(self):
		"""P2-S01: the connection test returns a clear result for success, wrong keys, and no network,
		and it does not save the form values."""
		connection = self.us_connection()
		ok = run_connection_test(connection, client_id="typed-id", client_secret="typed-secret")
		self.assertTrue(ok["ok"])
		self.assertEqual(ok["kind"], "ok")
		self.assertEqual(ok["company_name"], US_COMPANY_NAME)
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", connection.name, "client_id"), "test-client-id"
		)

		wrong = ReplayTransport()
		add_synthetic(wrong, "POST", TOKEN_PATH, "oauth", "invalid_client")
		set_transport(wrong)
		result = run_connection_test(connection, client_id="wrong", client_secret="wrong")
		self.assertFalse(result["ok"])
		self.assertEqual(result["kind"], "wrong keys")
		self.assertEqual(
			connection.token_store().read()["status"], "Connected", "a probe never marks the connection"
		)

		set_transport(FailingTransport())
		result = run_connection_test(connection)
		self.assertFalse(result["ok"])
		self.assertEqual(result["kind"], "no network")

	def test_p2_s01_connection_test_without_a_token_says_connect_first(self):
		"""P2-S01: a connection with no token gets the result kind not connected and no network call."""
		connection = self.us_connection()
		connection.clear_tokens()
		result = run_connection_test(connection)
		self.assertEqual(result["kind"], "not connected")
		self.assertEqual(self.transport.count(), 0)

	def test_p2_s02_company_profile_read_sets_the_fields_from_recorded_data(self):
		"""P2-S02: the profile read sets country, region module, product level, home currency, and features."""
		connection = self.us_connection()
		values = wizard.read_profile(connection)
		self.assertEqual(values["country"], "US")
		self.assertEqual(values["region_module"], "US")
		self.assertEqual(values["product_level"], "QuickBooks Online Plus")
		self.assertEqual(values["home_currency"], "USD")
		self.assertEqual(values["qbo_company_name"], US_COMPANY_NAME)
		self.assertFalse(values["multi_currency_enabled"])
		features = json.loads(values["enabled_features"])
		self.assertTrue(features["sales_tax"])
		self.assertTrue(features["inventory"])
		self.assertFalse(features["payroll"])
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", connection.name, "home_currency"), "USD"
		)

	def test_p2_s02_generic_region_choice_survives_a_profile_read(self):
		"""P2-S02: a user choice of the Generic module stays after the profile read."""
		connection = self.us_connection(region_module="Generic")
		self.assertEqual(wizard.read_profile(connection)["region_module"], "Generic")

	def test_p2_s04_path_one_creates_the_company_from_the_profile(self):
		"""P2-S04: path 1 creates a Company with the QBO name, country, and currency, once.

		The dev site can hold a company with the recorded QBO name. Path 1 must not take over a
		company that this connection did not create, so the profile gets a test name here.
		"""
		connection = self.us_connection()
		wizard.read_profile(connection)
		if frappe.db.exists("Company", US_COMPANY_NAME):
			with self.assertRaises(frappe.ValidationError):
				wizard.save_company(connection, "New Company", None, None, None)
		connection.db_set("qbo_company_name", "QMS-TEST Path One Company")
		result = wizard.save_company(connection, "New Company", None, None, None)
		company = frappe.get_doc("Company", result["company"])
		self.assertEqual(company.company_name, "QMS-TEST Path One Company")
		self.assertEqual(company.country, "United States")
		self.assertEqual(company.default_currency, "USD")
		count = frappe.db.count("Company")
		connection.reload()
		wizard.save_company(connection, "New Company", None, None, None)
		self.assertEqual(frappe.db.count("Company"), count, "P2-S06: no duplicate")
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", connection.name, "company"), company.name
		)

	def test_p2_s04_company_change_clears_the_mappings_of_the_old_company(self):
		"""P2-S04: a new company clears the opening account and the tax templates of the old one."""
		connection = self.us_connection()
		wizard.read_profile(connection)
		connection.db_set({"company": self.usd_company, "company_path": "Existing Company"})
		account = frappe.db.get_value(
			"Account", {"company": self.usd_company, "account_type": "Temporary", "is_group": 0}
		)
		connection.db_set("temporary_opening_account", account)
		connection.reload()
		connection.db_set("qbo_company_name", "QMS-TEST Changed Company")
		wizard.save_company(connection, "New Company", None, None, None)
		connection.reload()
		self.assertEqual(connection.company, "QMS-TEST Changed Company")
		self.assertIsNone(connection.temporary_opening_account)

	def test_p2_s04_path_two_refuses_a_currency_that_differs(self):
		"""P2-S04: path 2 selects an existing Company and refuses one whose currency differs."""
		connection = self.us_connection(home_currency="EUR")
		existing = self.usd_company
		with self.assertRaises(frappe.ValidationError):
			wizard.save_company(connection, "Existing Company", existing, None, None)
		connection.home_currency = "USD"
		result = wizard.save_company(connection, "Existing Company", existing, None, None)
		self.assertEqual(result["company"], existing)

	def test_p2_s06_each_step_saves_and_the_wizard_opens_at_the_first_incomplete_step(self):
		"""P2-S06: each wizard step saves, the state opens at the first step that is not complete,
		and a step can run again with no duplicate."""
		# An unknown name falls back to the first readable connection, or to none.
		state = wizard.setup_state("no-such-connection")
		first = state["connections"][0]["name"] if state["connections"] else None
		self.assertEqual((state["connection"] or {}).get("name"), first)
		connection = self.us_connection()
		# The sign-in is complete only when ERPNext has read the company (design of 4 Dec 2026).
		connection.db_set("home_currency", None)
		self.assertEqual(wizard.setup_state(connection.name)["current_step"], "connect")
		wizard.read_profile(connection)
		self.assertEqual(wizard.setup_state(connection.name)["current_step"], "company")
		existing = self.usd_company
		wizard.save_company(connection, "Existing Company", existing, None, None)
		# The review of the chart of accounts comes next (design of 20 Dec 2026): read the
		# accounts, choose each finding, and apply the structure.
		from quickbooks_integration.setup.chart import review

		self.assertEqual(wizard.setup_state(connection.name)["current_step"], "accounts")
		for finding in review.load_accounts(connection)["findings"]:
			review.decide(connection, finding["id"], "suggested")
		review.apply_structure(connection)
		connection.reload()
		# The dates are on the History step (design of 4 Dec 2026), so it opens next.
		self.assertEqual(wizard.setup_state(connection.name)["current_step"], "history")
		wizard.save_dates(connection, "2025-12-31", None)
		wizard.save_dates(connection, "2025-12-31", None)
		# Phase 11: the readiness check moved into the Move data step, after Map taxes.
		self.assertEqual(wizard.setup_state(connection.name)["current_step"], "taxes")
		wizard.run_readiness(connection)
		wizard.accept_readiness(connection, 5)
		self.assertEqual(wizard.setup_state(connection.name)["current_step"], "taxes")
		rows = wizard.load_tax_codes(connection)
		rows_again = wizard.load_tax_codes(connection)
		self.assertEqual(
			[r["name"] for r in rows], [r["name"] for r in rows_again], "no duplicate tax map rows"
		)
		self.assertEqual(frappe.db.count("QuickBooks Tax Map", {"connection": connection.name}), 2)
		# This connection takes path 2: its accounts are mapped after the match decision, so the
		# codes wait for the user (phase 3, B2). P3-S07 on path 1 is in test_masters.py.
		self.assertEqual({r["status"] for r in rows_again}, {"Needs Mapping"})
		account = frappe.get_all(
			"Account", filters={"company": existing, "is_group": 0}, pluck="name", limit=1
		)[0]
		wizard.save_mapping(
			connection,
			{"temporary_opening_account": account},
			[{"name": r["name"], "status": "Ignored"} for r in rows],
		)
		self.assertEqual(frappe.db.get_value("QuickBooks Tax Map", rows[0]["name"], "status"), "Ignored")
		# Clearing the templates puts the code back to the user.
		unmapped = {
			"name": rows[0]["name"],
			"status": "Needs Mapping",
			"sales_template": "",
			"purchase_template": "",
		}
		wizard.save_mapping(connection, {}, [unmapped])
		self.assertEqual(
			frappe.db.get_value("QuickBooks Tax Map", rows[0]["name"], "status"), "Needs Mapping"
		)
		self.assertFalse(
			wizard.setup_state(connection.name)["step_status"]["taxes"],
			"an unmapped code keeps the step open",
		)
		wizard.save_mapping(connection, {}, [{"name": rows[0]["name"], "status": "Ignored"}])
		state = wizard.setup_state(connection.name)
		self.assertTrue(state["step_status"]["taxes"])
		self.assertEqual(state["current_step"], "migrate")
		self.assertNotIn("client_secret", state["connection"])
		self.assertEqual(state["connection"]["secret_hints"]["client_secret"], "****WXYZ")

	def test_p2_s06_connect_step_saves_a_new_connection_and_keeps_the_secret_on_an_empty_field(self):
		"""P2-S06: the connect step creates the connection and a later save with an empty secret keeps it."""
		result = wizard.save_connect(None, "Production", "new-client-id", "new-secret-1234", None)
		name = result["connection"]
		self.assertEqual(
			frappe.get_doc("QuickBooks Connection", name).get_secret("client_secret"), "new-secret-1234"
		)
		wizard.save_connect(name, "Production", "new-client-id-2", "", None)
		doc = frappe.get_doc("QuickBooks Connection", name)
		self.assertEqual(doc.client_id, "new-client-id-2")
		self.assertEqual(doc.get_secret("client_secret"), "new-secret-1234")
		self.assertEqual(wizard.setup_state(name)["current_step"], "connect")
