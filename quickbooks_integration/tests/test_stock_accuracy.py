"""The stock of ERPNext and QuickBooks stays equal: the defects F7, F21 and F29 of the live test."""

import frappe
from frappe.utils import add_days, flt, today

from quickbooks_integration.engine import inbound
from quickbooks_integration.engine.outbound import row_of
from quickbooks_integration.mappers.masters import account as account_mapper
from quickbooks_integration.tests.outbound_case import COGS, CUSTOMER_A, PUMP, VENDOR_A, OutboundTestCase

NOT_BILLED = "stock_received_but_not_billed"


class StockCase(OutboundTestCase):
	def setUp(self):
		super().setUp()
		self.item = self.erp("Item", PUMP)
		self.warehouse = self.connection.default_warehouse or frappe.db.get_value(
			"Warehouse", {"company": self.connection.company, "is_group": 0}, order_by="lft asc"
		)

	def stock(self, item: str | None = None) -> float:
		from erpnext.stock.utils import get_stock_balance

		return flt(get_stock_balance(item or self.item, self.warehouse, today(), "23:59:59"))

	def adjustment(self, qbo_id: str, *lines, date: str | None = None) -> dict:
		return {
			"Id": qbo_id,
			"SyncToken": "0",
			"DocNumber": qbo_id,
			"TxnDate": date or today(),
			"AdjustAccountRef": {"value": COGS},
			"Line": [
				{
					"DetailType": "ItemAdjustmentLineDetail",
					"ItemAdjustmentLineDetail": {"ItemRef": {"value": item}, "QtyDiff": diff},
				}
				for item, diff in lines
			],
		}

	def adjust(self, record: dict) -> str:
		return inbound.process(self.ctx, "InventoryAdjustment", record, sync=True)

	def sales(self, qty: float = 1, **values):
		return self.sales_doc(
			tax=0,
			items=[{"item_code": self.item, "qty": qty, "rate": 20, "warehouse": self.warehouse}],
			**values,
		)

	def purchase(self, **values):
		return self.purchase_doc(
			items=[{"item_code": self.item, "qty": 2, "rate": 10, "warehouse": self.warehouse}], **values
		)


class TestAdjustment(StockCase):
	def test_a_document_of_an_earlier_date_still_changes_the_stock(self):
		"""F29: the adjustment arrives first, then a receipt of the day before."""
		before = self.stock()
		self.assertEqual(self.adjust(self.adjustment("F29-A", (PUMP, 5))), "Synced")
		self.submitted(self.purchase(update_stock=1, set_posting_time=1, posting_date=add_days(today(), -1)))
		self.assertEqual(self.stock(), before + 7)

	def test_an_increase_and_a_decrease_make_two_entries_that_cancel_together(self):
		other = frappe.db.get_value(
			"QuickBooks Record Map",
			{
				"connection": self.connection.name,
				"qbo_entity": "Item",
				"document_name": ("in", frappe.get_all("Item", {"is_stock_item": 1}, pluck="name")),
				"qbo_id": ("!=", PUMP),
			},
			["qbo_id", "document_name"],
		)
		self.assertTrue(other, "the recorded company has one more stock item")
		before = (self.stock(), self.stock(other[1]))
		self.assertEqual(self.adjust(self.adjustment("F29-B", (PUMP, -1), (other[0], 3))), "Synced")
		self.assertEqual((self.stock(), self.stock(other[1])), (before[0] - 1, before[1] + 3))
		row = self.row("InventoryAdjustment", "F29-B")
		self.assertEqual(row.second_document_type, "Stock Entry")
		self.realm.records[("InventoryAdjustment", "F29-B")] = self.adjustment("F29-B")
		row.db_set("payload_hash", None)
		receipt = frappe.get_doc("Stock Entry", row.second_document_name)
		receipt.cancel()
		from quickbooks_integration.engine import push

		self.assertEqual(push.push(row.name, "cancel"), "Synced")
		self.assertEqual(frappe.db.get_value("Stock Entry", row.document_name, "docstatus"), 2)
		self.assertEqual((self.stock(), self.stock(other[1])), before)

	def test_an_edit_replaces_the_entry(self):
		before = self.stock()
		self.adjust(self.adjustment("F29-C", (PUMP, 4)))
		self.adjust({**self.adjustment("F29-C", (PUMP, 6)), "SyncToken": "1"})
		self.assertEqual(self.stock(), before + 6)

	def test_below_zero_goes_to_review(self):
		self.assertEqual(self.adjust(self.adjustment("F29-D", (PUMP, -100000))), "In Review")


