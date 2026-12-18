"""History import on the recorded US data: P5-S01 to P5-S25.

The class maps the recorded US masters into a test company, runs the opening steps as of the
recorded opening date (2026-10-31), then imports the recorded history: the transactions after
that date, which tests/seed_history.py made in the US sandbox.
"""

import frappe
from frappe.utils import flt

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.api.transport import set_transport
from quickbooks_integration.engine import record_map
from quickbooks_integration.migrate.history_data import read_history
from quickbooks_integration.migrate.masters import read_data, run_masters
from quickbooks_integration.migrate.opening import run_step
from quickbooks_integration.migrate.opening_data import read_opening
from quickbooks_integration.tests.replay import ReplayTransport
from quickbooks_integration.tests.scenarios import RECORDED_OPENING_DATE, RECORDED_TODAY, RECORDED_YEAR_START
from quickbooks_integration.tests.test_masters import US_REALM, make_company, masters_connection
from quickbooks_integration.tests.utils import ReplayTestCase

COMPANY = "QMS History Co"
FIXTURES = (("US", "masters"), ("US", "opening"), ("US", "history"))


class HistoryTestCase(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "QMSH")
		set_transport(ReplayTransport.from_fixtures(*FIXTURES))
		cls.connection = masters_connection(
			US_REALM, COMPANY, cutover_date=RECORDED_TODAY, history_start_date="2026-11-01"
		)
		temp = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Temporary", "is_group": 0}
		)
		cls.connection.db_set({"temporary_opening_account": temp, "stock_value_tolerance": 1})
		client = QuickBooksClient(cls.connection)
		cls.masters = read_data(client)
		run_masters(cls.connection, cls.masters)
		cls.data = read_opening(client, RECORDED_OPENING_DATE, RECORDED_YEAR_START)
		cls.data["history"] = read_history(client, RECORDED_OPENING_DATE, RECORDED_TODAY, RECORDED_YEAR_START)
		cls.connection.reload()
		for step in ("ledger", "invoices", "bills", "parties", "stock", "history"):
			cls.last_run = run_step(cls.connection, cls.data, step)[0]

	def setUp(self):
		super().setUp()
		self.transport = ReplayTransport.from_fixtures(*FIXTURES)
		set_transport(self.transport)

	def row(self, entity: str, qbo_id: str):
		return record_map.find(self.connection.name, entity, qbo_id)

	def record(self, entity: str, marker: str) -> dict:
		"""The recorded history record with this PrivateNote marker (tests/seed_history.py)."""
		records = self.data["history"]["records"][entity]
		return next(r for r in records if r.get("PrivateNote") == marker or r["Id"] == marker)

	def document(self, entity: str, record: dict):
		row = self.row(entity, record["Id"])
		self.assertEqual(row.status, "Synced", row.reason)
		return frappe.get_doc(row.document_type, row.document_name)

	def assert_posted(
		self, entity: str, marker: str, doctype: str, total_field: str = "grand_total", sign: int = 1
	):
		record = self.record(entity, marker)
		doc = self.document(entity, record)
		self.assertEqual((doc.doctype, doc.docstatus, doc.qbo_id), (doctype, 1, record["Id"]))
		date_field = "transaction_date" if doctype in ("Quotation", "Purchase Order") else "posting_date"
		self.assertEqual(str(doc.get(date_field)), record["TxnDate"])
		if total_field:
			self.assertAlmostEqual(
				sign * flt(doc.get(total_field)),
				flt(record.get("TotalAmt") or record.get("Amount")),
				places=2,
			)
		return record, doc


