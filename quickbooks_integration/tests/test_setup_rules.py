"""Server rules from review round 3 of phase 2: P2-S01, P2-S02, P2-S04, P2-S09."""

from urllib.parse import parse_qs, urlsplit

import frappe

from quickbooks_integration.api import oauth
from quickbooks_integration.api.client import QuickBooksAuthError
from quickbooks_integration.api.errors import KIND_AUTH, ErrorInfo, QuickBooksAPIError
from quickbooks_integration.api.transport import TransportError, set_transport
from quickbooks_integration.setup import wizard
from quickbooks_integration.setup.connection_test import refused_result, run_connection_test
from quickbooks_integration.setup.profile import check_linked_company_currency
from quickbooks_integration.setup.taxes import upsert_tax_map
from quickbooks_integration.tests.utils import TOKEN_PATH, ReplayTestCase, add_synthetic, make_connection


class TestSetupRules(ReplayTestCase):
	def test_p2_s04_new_connection_cannot_link_a_company_by_rest(self):
		"""P2-S04: a new connection gets its company only through the Company step."""
		doc = frappe.client.insert(
			{
				"doctype": "QuickBooks Connection",
				"environment": "Sandbox",
				"client_id": "test-client-id",
				"company": frappe.get_all("Company", pluck="name", limit=1)[0],
			}
		)
		self.assertIsNone(doc["company"])
		self.assertIsNone(frappe.db.get_value("QuickBooks Connection", doc["name"], "company"))

	def test_p2_s04_profile_read_refuses_a_linked_company_with_another_currency(self):
		"""P2-S04: a new profile read checks the currency of the linked company again."""
		company = frappe.get_all("Company", fields=["name", "default_currency"], limit=1)[0]
		connection = make_connection("9800000000000021")
		connection.company = company.name
		other = "EUR" if company.default_currency != "EUR" else "USD"
		with self.assertRaises(frappe.ValidationError):
			check_linked_company_currency(connection, other)
		check_linked_company_currency(connection, company.default_currency)

	def test_p2_s02_region_module_is_the_country_region_or_generic(self):
		"""P2-S02: the region follows the QuickBooks country. The user can change it only to Generic."""
		connection = make_connection("9800000000000022", country="GB", region_module="GB")
		connection.region_module = "US"
		with self.assertRaises(frappe.ValidationError):
			connection.save()
		connection.reload()
		connection.region_module = "Generic"
		connection.save()

	def test_p2_s01_refused_token_and_refused_keys_give_different_results(self):
		"""P2-S01: invalid_client asks for the keys. invalid_grant asks for a new consent."""
		for code, kind in (("invalid_client", "wrong keys"), ("invalid_grant", "token refused")):
			cause = QuickBooksAPIError.__new__(QuickBooksAPIError)
			cause.info = ErrorInfo(KIND_AUTH, 400, False, "refused", "", code)
			try:
				raise QuickBooksAuthError("refused") from cause
			except QuickBooksAuthError as error:
				self.assertEqual(refused_result(error)["kind"], kind)

	def test_p2_s09_field_map_checks_the_type_and_the_class_target(self):
		"""P2-S09: a Text value cannot map to a Date field. Class follows the class target of D26."""
		connection = make_connection("9800000000000023", class_target="Project")
		base = {
			"doctype": "QuickBooks Field Map",
			"connection": connection.name,
			"source": "Standard Field",
			"qbo_field_path": "PrivateNote",
			"field_type": "Text",
			"direction": "Inbound",
		}
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{**base, "qbo_entity": "Invoice", "document_type": "Sales Invoice", "fieldname": "due_date"}
			).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					**base,
					"qbo_entity": "Class",
					"document_type": "Cost Center",
					"fieldname": "cost_center_name",
				}
			).insert()
		row = frappe.get_doc(
			{**base, "qbo_entity": "Class", "document_type": "Project", "fieldname": "notes"}
		)
		self.assertTrue(row.insert().name)

	def test_p2_s01_wizard_test_of_the_stored_keys_marks_a_refused_grant(self):
		"""P2-S01: the wizard sends the stored client ID back. A refused grant then needs a new consent."""
		connection = make_connection("9800000000000024", expired=True)
		self.transport.add("POST", TOKEN_PATH, 400, {"error": "invalid_grant"}, {})
		result = run_connection_test(connection, client_id=connection.client_id)
		self.assertEqual(result["kind"], "token refused")
		self.assertTrue(result["marked"], "the page reads the state again")
		self.assertEqual(connection.token_store().read().get("status"), "Reconnect Needed")

	def test_p2_s06_tax_code_for_both_sides_needs_two_templates(self):
		"""P2-S06: a code with sales and purchase rates is mapped only with a template for each side."""
		connection = make_connection("9800000000000025")
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": connection.name,
				"qbo_tax_code_id": "QMS-BOTH",
				"tax_type": "Both",
				"status": "Mapped",
			}
		)
		row.flags.qbo_tax_sync = True  # stands in for a row of the tax code load
		with self.assertRaises(frappe.ValidationError):
			row.insert()
		row.status = "Needs Mapping"
		row.insert()
		self.assertFalse(row.templates_complete())
		row.tax_type = "Purchase"
		self.assertFalse(row.templates_complete())

	def test_p2_s06_save_keeps_the_state_copies_and_doc_methods_use_the_saved_row(self):
		"""P2-S06: a save cannot set the status copy. A doc method works on the saved row."""
		# A connection with no tokens: the committed state is Not Connected.
		name = frappe.client.insert(
			{"doctype": "QuickBooks Connection", "environment": "Sandbox", "client_id": "test-client-id"}
		)["name"]
		doc = frappe.get_doc("QuickBooks Connection", name)
		doc.status = "Connected"
		doc.save()
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", doc.name, "status"), "Not Connected")
		doc.client_id = "QMS-TEST-unsaved"
		self.assertEqual(doc.stored().client_id, "test-client-id")

	def test_p2_s06_reconnect_to_another_realm_is_refused_after_setup(self):
		"""P2-S06: a reconnect that picks another realm does not take over the setup of the first."""
		connection = make_connection("9800000000000027", qbo_company_name="QMS-TEST First Realm")
		state = parse_qs(urlsplit(oauth.start_connect(connection, return_to="setup")).query)["state"][0]
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "code_exchange")
		oauth.callback(code="auth-code", state=state, realmId="9800000000000099")
		connection.reload()
		self.assertEqual(connection.realm_id, "9800000000000027")
		# The refusal names the company of the setup, so the user knows which one to pick at Intuit.
		self.assertIn("Sign in to QMS-TEST First Realm", connection.mirror_values()["last_error"])
		# Phase 11: the callback opens the setup page in the QuickBooks sidebar.
		self.assertIn("/desk/quickbooks/quickbooks-setup?connection=", frappe.local.response.get("location"))
		self.assertTrue(frappe.local.response.get("location").endswith("&step=connect"))

	def test_p2_s09_legacy_fields_exist_only_on_six_entities_with_three_ids(self):
		"""P2-S09: a legacy custom field row names a field that QuickBooks has (SPEC 5.5)."""
		connection = make_connection("9800000000000028")
		base = {
			"doctype": "QuickBooks Field Map",
			"connection": connection.name,
			"source": "Legacy Custom Field",
			"field_type": "Text",
			"direction": "Inbound",
		}
		for entity, doctype, field, path in (
			("Bill", "Purchase Invoice", "remarks", "CustomField[DefinitionId=1]"),
			("Invoice", "Sales Invoice", "remarks", "CustomField[DefinitionId=7]"),
		):
			with self.assertRaises(frappe.ValidationError, msg=path):
				frappe.get_doc(
					{
						**base,
						"qbo_entity": entity,
						"document_type": doctype,
						"fieldname": field,
						"qbo_field_path": path,
					}
				).insert()

	def test_p2_s09_department_maps_to_the_document_type_of_a_dimension(self):
		"""P2-S09: an Accounting Dimension value lives in the dimension's own document type (D26)."""
		connection = make_connection("9800000000000029")
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Field Map",
				"connection": connection.name,
				"qbo_entity": "Department",
				"source": "Standard Field",
				"qbo_field_path": "Name",
				"field_type": "Text",
				"document_type": "Accounting Dimension",
				"fieldname": "label",
				"direction": "Inbound",
			}
		)
		with self.assertRaises(frappe.ValidationError):
			row.insert()
		dimensions = frappe.get_all("Accounting Dimension", filters={"disabled": 0}, pluck="document_type")
		self.assertEqual(row.dimension_doctypes(), tuple(dimensions))

	def test_p2_s01_padded_client_id_counts_as_the_stored_one(self):
		"""P2-S01: a pasted client ID with spaces is the stored ID, so a refused grant still marks it."""
		connection = make_connection("9800000000000030", expired=True)
		self.transport.add("POST", TOKEN_PATH, 400, {"error": "invalid_grant"}, {})
		result = run_connection_test(connection, client_id=f" {connection.client_id}\n")
		self.assertEqual(result["kind"], "token refused")
		self.assertEqual(connection.token_store().read().get("status"), "Reconnect Needed")

	def test_p2_s06_duplicate_of_a_set_up_connection_starts_clean(self):
		"""P2-S06: Duplicate copies no step field, so the copy saves and starts at Connect."""
		connection = make_connection(
			"9800000000000031", qbo_company_name="QMS-TEST Copy", home_currency="USD"
		)
		copy = frappe.copy_doc(connection, ignore_no_copy=False)  # as the desk Duplicate action does
		copy.insert()
		self.assertIsNone(copy.realm_id)
		self.assertIsNone(copy.home_currency)

	def test_p2_s02_quickbooks_failure_in_a_step_is_one_titled_message(self):
		"""P2-S02: a network failure in the profile read reaches the user as a titled message, not a 500."""
		connection = make_connection("9800000000000032")
		set_transport(DownTransport())
		with self.assertRaises(frappe.ValidationError):
			wizard.read_profile(connection)
		self.assertIn("not reachable", frappe.get_message_log()[-1]["message"])

	def test_p2_s06_save_connect_strips_a_pasted_secret(self):
		"""P2-S06: the saved secret is the one the connection test used, with no spaces."""
		connection = make_connection("9800000000000033")
		wizard.save_connect(connection.name, None, None, " QMS-TEST-secret-9999\n", None)
		self.assertEqual(connection.get_secret("client_secret"), "QMS-TEST-secret-9999")

	def test_p2_s06_reload_moves_a_code_with_a_new_side_back_to_needs_mapping(self):
		"""P2-S06: a mapped Sales code that becomes Both needs a purchase template, and the reload works."""
		connection = make_connection("9800000000000034")
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": connection.name,
				"qbo_tax_code_id": "QMS-SIDE",
				"tax_type": "Sales",
				"status": "Ignored",
			}
		)
		row.flags.qbo_tax_sync = True  # stands in for a row of the tax code load
		row.insert()
		row.db_set("status", "Mapped")
		rates = {"R1": {"Id": "R1", "Name": "Rate", "RateValue": 5}}
		rate_list = {"TaxRateDetail": [{"TaxRateRef": {"value": "R1"}}]}
		code = {
			"Id": "QMS-SIDE",
			"Name": "Side",
			"SalesTaxRateList": rate_list,
			"PurchaseTaxRateList": rate_list,
		}
		self.assertEqual(upsert_tax_map(connection.name, code, rates)["status"], "Needs Mapping")


class DownTransport:
	def send(self, request):
		raise TransportError("connection", "name resolution failed")
