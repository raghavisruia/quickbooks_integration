"""A QBO address that the site refuses does not stop its party (mirror test of 30 Dec 2026: with USA
Compliance, a customer with the state "Calif." failed, and so did every invoice of that customer)."""

from unittest.mock import patch

import frappe
from frappe.contacts.doctype.address.address import Address
from frappe.tests import IntegrationTestCase

from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.mappers.masters.party_links import zip_code
from quickbooks_integration.migrate.masters import run_entity
from quickbooks_integration.setup.readiness import refused_addresses
from quickbooks_integration.tests.test_masters import make_company, masters_connection

REALM = "9341458749300990"
META = {"SyncToken": "0", "MetaData": {"LastUpdatedTime": "2026-12-30T10:00:00-07:00"}}


def address(state: str, zip_value: str) -> dict:
	return {
		"Line1": "1 Main St",
		"City": "San Francisco",
		"CountrySubDivisionCode": state,
		"PostalCode": zip_value,
	}


class TestZipCode(IntegrationTestCase):
	def test_zip_code(self):
		cases = [
			("a US ZIP+4 held as 9 digits gets its dash", "941051234", "United States", "94105-1234"),
			("a 5-digit ZIP stays", "94105", "United States", "94105"),
			("spaces go", " 94105 ", "United States", "94105"),
			("9 digits outside the US stay", "941051234", "India", "941051234"),
			("no ZIP is none", "", "United States", None),
		]
		for name, value, place, expected in cases:
			with self.subTest(name):
				self.assertEqual(zip_code(value, place), expected)


class TestRefusedAddress(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = make_company("QMS Address Co", "QMSAD")

	def setUp(self):
		super().setUp()
		for name in frappe.get_all("QuickBooks Connection", filters={"realm_id": REALM}, pluck="name"):
			frappe.delete_doc("QuickBooks Connection", name, force=True)
		self.connection = masters_connection(REALM, self.company, company_path="Existing Company")
		self.ctx = MapperContext.for_connection(self.connection)
		self.ctx.data = {}

	def sync(self, state: str, token: str):
		record = {
			**META,
			"Id": "QMS-ADDR-1",
			"DisplayName": "QMS Address Buyer",
			"BillAddr": address(state, "94105"),
		}
		original = Address.validate

		def refuse_xx(doc, *args, **kwargs):
			# Another app's rule, as USA Compliance refuses a state that it cannot read.
			if doc.state == "XX":
				frappe.throw("XX is not a US state.")
			return original(doc, *args, **kwargs)

		with patch.object(Address, "validate", refuse_xx):
			run_entity(self.ctx, registry.get("Customer"), [{**record, "SyncToken": token}])
		customer = frappe.db.get_value("Customer", {"customer_name": "QMS Address Buyer"})
		addresses = frappe.get_all(
			"Dynamic Link",
			filters={"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"},
		)
		items = frappe.get_all(
			"QuickBooks Review Item",
			filters={"connection": self.connection.name, "qbo_entity": "Address"},
			fields=["status", "summary"],
		)
		return customer, len(addresses), items

	def test_a_refused_address_moves_its_party_and_waits_in_review(self):
		customer, addresses, items = self.sync("XX", "1")
		self.assertTrue(customer, "the customer moves without its address")
		self.assertEqual(addresses, 0)
		self.assertEqual([i.status for i in items], ["Open"])
		self.assertIn("XX is not a US state", items[0].summary)

		customer, addresses, items = self.sync("CA", "2")
		self.assertEqual(addresses, 1, "the corrected address moves")
		self.assertEqual([i.status for i in items], ["Resolved"])


class TestRefusedAddressCheck(IntegrationTestCase):
	def test_check_your_data_lists_the_addresses_that_usa_compliance_refuses(self):
		if "usa_compliance" not in frappe.get_installed_apps():
			self.skipTest("USA Compliance is not installed")
		data = {
			"Customer": [
				{"DisplayName": "Clean", "BillAddr": address("CA", "94105")},
				{"DisplayName": "Short Form", "BillAddr": address("Calif.", "94105")},
				{"DisplayName": "Nine Digits", "BillAddr": address("CA", "941051234")},
			],
			"Vendor": [{"DisplayName": "Short Zip", "BillAddr": address("CA", "9410")}],
		}
		found = refused_addresses(data)
		self.assertEqual(found["names"], ["Short Form: state Calif.", "Short Zip: ZIP 9410"])
		self.assertEqual(found["count"], 2)

	def test_check_your_data_lists_the_addresses_that_taxjar_refuses(self):
		if "taxjar_integration" not in frappe.get_installed_apps():
			self.skipTest("TaxJar Integration is not installed")
		from taxjar_integration.taxjar_integration import taxjar_integration as taxjar

		data = {
			"Customer": [
				{"DisplayName": "Clean", "BillAddr": address("CA", "94105")},
				{"DisplayName": "No State", "BillAddr": address("", "94105")},
				{"DisplayName": "No Zip", "BillAddr": address("CA", "")},
			]
		}
		with patch.object(taxjar, "taxjar_serves_any_company", return_value=True):
			found = refused_addresses(data)
		self.assertEqual(found["names"], ["No State: no state", "No Zip: no ZIP"])
		with patch.object(taxjar, "taxjar_serves_any_company", return_value=False):
			self.assertEqual(refused_addresses({"Customer": data["Customer"][1:2]})["count"], 0, "TaxJar off")
