"""Phase 8: a country with no module uses Generic, and the user maps its codes (P8-S13)."""

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_migrate_sync.api.transport import set_transport
from quickbooks_migrate_sync.tests.replay import ReplayTransport, load_fixture
from quickbooks_migrate_sync.tests.test_regions import mapped


class TestGenericRegion(IntegrationTestCase):
	def test_p8_s13_a_country_with_no_module_maps_its_codes_by_hand(self):
		"""P8-S13: a company of a country with no module uses Generic. The wizard asks for a manual
		tax mapping (the Mapping step stays open); after the user maps the code, an invoice with that
		code comes in with its tax. (The recorded GB data stands for that country.)"""
		from quickbooks_migrate_sync.engine import inbound
		from quickbooks_migrate_sync.engine.mapper import MapperContext
		from quickbooks_migrate_sync.migrate.masters import read_data, run_masters
		from quickbooks_migrate_sync.reconcile.gate import gate_connection
		from quickbooks_migrate_sync.regions import select_region_module
		from quickbooks_migrate_sync.setup import wizard

		self.assertEqual(select_region_module("NZ"), "Generic")
		frappe.flags.in_test = True
		set_transport(ReplayTransport.from_fixtures(("GB", "masters")))
		try:
			from quickbooks_migrate_sync.api.client import QuickBooksClient

			connection = gate_connection("GB")
			connection.db_set("region_module", "Generic")
			connection.reload()
			run_masters(connection, read_data(QuickBooksClient(connection)))
		finally:
			set_transport(None)
		connection.reload()
		code = frappe.get_doc("QuickBooks Tax Map", {"connection": connection.name, "qbo_tax_code_id": "3"})
		self.assertEqual(code.status, "Needs Mapping")
		self.assertFalse(wizard.step_status(connection)["mapping"])
		account = frappe.db.get_value(
			"Account", {"company": connection.company, "account_type": "Tax", "is_group": 0}
		)
		template = frappe.get_doc(
			{
				"doctype": "Sales Taxes and Charges Template",
				"title": "QMS Manual VAT 20",
				"company": connection.company,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"account_head": account,
						"rate": 20,
						"description": "VAT 20",
					}
				],
			}
		).insert()
		purchase = frappe.get_doc(
			{
				"doctype": "Purchase Taxes and Charges Template",
				"title": "QMS Manual VAT 20",
				"company": connection.company,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"account_head": account,
						"rate": 20,
						"description": "VAT 20",
						"category": "Total",
						"add_deduct_tax": "Add",
					}
				],
			}
		).insert()
		wizard.save_mapping(
			connection,
			{},
			[{"name": code.name, "sales_template": template.name, "purchase_template": purchase.name}],
		)
		self.assertEqual(frappe.db.get_value("QuickBooks Tax Map", code.name, "status"), "Mapped")
		record = next(
			r
			for i in load_fixture("GB", "history")["interactions"]
			for r in ((i["response"].get("body") or {}).get("QueryResponse") or {}).get("Invoice") or []
			if r.get("PrivateNote") == "QMS-TEST-R1"
		)
		connection.db_set({"cutover_date": "2026-10-31", "opening_date": "2026-10-31"})
		connection.reload()
		self.assertEqual(
			inbound.process(MapperContext.for_connection(connection), "Invoice", record, sync=True), "Synced"
		)
		name = mapped(connection.name, "Invoice", record["Id"])
		self.assertEqual(frappe.db.get_value("Sales Invoice", name, "total_taxes_and_charges"), 20.0)
