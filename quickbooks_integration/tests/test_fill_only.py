"""F31: a QBO update never overwrites an ERPNext-only value that a user set."""

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.engine.mapper import upsert


class TestFillOnly(IntegrationTestCase):
	def setUp(self):
		self.groups = frappe.get_all("Customer Group", {"is_group": 0}, pluck="name", limit=2)
		self.territories = frappe.get_all("Territory", {"is_group": 0}, pluck="name", limit=2) or [
			frappe.db.get_value("Territory", {"is_group": 1}, "name")
		]

	def test_fill_only_sets_values_on_create(self):
		outcome = upsert(
			"Customer",
			None,
			{"customer_name": "QA Fill Only Create"},
			fill_only={"customer_group": self.groups[0], "territory": self.territories[0]},
		)
		doc = frappe.get_doc("Customer", outcome.name)
		self.assertEqual(doc.customer_group, self.groups[0])
		self.assertEqual(doc.territory, self.territories[0])

	def test_fill_only_never_overwrites_a_user_value(self):
		if len(self.groups) < 2:
			self.skipTest("needs two customer groups")
		outcome = upsert(
			"Customer",
			None,
			{"customer_name": "QA Fill Only Keep"},
			fill_only={"customer_group": self.groups[0]},
		)
		frappe.db.set_value("Customer", outcome.name, "customer_group", self.groups[1])
		upsert(
			"Customer",
			outcome.name,
			{"customer_name": "QA Fill Only Keep", "customer_details": "From QBO notes"},
			fill_only={"customer_group": self.groups[0]},
		)
		doc = frappe.get_doc("Customer", outcome.name)
		self.assertEqual(doc.customer_group, self.groups[1])
		self.assertEqual(doc.customer_details, "From QBO notes")

	def test_fill_only_fills_an_empty_field(self):
		outcome = upsert("Customer", None, {"customer_name": "QA Fill Only Empty"})
		frappe.db.set_value("Customer", outcome.name, "customer_details", None)
		upsert(
			"Customer",
			outcome.name,
			{"customer_name": "QA Fill Only Empty"},
			fill_only={"customer_details": "default"},
		)
		self.assertEqual(frappe.db.get_value("Customer", outcome.name, "customer_details"), "default")
