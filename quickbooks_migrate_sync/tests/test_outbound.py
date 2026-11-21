"""Phase 7: each outbound document type becomes its QBO record (P7-S01 to P7-S14)."""

import frappe
from frappe.utils import today

from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.tests.outbound_case import (
	CHECKING,
	COGS,
	OFFICE,
	PUMP,
	SAVINGS,
	OutboundTestCase,
)


class TestOutbound(OutboundTestCase):
	def assert_sent(self, doc, entity: str, total: float, tax: float | None = None) -> dict:
		status = self.push_doc(doc)
		row = row_of(self.connection.name, doc)
		self.assertEqual(status, "Synced", row.reason)
		self.assertEqual(row.qbo_entity, entity)
		record = self.qbo_record(doc)
		if total is not None:
			self.assertEqual(round(record["TotalAmt"], 2), total)
		if tax is not None:
			self.assertEqual(record["TxnTaxDetail"]["TotalTax"], tax)
		self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "qbo_sync_status"), "Synced")
		self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "qbo_id"), record["Id"])
		return record

	def test_p7_s01_a_sales_invoice_becomes_an_invoice_with_equal_totals_and_tax(self):
		"""P7-S01: the submitted Sales Invoice becomes a QBO Invoice; the total and the tax are equal,
		and the ERPNext tax goes as an override (D35)."""
		doc = self.submitted(self.sales_doc())
		record = self.assert_sent(doc, "Invoice", 108.88, 8.88)
		self.assertEqual(record["DocNumber"], doc.name[:21])
		self.assertEqual(record["Line"][0]["SalesItemLineDetail"]["TaxCodeRef"]["value"], "TAX")

	def test_p7_s02_a_pos_invoice_becomes_a_sales_receipt(self):
		"""P7-S02: a POS Sales Invoice is paid at once, so it becomes a QBO SalesReceipt with the
		deposit account of its payment."""
		doc = self.sales_doc(is_pos=1)
		doc.append(
			"payments", {"mode_of_payment": "Cash", "account": self.account(CHECKING), "amount": 108.88}
		)
		record = self.assert_sent(self.submitted(doc), "SalesReceipt", 108.88, 8.88)
		self.assertEqual(record["DepositToAccountRef"]["value"], CHECKING)

	def test_p7_s03_a_sales_return_becomes_a_credit_memo(self):
		"""P7-S03: a return with no POS payment becomes a QBO CreditMemo with positive amounts."""
		doc = self.sales_doc(is_return=1, tax=-8.88)
		doc.items[0].qty = -2
		record = self.assert_sent(self.submitted(doc), "CreditMemo", 108.88, 8.88)
		self.assertEqual(record["Line"][0]["SalesItemLineDetail"]["Qty"], 2)

	def test_p7_s04_a_pos_return_becomes_a_refund_receipt(self):
		"""P7-S04: a POS return becomes a QBO RefundReceipt from the account of its payment."""
		doc = self.sales_doc(is_return=1, is_pos=1, tax=-8.88)
		doc.items[0].qty = -2
		doc.append(
			"payments", {"mode_of_payment": "Cash", "account": self.account(CHECKING), "amount": -108.88}
		)
		record = self.assert_sent(self.submitted(doc), "RefundReceipt", 108.88, 8.88)
		self.assertEqual(record["DepositToAccountRef"]["value"], CHECKING)

	def test_p7_s05_a_received_payment_becomes_a_payment_linked_to_its_invoice(self):
		"""P7-S05: a Payment Entry (Receive) becomes a QBO Payment; the line links the QBO invoice."""
		invoice = self.submitted(self.sales_doc())
		self.assert_sent(invoice, "Invoice", 108.88)
		payment = self.payment_for("Sales Invoice", invoice.name)
		payment.paid_to = self.account(CHECKING)
		payment = self.submitted(payment)
		record = self.assert_sent(payment, "Payment", 108.88)
		self.assertEqual(
			record["Line"][0]["LinkedTxn"][0], {"TxnId": self.qbo_record(invoice)["Id"], "TxnType": "Invoice"}
		)

	def test_p7_s06_a_quotation_becomes_an_estimate(self):
		"""P7-S06: a submitted Quotation becomes a QBO Estimate with the tax override."""
		doc = self.sales_doc("Quotation", quotation_to="Customer")
		self.assert_sent(self.submitted(doc), "Estimate", 108.88, 8.88)

	def test_p7_s07_a_purchase_invoice_becomes_a_bill(self):
		"""P7-S07: a Purchase Invoice becomes a QBO Bill with the same total."""
		self.assert_sent(self.submitted(self.purchase_doc()), "Bill", 40)

	def test_p7_s08_a_purchase_return_becomes_a_vendor_credit(self):
		"""P7-S08: a purchase return becomes a QBO VendorCredit with positive amounts."""
		doc = self.purchase_doc(is_return=1)
		doc.items[0].qty = -1
		self.assert_sent(self.submitted(doc), "VendorCredit", 40)

	def test_p7_s09_a_paid_supplier_payment_becomes_a_bill_payment(self):
		"""P7-S09: a Payment Entry (Pay) becomes a QBO BillPayment by check, linked to its bill."""
		bill = self.submitted(self.purchase_doc())
		self.assert_sent(bill, "Bill", 40)
		payment = self.payment_for("Purchase Invoice", bill.name)
		payment.paid_from = self.account(CHECKING)
		record = self.assert_sent(self.submitted(payment), "BillPayment", 40)
		self.assertEqual(record["CheckPayment"]["BankAccountRef"]["value"], CHECKING)
		self.assertEqual(record["Line"][0]["LinkedTxn"][0]["TxnType"], "Bill")

	def test_p7_s10_a_paid_purchase_invoice_becomes_a_purchase(self):
		"""P7-S10: a paid Purchase Invoice becomes a QBO Purchase from its bank account."""
		doc = self.purchase_doc(
			is_paid=1, cash_bank_account=self.account(CHECKING), mode_of_payment="Cash", paid_amount=40
		)
		record = self.assert_sent(self.submitted(doc), "Purchase", 40)
		self.assertEqual((record["AccountRef"]["value"], record["EntityRef"]["type"]), (CHECKING, "Vendor"))

	def test_p7_s11_a_purchase_order_becomes_a_purchase_order(self):
		"""P7-S11: a submitted Purchase Order becomes a QBO PurchaseOrder."""
		self.assert_sent(self.submitted(self.purchase_doc("Purchase Order")), "PurchaseOrder", 40)

	def test_p7_s12_a_journal_entry_becomes_a_journal_entry(self):
		"""P7-S12: a Journal Entry becomes a QBO JournalEntry with a debit and a credit line."""
		doc = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": today(),
				"accounts": [
					{"account": self.account(OFFICE), "debit_in_account_currency": 25},
					{"account": self.account(CHECKING), "credit_in_account_currency": 25},
				],
			}
		)
		record = self.assert_sent(self.submitted(doc), "JournalEntry", None)
		sides = [line["JournalEntryLineDetail"]["PostingType"] for line in record["Line"]]
		self.assertEqual(sides, ["Debit", "Credit"])

	def test_p7_s13_an_internal_transfer_becomes_a_transfer(self):
		"""P7-S13: a Payment Entry (Internal Transfer) becomes a QBO Transfer between the two accounts."""
		doc = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Internal Transfer",
				"company": self.connection.company,
				"posting_date": today(),
				"paid_from": self.account(CHECKING),
				"paid_to": self.account(SAVINGS),
				"paid_amount": 15,
				"received_amount": 15,
				"reference_no": "QMS-TEST",
				"reference_date": today(),
			}
		)
		record = self.assert_sent(self.submitted(doc), "Transfer", None)
		self.assertEqual(
			(record["FromAccountRef"]["value"], record["ToAccountRef"]["value"], record["Amount"]),
			(CHECKING, SAVINGS, 15),
		)

	def test_p7_s14_a_stock_reconciliation_becomes_an_inventory_adjustment(self):
		"""P7-S14: a Stock Reconciliation (US) becomes a QBO InventoryAdjustment of the quantity change."""
		from erpnext.stock.utils import get_stock_balance

		item = self.erp("Item", PUMP)
		warehouse = self.connection.default_warehouse or frappe.db.get_value(
			"Warehouse", {"company": self.connection.company, "is_group": 0}
		)
		current = get_stock_balance(item, warehouse, today())
		doc = frappe.get_doc(
			{
				"doctype": "Stock Reconciliation",
				"company": self.connection.company,
				"posting_date": today(),
				"purpose": "Stock Reconciliation",
				"expense_account": self.account(COGS),
				"items": [
					{"item_code": item, "warehouse": warehouse, "qty": current + 1, "valuation_rate": 10}
				],
			}
		)
		record = self.assert_sent(self.submitted(doc), "InventoryAdjustment", None)
		self.assertEqual(record["Line"][0]["ItemAdjustmentLineDetail"]["QtyDiff"], 1)
