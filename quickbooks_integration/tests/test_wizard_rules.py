"""Wizard rules without the network: P2-S03, P2-S05, P2-S07, P2-S08, P2-S09, P2-S10."""

import os
import sys

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.engine.registry import (
	CircularDependencyError,
	MapperEntry,
	Registry,
	ordered_entities,
	registry,
)
from quickbooks_integration.setup.readiness import build_readiness, stock_tolerance
from quickbooks_integration.tests.replay import load_fixture, recorded_rows
from quickbooks_integration.tests.utils import make_connection


def recorded_masters() -> dict:
	"""The recorded master lists, from a plain or a batch answer (phase 10)."""
	interactions = load_fixture("US", "masters")["interactions"]
	return {
		entity: recorded_rows(interactions, entity) for entity in ("Customer", "Vendor", "Employee", "Item")
	}


class TestWizardRules(IntegrationTestCase):
	def test_p2_s03_opening_date_follows_the_cutover_and_history_dates(self):
		"""P2-S03: the opening date equals the cutover date, or the day before the history start date.
		A history start date after the cutover date is refused."""
		connection = make_connection("9600000000000001", cutover_date="2025-12-31")
		self.assertEqual(str(connection.opening_date), "2025-12-31")
		connection.history_start_date = "2025-07-01"
		connection.save()
		self.assertEqual(str(connection.opening_date), "2025-06-30")
		connection.history_start_date = "2026-01-15"
		with self.assertRaises(frappe.ValidationError):
			connection.save()

	def test_p2_s05_readiness_lists_the_standing_items_and_each_name_collision(self):
		"""P2-S05: the readiness check lists masked tax IDs, payroll, bundles, the stock tolerance, and
		each party name collision in the recorded data."""
		data = recorded_masters()
		collider = data["Customer"][0]["DisplayName"]
		frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": collider,
				"supplier_group": frappe.get_all(
					"Supplier Group", filters={"is_group": 0}, pluck="name", limit=1
				)[0],
			}
		).insert()
		connection = make_connection(
			"9600000000000002",
			home_currency="USD",
			enabled_features='{"payroll": false, "multi_currency": false}',
		)
		items = build_readiness(connection, data)
		keys = [i["key"] for i in items]
		for key in (
			"masked_tax_ids",
			"payroll",
			"bundles",
			"stock_tolerance",
			"book_close_date",
			"multi_currency",
		):
			self.assertIn(key, keys)
		by_key = {i["key"]: i for i in items if i["key"] != "name_collision"}
		self.assertEqual(by_key["stock_tolerance"]["count"], 4)
		self.assertEqual(by_key["stock_tolerance"]["severity"], "warning", "items track quantity")
		self.assertEqual(by_key["bundles"]["count"], 0)
		collisions = [i for i in items if i["key"] == "name_collision"]
		self.assertEqual(len(collisions), 1)
		self.assertIn(collider, collisions[0]["title"])
		self.assertIn("Supplier", collisions[0]["detail"])

	def test_p2_s05_stock_tolerance_is_a_setting_with_no_error_icon(self):
		"""P2-S05, screen defect (b): the tolerance item is never an error. It warns only for a count above 0."""
		tracked = {"Item": [{"Name": "Widget", "TrackQtyOnHand": True}]}
		for data, count, severity in ((tracked, 1, "warning"), ({"Item": []}, 0, "info")):
			result = stock_tolerance(data)
			self.assertEqual((result["count"], result["severity"]), (count, severity))

	def test_p2_s07_mode_cannot_change_to_sync_before_migration_and_reconciliation(self):
		"""P2-S07: the mode cannot change to a sync mode before the migration is complete and reconciled."""
		connection = make_connection("9600000000000003", cutover_date="2025-12-31")
		connection.mode = "Migrate"
		connection.save()
		for mode in ("One-way Sync", "Two-way Sync"):
			connection.mode = mode
			with self.assertRaises(frappe.ValidationError):
				connection.save()
		connection.reload()
		connection.db_set({"migration_complete": 1, "reconciled": 1})
		connection.reload()
		connection.mode = "One-way Sync"
		connection.save()
		self.assertEqual(connection.mode, "One-way Sync")

	def test_p2_s08_registry_orders_by_dependency_and_refuses_a_cycle(self):
		"""P2-S08: the registry returns the entities in dependency order and refuses a circular dependency."""
		# A fresh process has not imported the declarations yet. Model that here.
		sys.modules.pop("quickbooks_integration.mappers", None)
		registry._loaded = False
		registry._entries.clear()
		order = ordered_entities()
		self.assertIn("Account", order, "the registry loads the declarations on its own")
		for before, after in (
			("Account", "Item"),
			("TaxCode", "Item"),
			("Term", "Customer"),
			("TaxRate", "TaxCode"),
			("CustomerType", "Customer"),
		):
			self.assertLess(order.index(before), order.index(after), f"{before} before {after}")
		fresh = Registry()
		fresh._loaded = True
		fresh.register(MapperEntry(entity="A", doctype="X", depends_on=("B",)))
		fresh.register(MapperEntry(entity="B", doctype="Y", depends_on=("A",)))
		with self.assertRaises(CircularDependencyError):
			fresh.ordered()
		with self.assertRaises(frappe.ValidationError):
			fresh.register(MapperEntry(entity="A", doctype="X"))

	def test_p2_s09_field_map_accepts_a_legacy_custom_field_and_refuses_a_missing_field(self):
		"""P2-S09: a Field Map row for a legacy custom field passes. A row for a field that does not exist is refused."""
		connection = make_connection("9600000000000004")
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Field Map",
				"connection": connection.name,
				"qbo_entity": "Invoice",
				"source": "Legacy Custom Field",
				"qbo_field_path": "CustomField[DefinitionId=1]",
				"field_type": "Text",
				"document_type": "Sales Invoice",
				"fieldname": "po_no",
				"direction": "Both",
			}
		).insert()
		self.assertTrue(row.name)
		bad = frappe.copy_doc(row)
		bad.fieldname = "no_such_field"
		with self.assertRaises(frappe.ValidationError):
			bad.insert()
		bad_path = frappe.copy_doc(row)
		bad_path.qbo_field_path = "CustomField1"
		with self.assertRaises(frappe.ValidationError):
			bad_path.insert()
		number = frappe.copy_doc(row)
		number.field_type = "Number"
		with self.assertRaises(frappe.ValidationError):
			number.insert()
		standard = frappe.copy_doc(row)
		standard.update(
			{"source": "Standard Field", "qbo_field_path": "BillAddr.City", "fieldname": "customer_address"}
		)
		self.assertTrue(standard.insert().name)
		with self.assertRaises((frappe.DuplicateEntryError, frappe.UniqueValidationError)):
			frappe.copy_doc(row).insert()

	def test_p2_s10_wizard_page_exists_with_a_loading_and_an_empty_state_for_each_screen(self):
		"""P2-S10: the wizard page is registered for the roles, and its script renders a skeleton while it
		loads and an empty state on each screen that can be empty. The browser check in the phase report
		confirms no console error."""
		page = frappe.get_doc("Page", "quickbooks-setup")
		self.assertEqual({r.role for r in page.roles}, {"System Manager", "QuickBooks Manager"})
		path = os.path.join(
			frappe.get_app_path("quickbooks_integration"),
			"quickbooks_integration",
			"page",
			"quickbooks_setup",
			"quickbooks_setup.js",
		)
		app_path = frappe.get_app_path("quickbooks_integration")
		step_files = frappe.get_hooks("page_js", app_name="quickbooks_integration").get("quickbooks-setup")
		self.assertTrue(step_files, "the step renderers load through page_js")
		source = ""
		for file_path in [path, *(os.path.join(app_path, f) for f in step_files)]:
			with open(file_path) as fh:
				source += fh.read()
		self.assertIn("frappe.ui.skeleton(", source)
		self.assertGreaterEqual(source.count("frappe.ui.empty_state("), 4)
		# Six steps and the company list (design of 4 Dec 2026): History replaces Go live.
		for step in (
			"render_start",
			"render_connect",
			"render_company",
			"render_history",
			"render_taxes",
			"render_migrate",
			"render_summary",
		):
			self.assertIn(step, source)
