"""Server rules that the phase 2 review asked for: P2-S04 to P2-S09."""

import json

import frappe

from quickbooks_migrate_sync.api.client import QuickBooksClient
from quickbooks_migrate_sync.api.transport import TransportError, set_transport
from quickbooks_migrate_sync.engine.registry import MapperEntry, Registry
from quickbooks_migrate_sync.setup import wizard
from quickbooks_migrate_sync.setup.readiness import CHECK_FAILED, name_collisions, read_lists, record_failure
from quickbooks_migrate_sync.tests.utils import ReplayTestCase, make_connection

COMPANY = "QMS Rules Co"


class TestConnectionRules(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# A USD company with no regional setup, so no DDL commits the class transaction.
		if not frappe.db.exists("Company", COMPANY):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": COMPANY,
					"abbr": "QMSR",
					"default_currency": "USD",
					"country": "Canada",
				}
			).insert()
		cls.account = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Temporary", "is_group": 0}
		)

	def setUp(self):
		super().setUp()
		# The class transaction keeps rows between test methods. Free the company for each test.
		for name in frappe.get_all("QuickBooks Connection", filters={"company": COMPANY}, pluck="name"):
			frappe.db.set_value("QuickBooks Connection", name, "company", None)

	def test_p2_s07_rest_save_cannot_set_the_step_fields(self):
		"""P2-S07: a save from the browser cannot mark the migration complete or change the company."""
		connection = make_connection("9800000000000001")
		for field, value in (("migration_complete", 1), ("reconciled", 1), ("company", COMPANY)):
			doc = frappe.get_doc("QuickBooks Connection", connection.name)
			doc.set(field, value)
			with self.assertRaises(frappe.ValidationError, msg=field):
				doc.save()
		doc = frappe.get_doc("QuickBooks Connection", connection.name)
		doc.migration_complete = 1
		doc.flags.qbo_step = True
		doc.save()
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", connection.name, "migration_complete"), 1
		)

	def test_p2_s06_mapping_links_must_belong_to_the_connection_company(self):
		"""P2-S06: the opening account of another company, or a group account, is refused."""
		self.assertTrue(self.account)
		connection = make_connection("9800000000000002")
		connection.temporary_opening_account = self.account
		with self.assertRaises(frappe.ValidationError):
			connection.save()
		connection.reload()
		connection.db_set("company", COMPANY)
		connection.reload()
		group = frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1})
		connection.temporary_opening_account = group
		with self.assertRaises(frappe.ValidationError):
			connection.save()
		connection.reload()
		connection.temporary_opening_account = self.account
		connection.save()

	def test_p2_s06_tax_map_template_must_belong_to_the_connection_company(self):
		"""P2-S06: a tax template of another company is refused on a Tax Map row."""
		template = frappe.get_doc(
			{"doctype": "Sales Taxes and Charges Template", "title": "QMS Rules Tax", "company": COMPANY}
		).insert()
		connection = make_connection("9800000000000003")
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": connection.name,
				"qbo_tax_code_id": "QMS-1",
				"tax_type": "Sales",
				"sales_template": template.name,
			}
		)
		row.flags.qbo_tax_sync = True  # stands in for a row of the tax code load
		with self.assertRaises(frappe.ValidationError):
			row.insert()
		connection.db_set("company", COMPANY)
		row.insert()
		self.assertEqual(row.status, "Mapped")

	def test_p2_s06_mapping_completes_when_quickbooks_has_no_tax_codes(self):
		"""P2-S06: a loaded list with no tax codes completes the Mapping step. A list not loaded does not."""
		connection = make_connection("9800000000000004")
		connection.db_set({"company": COMPANY, "temporary_opening_account": self.account})
		self.assertFalse(wizard.step_status(connection)["mapping"])
		connection.db_set("tax_codes_loaded_on", frappe.utils.now_datetime())
		self.assertTrue(wizard.step_status(connection)["mapping"])

	def test_p2_s04_path_two_needs_the_profile_first(self):
		"""P2-S04: path 2 refuses a company before the QuickBooks currency is known."""
		connection = make_connection("9800000000000005", home_currency=None)
		with self.assertRaises(frappe.ValidationError):
			wizard.save_company(connection, "Existing Company", COMPANY, None, None)

	def test_p2_s05_name_collision_ignores_case_and_spaces(self):
		"""P2-S05: a QBO name that differs from the ERPNext name only in case is a collision, not a crash."""
		frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": "QMS-TEST CASE COLLIDER",
				"supplier_group": frappe.get_all("Supplier Group", filters={"is_group": 0}, pluck="name")[0],
			}
		).insert()
		items = name_collisions({"Customer": [{"DisplayName": "QMS-test Case Collider "}]})
		self.assertEqual(len(items), 1)
		self.assertIn("QMS-test Case Collider", items[0]["title"])

	def test_p2_s06_disconnect_reports_a_revoke_that_intuit_refused(self):
		"""P2-S06: a failed revoke still clears the tokens and says that Intuit did not confirm."""
		connection = make_connection("9800000000000006")
		self.transport.add("POST", "v2/oauth2/tokens/revoke", 400, {"error": "invalid_request"}, {})
		result = connection.disconnect()
		self.assertIs(result["revoked"], False)
		self.assertIsNone(connection.get_secret("refresh_token"))
		self.assertIsNone(connection.disconnect()["revoked"], "no token, nothing to revoke")

	def test_p2_s08_registry_refuses_an_unknown_dependency(self):
		"""P2-S08: a dependency that no mapper registers is a typo, and the registry says so."""
		fresh = Registry()
		fresh._loaded = True
		fresh.register(MapperEntry(entity="A", doctype="X", depends_on=("Typo",)))
		with self.assertRaises(frappe.ValidationError):
			fresh.ordered()

	def test_p2_s09_field_map_refuses_an_unknown_entity_and_a_table_field(self):
		"""P2-S09: a Field Map row for an unknown entity or a table field is refused."""
		connection = make_connection("9800000000000007")
		base = {
			"doctype": "QuickBooks Field Map",
			"connection": connection.name,
			"source": "Standard Field",
			"qbo_field_path": "PrivateNote",
			"field_type": "Text",
			"document_type": "Sales Invoice",
			"direction": "Inbound",
		}
		for entity, fieldname in (("NoSuchEntity", "remarks"), ("Invoice", "items")):
			with self.assertRaises(frappe.ValidationError, msg=fieldname):
				frappe.get_doc({**base, "qbo_entity": entity, "fieldname": fieldname}).insert()
		self.assertTrue(
			frappe.get_doc({**base, "qbo_entity": "Invoice", "fieldname": "remarks"}).insert().name
		)

	def test_p2_s07_rest_save_cannot_skip_readiness_or_change_the_profile(self):
		"""P2-S07: a browser save cannot accept the readiness or change the QuickBooks currency."""
		connection = make_connection("9800000000000011", home_currency="USD")
		for field, value in (("readiness_accepted", 1), ("home_currency", "EUR")):
			doc = frappe.get_doc("QuickBooks Connection", connection.name)
			doc.set(field, value)
			with self.assertRaises(frappe.ValidationError, msg=field):
				doc.save()

	def test_p2_s06_document_save_never_writes_the_token_rows(self):
		"""P2-S06: a save with a token value leaves the stored tokens alone. Only side_db writes them."""
		connection = make_connection("9800000000000012")
		stored = connection.get_secret("refresh_token")
		doc = frappe.get_doc("QuickBooks Connection", connection.name)
		doc.refresh_token = "QMS-TEST-not-a-token"
		doc.access_token = ""
		doc.save()
		self.assertEqual(connection.get_secret("refresh_token"), stored)
		self.assertTrue(connection.get_secret("access_token"))

	def test_p2_s03_dates_are_fixed_after_the_migration_starts(self):
		"""P2-S03: the cutover date cannot change once the migration is complete."""
		connection = make_connection("9800000000000013", cutover_date="2025-12-31")
		connection.db_set("migration_complete", 1)
		doc = frappe.get_doc("QuickBooks Connection", connection.name)
		doc.cutover_date = "2024-12-31"
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_p2_s09_field_map_document_type_must_match_the_entity(self):
		"""P2-S09: a Field Map row must target the ERPNext doctype of its QuickBooks entity."""
		connection = make_connection("9800000000000014")
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "QuickBooks Field Map",
					"connection": connection.name,
					"qbo_entity": "Invoice",
					"source": "Standard Field",
					"qbo_field_path": "PrivateNote",
					"field_type": "Text",
					"document_type": "User",
					"fieldname": "bio",
					"direction": "Inbound",
				}
			).insert()

	def test_p2_s05_readiness_runs_as_a_job_and_stores_a_failure(self):
		"""P2-S05: the page queues the check. A failed job stores one item, and accept refuses it."""
		connection = make_connection("9800000000000015", home_currency="USD")
		self.assertEqual(wizard.queue_readiness(connection), {"queued": True})
		# The job commits and rolls back, so the test runs its parts: the read fails, the failure is stored.
		set_transport(FailingTransport())
		with self.assertRaises(TransportError):
			read_lists(QuickBooksClient(connection))
		record_failure(connection.name)
		connection.reload()
		report = json.loads(connection.readiness_report)
		self.assertEqual([i["key"] for i in report], [CHECK_FAILED])
		with self.assertRaises(frappe.ValidationError):
			wizard.accept_readiness(connection, 0)

	def test_p2_s06_save_connect_keeps_the_client_id_when_none_is_sent(self):
		"""P2-S06: a Connect save with no client ID keeps the stored one."""
		connection = make_connection("9800000000000016")
		wizard.save_connect(connection.name, None, None, None, None)
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", connection.name, "client_id"), "test-client-id"
		)


class FailingTransport:
	def send(self, request):
		raise TransportError("connection", "name resolution failed")
