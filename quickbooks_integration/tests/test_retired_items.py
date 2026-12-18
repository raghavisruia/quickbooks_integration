"""A copied document keeps an item that QuickBooks retired (mock cycle, Mould invoice #180)."""

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.mappers.transactions.retired_items import allow_retired_items, retired
from quickbooks_integration.tests.test_masters import make_company

COMPANY = "QMS Retired Item Co"
ITEM = "QMS Retired Item"
SUPPLIER = "QMS Retired Item Supplier"


class TestRetiredItems(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "QMRI")
		if not frappe.db.exists("Item", ITEM):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": ITEM,
					"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"is_purchase_item": 1,
				}
			).insert()
		if not frappe.db.exists("Supplier", SUPPLIER):
			frappe.get_doc({"doctype": "Supplier", "supplier_name": SUPPLIER}).insert()

	def setUp(self):
		super().setUp()
		frappe.db.set_value("Item", ITEM, "disabled", 1)

	def bill(self):
		return frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": COMPANY,
				"supplier": SUPPLIER,
				"currency": "USD",
				"items": [{"item_code": ITEM, "qty": 1, "rate": 120}],
			}
		)

	def test_erpnext_refuses_a_disabled_item(self):
		with self.assertRaises(frappe.ValidationError):
			self.bill().insert()

	def test_a_copied_document_posts_and_the_item_stays_disabled(self):
		doc = self.bill()
		with allow_retired_items(doc):
			doc.insert()
		self.assertTrue(doc.name)
		self.assertEqual(frappe.db.get_value("Item", ITEM, "disabled"), 1)

	def test_only_refused_items_are_listed(self):
		self.assertIn(ITEM, retired([ITEM]))
		frappe.db.set_value("Item", ITEM, "disabled", 0)
		self.assertNotIn(ITEM, retired([ITEM]))
