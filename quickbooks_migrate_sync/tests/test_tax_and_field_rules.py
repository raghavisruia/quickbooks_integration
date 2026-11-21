"""Tax Map and Field Map rules from review round 10 of phase 2: P2-S04, P2-S06, P2-S09."""

import json

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_migrate_sync.setup.company import check_company_permission
from quickbooks_migrate_sync.tests.utils import ReplayTestCase, ensure_user, make_connection


class TestTaxAndFieldRules(ReplayTestCase):
	def test_p2_s06_tax_map_source_fields_change_only_through_the_load(self):
		"""P2-S06: a desk or REST save cannot change the QuickBooks values of a Tax Map row."""
		connection = make_connection("9800000000000041")
		row = frappe.get_doc(
			{"doctype": "QuickBooks Tax Map", "connection": connection.name, "qbo_tax_code_id": "QMS-SRC"}
		)
		with self.assertRaises(frappe.ValidationError):
			row.insert()
		row.flags.qbo_tax_sync = True
		row.tax_type = "Both"
		row.insert()
		row = frappe.get_doc("QuickBooks Tax Map", row.name)
		row.tax_type = "Sales"
		with self.assertRaises(frappe.ValidationError):
			row.save()

	def test_p2_s04_company_step_without_company_permission_gives_one_titled_message(self):
		"""P2-S04: a user who cannot create a Company gets a titled refusal before any work."""
		ensure_user("qms-no-company@example.com", ["QuickBooks Manager"])
		with set_user("qms-no-company@example.com"):
			if frappe.has_permission("Company", "create"):
				self.skipTest("the QuickBooks Manager role has Company create on this site")
			with self.assertRaises(frappe.PermissionError):
				check_company_permission("create")

	def test_p2_s09_legacy_field_name_must_exist_in_the_profile(self):
		"""P2-S09: after the profile read, a legacy field name must be one that QuickBooks defines."""
		features = {
			"custom_fields": [
				{"name": "SalesFormsPrefs.SalesCustomName1", "type": "StringType", "value": "Crew"}
			]
		}
		connection = make_connection("9800000000000042", enabled_features=json.dumps(features))
		base = {
			"doctype": "QuickBooks Field Map",
			"connection": connection.name,
			"qbo_entity": "Invoice",
			"source": "Legacy Custom Field",
			"field_type": "Text",
			"document_type": "Sales Invoice",
			"fieldname": "po_no",
			"direction": "Inbound",
		}
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({**base, "qbo_field_path": "CustomField[Name=Ghost]"}).insert()
		self.assertTrue(frappe.get_doc({**base, "qbo_field_path": "CustomField[Name=Crew]"}).insert().name)

	def test_p2_s06_tax_map_rate_changes_only_through_the_load(self):
		"""P2-S06 (phase 2 follow-up): the rate of a Tax Map row comes from QuickBooks."""
		connection = make_connection("9800000000000043")
		row = frappe.get_doc(
			{"doctype": "QuickBooks Tax Map", "connection": connection.name, "qbo_tax_code_id": "QMS-RATE"}
		)
		row.flags.qbo_tax_sync = True
		row.rate_percent = 8.25
		row.insert()
		row = frappe.get_doc("QuickBooks Tax Map", row.name)
		row.rate_percent = 99
		with self.assertRaises(frappe.ValidationError):
			row.save()

	def test_p2_s09_purchase_order_legacy_field_uses_the_purchase_names(self):
		"""P2-S09 (phase 2 follow-up): a PurchaseOrder legacy field name is checked against the purchase side."""
		features = {
			"custom_fields": [
				{"name": "SalesFormsPrefs.SalesCustomName1", "value": "Crew", "side": "sales"},
				{"name": "PurchasePrefs.POCustomName1", "value": "Job No", "side": "purchase"},
			]
		}
		connection = make_connection("9800000000000044", enabled_features=json.dumps(features))
		base = {
			"doctype": "QuickBooks Field Map",
			"connection": connection.name,
			"qbo_entity": "PurchaseOrder",
			"source": "Legacy Custom Field",
			"field_type": "Text",
			"document_type": "Purchase Order",
			"fieldname": "order_confirmation_no",
			"direction": "Inbound",
		}
		self.assertTrue(frappe.get_doc({**base, "qbo_field_path": "CustomField[Name=Job No]"}).insert().name)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({**base, "qbo_field_path": "CustomField[Name=Crew]"}).insert()
