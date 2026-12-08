"""The "Custom fields" section of the Company step (4 Dec 2026). It replaces the raw QuickBooks
Field Map list in the sidebar and the workspace."""

import json
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup import field_maps
from quickbooks_integration.tests.utils import make_connection

APP = Path(frappe.get_app_path("quickbooks_integration"))
FIELDS_JS = APP / "public/js/quickbooks_setup/steps_fields.js"
PROFILE = [
	{"name": "SalesFormsPrefs.UseSalesCustom1", "type": "BooleanType", "value": True, "side": "sales"},
	{"name": "SalesFormsPrefs.SalesCustomName1", "type": "StringType", "value": "Sales Rep", "side": "sales"},
	{"name": "SalesFormsPrefs.UseSalesCustom2", "type": "BooleanType", "value": False, "side": "sales"},
	{"name": "SalesFormsPrefs.SalesCustomName2", "type": "StringType", "value": "Unused", "side": "sales"},
	{"name": "PurchasePrefs.UsePurchaseCustom1", "type": "BooleanType", "value": True, "side": "purchase"},
]


class TestFieldMapsSection(IntegrationTestCase):
	def connection(self, realm: str):
		connection = make_connection(realm)
		connection.db_set("enabled_features", json.dumps({"custom_fields": PROFILE}))
		connection.reload()
		return connection

	def test_only_the_quickbooks_custom_fields_that_are_on_show_with_their_names(self):
		fields = field_maps.qbo_custom_fields(self.connection("9800000000004101"))
		self.assertEqual(
			fields,
			[
				{"side": "purchase", "path": "CustomField[DefinitionId=1]", "label": "Custom field 1"},
				{"side": "sales", "path": "CustomField[DefinitionId=1]", "label": "Sales Rep"},
			],
		)

	def test_a_row_with_no_map_suggests_the_record_a_person_thinks_of_first(self):
		options = {o["entity"]: o for o in field_maps.entity_options()}
		self.assertTrue(options["Invoice"]["primary"])
		self.assertFalse(options["CreditMemo"]["primary"])
		self.assertEqual(options["Invoice"]["side"], "sales")
		self.assertEqual(options["PurchaseOrder"]["side"], "purchase")
		self.assertIsNone(options["Bill"]["side"])
		# Setup lists such as accounts have no field that a person fills in.
		self.assertNotIn("Account", options)
		self.assertIn('fits.find((e) => e.primary) || fits[0]', FIELDS_JS.read_text())

	def test_the_erpnext_choices_are_fields_a_person_can_fill_with_their_value_type(self):
		options = {o["fieldname"]: o for o in field_maps.field_options("Sales Invoice")}
		self.assertEqual(options["po_no"]["type"], "Text")
		self.assertEqual(options["due_date"]["type"], "Date")
		self.assertNotIn("grand_total", options, "a read-only field")
		self.assertNotIn("items", options, "a table")
		self.assertFalse([f for f in options if f.startswith("qbo_")], "the keys of the app")

	def test_a_map_saves_with_its_source_and_type_and_removes_again(self):
		connection = self.connection("9800000000004102")
		values = {
			"qbo_entity": "Invoice",
			"document_type": "Sales Invoice",
			"qbo_field_path": "CustomField[DefinitionId=1]",
			"field_type": "Number",
			"fieldname": "po_no",
			"direction": "Both",
		}
		name = field_maps.save_field_map(connection, values)["name"]
		doc = frappe.get_doc("QuickBooks Field Map", name)
		# A legacy custom field is always text, whatever the dialog sent.
		self.assertEqual((doc.source, doc.field_type, doc.enabled), ("Legacy Custom Field", "Text", 1))
		state = field_maps.field_state(connection)
		self.assertEqual(state["maps"][0]["qbo_label"], "Sales Rep")
		self.assertEqual([f["side"] for f in state["qbo_unmapped"]], ["purchase"])
		other = make_connection("9800000000004103")
		self.assertRaises(frappe.ValidationError, field_maps.remove_field_map, other, name)
		field_maps.remove_field_map(connection, name)
		self.assertFalse(frappe.db.exists("QuickBooks Field Map", name))

	def test_a_map_needs_a_direction(self):
		connection = self.connection("9800000000004104")
		values = {"qbo_entity": "Invoice", "document_type": "Sales Invoice", "qbo_field_path": "DocNumber", "fieldname": "po_no"}
		self.assertRaises(frappe.ValidationError, field_maps.save_field_map, connection, values)

	def test_the_section_is_on_the_company_step_and_saves_at_once(self):
		steps = (APP / "public/js/quickbooks_setup/steps_setup.js").read_text()
		self.assertIn("this.render_custom_fields();", steps)
		self.assertIn("public/js/quickbooks_setup/steps_fields.js", frappe.get_hooks("page_js")["quickbooks-setup"])
		js = FIELDS_JS.read_text()
		# A removal says what stops and what stays.
		self.assertIn("The sync stops copying {0} into {1}. Values that were already copied stay.", js)
		self.assertIn('mandatory_depends_on: `eval:doc.qbo_field === "${OTHER_QBO_FIELD}"`', js)
