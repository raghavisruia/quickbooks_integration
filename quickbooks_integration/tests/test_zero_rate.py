"""A $0 line from QBO stays $0 in ERPNext (mock cycle, Mould bill #165).

ERPNext gives a row with rate 0 the price list rate of its item. The placeholder item for
account lines gets a price automatically from its first purchase, so a $0 account line became
$3,840 and the bill went to review.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from quickbooks_integration.mappers.transactions import base
from quickbooks_integration.tests.test_masters import make_company

COMPANY = "QMS Zero Rate Co"
ITEM = "QMS Zero Rate Item"
SUPPLIER = "QMS Zero Rate Supplier"


class TestZeroRate(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "QMZR")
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
		if not frappe.db.exists("Item Price", {"item_code": ITEM, "price_list": "Standard Buying"}):
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": ITEM, "price_list": "Standard Buying", "price_list_rate": 3840}
			).insert()
		if not frappe.db.exists("Supplier", SUPPLIER):
			frappe.get_doc({"doctype": "Supplier", "supplier_name": SUPPLIER}).insert()

	def total(self, row: dict) -> float:
		doc = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": COMPANY,
				"supplier": SUPPLIER,
				"currency": "USD",
				"buying_price_list": "Standard Buying",
				"ignore_pricing_rule": 1,
				"items": [{"item_code": ITEM, "qty": 1, **row}],
			}
		)
		doc.set_missing_values()
		doc.calculate_taxes_and_totals()
		return flt(doc.grand_total)

	def test_erpnext_fills_a_zero_rate_from_the_price_list(self):
		self.assertEqual(self.total({"rate": 0}), 3840)

	def test_a_zero_rate_row_from_qbo_stays_zero(self):
		self.assertEqual(self.total(base.keep_zero_rate({"rate": 0})), 0)

	def test_a_row_with_a_rate_is_not_changed(self):
		self.assertEqual(base.keep_zero_rate({"rate": 12.5}), {"rate": 12.5})

	def test_a_zero_account_line_makes_no_row(self):
		record = {"TotalAmt": 0, "Line": [{"DetailType": base.ACCOUNT_EXPENSE, "Amount": 0, base.ACCOUNT_EXPENSE: {}}]}
		self.assertEqual(base.item_lines(frappe._dict(), record, "expense_account"), [])

	def test_order_linking_skips_the_zero_account_line_too(self):
		"""Mould bill #165 failed with a zip error after the first fix: the lines and the rows must
		follow the same rule."""
		from quickbooks_integration.mappers.transactions import purchases

		record = {
			"Line": [
				{"DetailType": base.ITEM_EXPENSE, "Amount": 750, base.ITEM_EXPENSE: {}},
				{"DetailType": base.ACCOUNT_EXPENSE, "Amount": 0, base.ACCOUNT_EXPENSE: {}},
			]
		}
		doc = {"items": [{"item_code": ITEM}]}
		purchases.link_purchase_orders(frappe._dict(), record, doc)
		self.assertNotIn("purchase_order", doc["items"][0])