class TestHistoryEntities(HistoryTestCase):
	"""P5-S01 to P5-S16: one recorded record of each D27 entity becomes its ERPNext document."""

	def test_p5_s01_invoice_becomes_a_sales_invoice_with_its_tax(self):
		record, doc = self.assert_posted("Invoice", "QMS-TEST-H01", "Sales Invoice")
		self.assertEqual(doc.customer, self.mapped("Customer", record["CustomerRef"]["value"]))
		self.assertAlmostEqual(
			flt(doc.total_taxes_and_charges), flt(record["TxnTaxDetail"]["TotalTax"]), places=2
		)
		self.assertEqual(doc.update_stock, 1, "a stock item on the invoice moves the stock")
		self.assertEqual(str(doc.due_date), record["DueDate"])

	def test_p5_s02_sales_receipt_becomes_an_invoice_and_its_payment(self):
		record, doc = self.assert_posted("SalesReceipt", "QMS-TEST-H06", "Sales Invoice")
		row = self.row("SalesReceipt", record["Id"])
		payment = frappe.get_doc(row.second_document_type, row.second_document_name)
		self.assertEqual((payment.payment_type, payment.references[0].reference_name), ("Receive", doc.name))
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", doc.name, "outstanding_amount")), 0)

	def test_p5_s03_credit_memo_becomes_a_return_with_no_original(self):
		_record, doc = self.assert_posted("CreditMemo", "QMS-TEST-H03", "Sales Invoice", sign=-1)
		self.assertEqual((doc.is_return, doc.return_against), (1, None))

	def test_p5_s04_refund_receipt_becomes_a_return_and_a_paid_refund(self):
		record, doc = self.assert_posted("RefundReceipt", "QMS-TEST-H07", "Sales Invoice", sign=-1)
		payment = frappe.get_doc(
			"Payment Entry", self.row("RefundReceipt", record["Id"]).second_document_name
		)
		self.assertEqual(
			(doc.is_return, payment.payment_type, flt(payment.paid_amount)),
			(1, "Pay", flt(record["TotalAmt"])),
		)

	def test_p5_s05_payment_becomes_a_payment_entry(self):
		record, doc = self.assert_posted("Payment", "QMS-TEST-H04", "Payment Entry", "paid_amount")
		self.assertEqual(
			(doc.payment_type, doc.party),
			("Receive", self.mapped("Customer", record["CustomerRef"]["value"])),
		)

	def test_p5_s06_estimate_becomes_a_quotation(self):
		record, doc = self.assert_posted("Estimate", "QMS-TEST-H08", "Quotation")
		self.assertEqual(doc.party_name, self.mapped("Customer", record["CustomerRef"]["value"]))

	def test_p5_s07_bill_becomes_a_purchase_invoice_with_item_and_account_lines(self):
		record, doc = self.assert_posted("Bill", "QMS-TEST-H09", "Purchase Invoice")
		self.assertEqual(
			(doc.supplier, doc.update_stock), (self.mapped("Vendor", record["VendorRef"]["value"]), 1)
		)
		office = next(
			r for r in doc.items if not frappe.get_cached_value("Item", r.item_code, "is_stock_item")
		)
		self.assertEqual(office.expense_account, self.mapped("Account", "15"))

	def test_p5_s08_vendor_credit_becomes_a_purchase_return(self):
		_record, doc = self.assert_posted("VendorCredit", "QMS-TEST-H10", "Purchase Invoice", sign=-1)
		self.assertEqual(doc.is_return, 1)

	def test_p5_s09_bill_payment_becomes_a_payment_entry_with_the_vendor_credit(self):
		_record, doc = self.assert_posted("BillPayment", "QMS-TEST-H11", "Payment Entry", "paid_amount")
		allocated = sorted(flt(r.allocated_amount) for r in doc.references)
		self.assertEqual((doc.payment_type, allocated), ("Pay", [-5, 120]))

	def test_p5_s10_purchase_with_a_vendor_and_items_is_a_paid_invoice_else_a_journal(self):
		_record, doc = self.assert_posted("Purchase", "QMS-TEST-H12", "Purchase Invoice")
		self.assertEqual((doc.is_paid, flt(doc.outstanding_amount)), (1, 0))
		record = self.record("Purchase", "QMS-TEST-H13")
		self.assertEqual(self.document("Purchase", record).doctype, "Journal Entry")
		credit = self.record("Purchase", "139")
		entry = self.document("Purchase", credit)
		card = next(r for r in entry.accounts if r.account == self.mapped("Account", "41"))
		self.assertEqual(flt(card.debit_in_account_currency), 900, "a card credit reverses the signs")

	def test_p5_s11_purchase_order_becomes_a_purchase_order(self):
		self.assert_posted("PurchaseOrder", "QMS-TEST-H14", "Purchase Order")

	def test_p5_s12_journal_entry_becomes_a_journal_entry(self):
		_record, doc = self.assert_posted("JournalEntry", "QMS-TEST-H15", "Journal Entry", total_field=None)
		self.assertEqual((flt(doc.total_debit), flt(doc.total_credit)), (25, 25))

	def test_p5_s13_deposit_moves_the_payment_out_of_undeposited_funds(self):
		record, doc = self.assert_posted("Deposit", "QMS-TEST-H05", "Journal Entry", total_field=None)
		bank = next(r for r in doc.accounts if r.account == self.mapped("Account", "35"))
		self.assertAlmostEqual(flt(bank.debit_in_account_currency), flt(record["TotalAmt"]), places=2)

	def test_p5_s14_transfer_becomes_an_internal_transfer(self):
		_record, doc = self.assert_posted("Transfer", "QMS-TEST-H16", "Payment Entry", "paid_amount")
		self.assertEqual(doc.payment_type, "Internal Transfer")

	def test_p5_s15_credit_card_payment_moves_money_to_the_card(self):
		"""P5-S15: a CreditCardPayment is an Internal Transfer from the bank to the card (SPEC 6.2)."""
		record = self.record("CreditCardPayment", "161")
		doc = self.document("CreditCardPayment", record)
		self.assertEqual(
			(doc.payment_type, doc.paid_from, doc.paid_to, flt(doc.paid_amount)),
			("Internal Transfer", self.mapped("Account", "35"), self.mapped("Account", "41"), 20),
		)

	def test_p5_s16_inventory_adjustment_becomes_a_stock_entry(self):
		from erpnext.stock.utils import get_stock_balance

		record = self.record("InventoryAdjustment", "QMS-TEST-H18")
		doc = self.document("InventoryAdjustment", record)
		item = self.mapped("Item", "11")
		row = doc.items[0]
		self.assertEqual((doc.doctype, doc.docstatus, doc.purpose), ("Stock Entry", 1, "Material Issue"))
		self.assertEqual(flt(row.qty), 1)
		warehouse = row.s_warehouse
		before = get_stock_balance(item, warehouse, record["TxnDate"], "23:59:58")
		after = get_stock_balance(item, warehouse, record["TxnDate"], "23:59:59")
		self.assertEqual(flt(after), flt(before) - 1)

	def mapped(self, entity: str, qbo_id: str):
		return frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": entity, "qbo_id": qbo_id},
			"document_name",
		)
