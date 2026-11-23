"""Findings 9 and 10 of the video work. A QBO bill made from a purchase order bills the ERPNext
Purchase Order. A QBO vendor credit names no bill, so its debit note has no Return Against."""

import copy

import frappe
from frappe.utils import flt

from quickbooks_integration.engine import inbound
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.tests.test_history import HistoryTestCase

ORDER_MARKER = "QMS-TEST-H14"


class TestBillOrderLink(HistoryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_bill_order_link")
		self.addCleanup(frappe.db.rollback, save_point="qms_bill_order_link")
		self.ctx = MapperContext.for_connection(self.connection)
		self.order_record = self.record("PurchaseOrder", ORDER_MARKER)
		self.order = self.document("PurchaseOrder", self.order_record)

	def bill_from_order(self, qbo_id: str) -> dict:
		"""A bill as QBO makes it from the order: the order's item lines, each with a LinkedTxn to
		its order line, and no tax."""
		lines = [
			{**copy.deepcopy(line), "LinkedTxn": [self.link(line["Id"])]}
			for line in self.order_record["Line"]
			if line.get("DetailType") == "ItemBasedExpenseLineDetail"
		]
		return {
			"Id": qbo_id,
			"SyncToken": "0",
			"DocNumber": f"QMS-PO-BILL-{qbo_id}",
			"TxnDate": self.order_record["TxnDate"],
			"DueDate": self.order_record["TxnDate"],
			"CurrencyRef": self.order_record["CurrencyRef"],
			"VendorRef": self.order_record["VendorRef"],
			"LinkedTxn": [{"TxnId": self.order_record["Id"], "TxnType": "PurchaseOrder"}],
			"Line": lines,
			"TotalAmt": sum(flt(line["Amount"]) for line in lines),
		}

	def link(self, line_id: str) -> dict:
		return {"TxnId": self.order_record["Id"], "TxnType": "PurchaseOrder", "TxnLineId": line_id}

	def test_finding_9_a_bill_from_a_purchase_order_bills_the_order(self):
		record = self.bill_from_order("QMS-PO-BILL-1")
		self.assertEqual(inbound.process(self.ctx, "Bill", record), "Synced")
		invoice = self.document("Bill", record)
		self.assertTrue(invoice.items)
		self.assertEqual({row.purchase_order for row in invoice.items}, {self.order.name})
		order_lines = {row.name for row in self.order.items}
		self.assertTrue(all(row.po_detail in order_lines for row in invoice.items))
		self.assertEqual(flt(frappe.db.get_value("Purchase Order", self.order.name, "per_billed")), 100)

	def test_finding_9_a_bill_with_no_room_on_the_order_posts_unlinked(self):
		"""The order is billed in full by the first bill. A second bill from it still posts, but it
		does not bill the order again: ERPNext would refuse the over-billing."""
		self.assertEqual(inbound.process(self.ctx, "Bill", self.bill_from_order("QMS-PO-BILL-2")), "Synced")
		second = self.bill_from_order("QMS-PO-BILL-3")
		self.assertEqual(inbound.process(self.ctx, "Bill", second), "Synced")
		self.assertFalse(any(row.purchase_order for row in self.document("Bill", second).items))

	def test_finding_10_a_vendor_credit_names_no_bill(self):
		"""QBO keeps no link from a vendor credit to a bill. Its only link is to the bill payment that
		applies it, and test_p5_s09 covers that allocation. The debit note has no Return Against."""
		record = self.record("VendorCredit", "QMS-TEST-H10")
		self.assertEqual({link["TxnType"] for link in record.get("LinkedTxn") or []}, {"BillPayment"})
		debit_note = self.document("VendorCredit", record)
		self.assertEqual((debit_note.is_return, debit_note.return_against), (1, None))