class TestInvoiceWithNoStock(StockCase):
	"""F7: QuickBooks moves the stock of each stock item line."""

	def held(self, doc) -> None:
		self.assertEqual(self.push_doc(doc), "In Review")
		self.assertIn("not in ERPNext", row_of(self.connection.name, doc).reason)

	def test_an_invoice_waits_for_its_delivery_note(self):
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_delivery_note

		invoice = self.submitted(self.sales())
		self.held(invoice)
		note = make_delivery_note(invoice.name)
		self.submitted(note)
		self.assertEqual(row_of(self.connection.name, invoice).status, "Queued")
		self.assertEqual(self.push_doc(invoice), "Synced")

	def test_a_bill_waits_for_its_purchase_receipt(self):
		from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import make_purchase_receipt

		bill = self.submitted(self.purchase())
		self.held(bill)
		self.submitted(make_purchase_receipt(bill.name))
		self.assertEqual(self.push_doc(bill), "Synced")

	def test_an_invoice_of_a_delivery_note_goes(self):
		from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

		note = self.submitted(
			frappe.get_doc(
				{
					"doctype": "Delivery Note",
					"company": self.connection.company,
					"customer": self.erp("Customer", CUSTOMER_A),
					"posting_date": today(),
					"items": [{"item_code": self.item, "qty": 1, "rate": 20, "warehouse": self.warehouse}],
					**self.price_fields(),
				}
			)
		)
		invoice = self.submitted(make_sales_invoice(note.name))
		self.assertEqual(self.push_doc(invoice), "Synced")
		# A credit for the price only: the goods do not come back.
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

		credit = make_sales_return(invoice.name)
		credit.update_stock = 0
		self.held(self.submitted(credit))

	def test_an_invoice_that_moves_stock_goes(self):
		self.assertEqual(self.push_doc(self.submitted(self.sales(update_stock=1))), "Synced")


class TestItemReceipts(StockCase):
	"""F21: QuickBooks receives stock on an item receipt, and the bill debits Inventory Offset."""

	def setUp(self):
		super().setUp()
		record = {
			"Id": "990",
			"SyncToken": "0",
			"Name": "Inventory Offset",
			"FullyQualifiedName": "Inventory Offset",
			"Active": True,
			"Classification": "Liability",
			"AccountType": "Other Current Liability",
			"AccountSubType": "OtherCurrentLiabilities",
			"CurrencyRef": {"value": "USD"},
		}
		self.offset = account_mapper.inbound(self.ctx, record, [record]).name

	def bill(self) -> dict:
		return {
			"Id": "F21",
			"SyncToken": "0",
			"DocNumber": "F21",
			"TxnDate": today(),
			"VendorRef": {"value": VENDOR_A},
			"CurrencyRef": {"value": "USD"},
			"TotalAmt": 20,
			"Line": [
				{
					"Id": "1",
					"Amount": 20,
					"DetailType": "ItemBasedExpenseLineDetail",
					"ItemBasedExpenseLineDetail": {"ItemRef": {"value": PUMP}, "Qty": 2, "UnitPrice": 10},
				}
			],
		}

	def test_the_account_turns_the_mode_on_and_a_bill_moves_no_stock(self):
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", self.connection.name, "stock_on_item_receipt"), 1
		)
		self.assertEqual(frappe.db.get_value("Company", self.connection.company, NOT_BILLED), self.offset)
		before = self.stock()
		self.assertEqual(inbound.process(self.ctx, "Bill", self.bill(), sync=True), "Synced")
		doc = frappe.get_doc("Purchase Invoice", self.row("Bill", "F21").document_name)
		self.assertEqual((doc.update_stock, self.stock()), (0, before))
		debit = frappe.db.get_value(
			"GL Entry", {"voucher_no": doc.name, "account": self.offset, "is_cancelled": 0}, "debit"
		)
		self.assertEqual(flt(debit), 20)

	def test_a_bill_of_erpnext_goes_only_when_it_moves_no_stock(self):
		self.connection.reload()
		self.assertEqual(self.push_doc(self.submitted(self.purchase())), "Synced")
		bill = self.submitted(self.purchase(update_stock=1))
		self.assertEqual(self.push_doc(bill), "In Review")
		self.assertIn("item receipt", row_of(self.connection.name, bill).reason)
