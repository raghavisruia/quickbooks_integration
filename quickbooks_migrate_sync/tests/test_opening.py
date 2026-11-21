"""Opening balances on the recorded US data: P4-S01 to P4-S04, P4-S08 to P4-S13.

The class maps the recorded US masters into a test company, then runs the opening steps with
the recorded opening data (opening date 2026-10-31). Each test checks one scenario.
"""

import copy

import frappe
from frappe.utils import flt

from quickbooks_migrate_sync.api.client import QuickBooksClient
from quickbooks_migrate_sync.api.transport import set_transport
from quickbooks_migrate_sync.migrate.masters import read_data, run_masters
from quickbooks_migrate_sync.migrate.opening import run_opening
from quickbooks_migrate_sync.migrate.opening_data import read_opening
from quickbooks_migrate_sync.reconcile import run as reconcile
from quickbooks_migrate_sync.tests.replay import ReplayTransport
from quickbooks_migrate_sync.tests.scenarios import RECORDED_OPENING_DATE, RECORDED_YEAR_START
from quickbooks_migrate_sync.tests.test_masters import US_REALM, make_company, masters_connection
from quickbooks_migrate_sync.tests.utils import ReplayTestCase

COMPANY = "QMS Opening Co"


class OpeningTestCase(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "QMSO")
		set_transport(ReplayTransport.from_fixtures(("US", "masters"), ("US", "opening")))
		cls.connection = masters_connection(US_REALM, COMPANY, cutover_date=RECORDED_OPENING_DATE)
		temp = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Temporary", "is_group": 0}
		)
		cls.connection.db_set({"temporary_opening_account": temp, "stock_value_tolerance": 1})
		client = QuickBooksClient(cls.connection)
		cls.masters = read_data(client)
		run_masters(cls.connection, cls.masters)
		cls.data = read_opening(client, RECORDED_OPENING_DATE, RECORDED_YEAR_START)
		cls.connection.reload()
		cls.runs = {r.step: r for r in run_opening(cls.connection, cls.data)}

	def setUp(self):
		super().setUp()
		set_transport(ReplayTransport.from_fixtures(("US", "masters"), ("US", "opening")))

	def outcome(self, data=None):
		return reconcile.run(self.connection.name, data or self.data, self.masters, raise_on_fail=False)

	def open_balance(self, kind: str, qbo_id: str) -> float:
		"""The open balance on the opening date in the QBO aged report (SPEC 7.5)."""
		side = "receivable" if kind == "invoices" else "payable"
		return flt(next(r["open_balance"] for r in self.data[side] if r["type_id"] == qbo_id))

	def check(self, outcome, name):
		return next(c for c in outcome["checks"] if c["check"] == name)


class TestOpening(OpeningTestCase):
	def test_p4_s01_balance_sheet_accounts_equal_the_trial_balance(self):
		"""P4-S01: each balance sheet account equals the QBO trial balance as of the opening date."""
		r2 = self.check(self.outcome(), "R2")
		bad = [r for r in r2["rows"] if not r["ok"]]
		self.assertEqual(bad, [])

	def test_p4_s02_income_and_expense_accounts_hold_the_year_to_date(self):
		"""P4-S02: with an opening date in the year, each income and expense account has its year to date (D7)."""
		entry = frappe.get_doc(
			"Journal Entry", {"qbo_connection": self.connection.name, "qbo_id": "opening-ytd"}
		)
		self.assertEqual(entry.is_opening, "No")
		roots = {
			frappe.db.get_value("Account", r.account, "root_type")
			for r in entry.accounts
			if r.account != self.connection.temporary_opening_account
		}
		self.assertTrue(roots <= {"Income", "Expense"})

	def test_p4_s03_each_open_invoice_and_bill_is_an_opening_invoice(self):
		"""P4-S03: each open invoice and bill has its number, dates, item lines, and outstanding = QBO balance."""
		for key, entity, doctype in (
			("invoices", "Invoice", "Sales Invoice"),
			("bills", "Bill", "Purchase Invoice"),
		):
			for record in self.data[key]:
				name = frappe.db.get_value(
					"QuickBooks Record Map",
					{"connection": self.connection.name, "qbo_entity": entity, "qbo_id": record["Id"]},
					"document_name",
				)
				doc = frappe.get_doc(doctype, name)
				self.assertEqual(
					(doc.is_opening, doc.docstatus, doc.qbo_doc_number), ("Yes", 1, record.get("DocNumber"))
				)
				self.assertEqual(str(doc.posting_date), record["TxnDate"])
				self.assertAlmostEqual(
					flt(doc.outstanding_amount), self.open_balance(key, record["Id"]), places=2
				)
				item_lines = [
					ln
					for ln in record["Line"]
					if ln.get("DetailType") in ("SalesItemLineDetail", "ItemBasedExpenseLineDetail")
				]
				self.assertEqual(len([i for i in doc.items if i.item_code]), len(item_lines))

	def test_p4_s04_a_part_paid_invoice_is_reduced_to_its_balance(self):
		"""P4-S04: a part-paid invoice keeps its item lines, and a reduction brings it to the QBO balance."""
		part = [r for r in self.data["invoices"] if flt(r["Balance"]) < flt(r["TotalAmt"])]
		self.assertTrue(part, "the recorded US data has a part-paid invoice")
		name = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": "Invoice", "qbo_id": part[0]["Id"]},
			"document_name",
		)
		doc = frappe.get_doc("Sales Invoice", name)
		# ERPNext refuses negative rates, so the reduction is a discount on the grand total.
		self.assertTrue(all(i.item_code for i in doc.items), "the original item lines stay")
		lines = sum(
			flt(ln["Amount"]) for ln in part[0]["Line"] if ln.get("DetailType") == "SalesItemLineDetail"
		)
		self.assertAlmostEqual(
			flt(doc.discount_amount), lines - self.open_balance("invoices", part[0]["Id"]), places=2
		)
		self.assertAlmostEqual(
			flt(doc.outstanding_amount), self.open_balance("invoices", part[0]["Id"]), places=2
		)

	def test_p4_s08_stock_reconciliation_sets_quantity_and_rate(self):
		"""P4-S08: the Stock Reconciliation sets the quantity and rate of each stock item (D13, D14)."""
		doc = frappe.get_doc(
			"Stock Reconciliation", {"qbo_connection": self.connection.name, "qbo_id": "opening-stock"}
		)
		by_item = {r.item_code: r for r in doc.items}
		for qbo_id, (qty, value) in self.data["inventory"].items():
			item = frappe.db.get_value(
				"QuickBooks Record Map",
				{"connection": self.connection.name, "qbo_entity": "Item", "qbo_id": qbo_id},
				"document_name",
			)
			self.assertEqual(flt(by_item[item].qty), qty)
			self.assertAlmostEqual(flt(by_item[item].valuation_rate), value / qty, places=4)
		self.assertEqual(self.check(self.outcome(), "R4")["result"], "PASS")

	def test_p4_s09_the_temporary_opening_account_is_zero(self):
		"""P4-S09 (R5): the temporary opening account has a zero balance after all steps."""
		self.assertEqual(self.check(self.outcome(), "R5")["result"], "PASS")

	def test_p4_s10_checks_r2_r3_r4_pass_on_the_recorded_us_data(self):
		"""P4-S10: checks R2, R3, and R4 pass on the recorded US data, and the result is PASS."""
		outcome = self.outcome()
		failed = {
			c["check"]: [r for r in c["rows"] if not r["ok"]][:5]
			for c in outcome["checks"]
			if c["result"] != "PASS"
		}
		self.assertEqual(outcome["result"], "PASS", failed)

	def test_p4_s11_one_wrong_balance_fails_and_names_the_account(self):
		"""P4-S11: a changed fixture with one wrong balance makes the reconciliation fail and name the account."""
		data = copy.deepcopy(self.data)
		qbo_id = next(iter(data["trial_balance"]))
		data["trial_balance"][qbo_id] += 10
		outcome = self.outcome(data)
		self.assertEqual(outcome["result"], "FAIL")
		account = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": "Account", "qbo_id": qbo_id},
			"document_name",
		)
		bad = [r for r in self.check(outcome, "R2")["rows"] if not r["ok"]]
		self.assertEqual([r["account"] for r in bad], [account])
		with self.assertRaises(reconcile.ReconciliationFailed):
			reconcile.run(self.connection.name, data, self.masters)

	def test_p4_s12_a_second_run_creates_no_document(self):
		"""P4-S12: a second run of each opening step creates 0 documents."""
		runs = run_opening(self.connection, self.data)
		self.assertEqual(sum(r.records_created for r in runs), 0)

	def test_p4_s13_sync_mode_only_after_a_pass(self):
		"""P4-S13: the mode can change to One-way Sync only after a PASS."""
		doc = frappe.get_doc("QuickBooks Connection", self.connection.name)
		doc.flags.qbo_step = True
		doc.db_set({"migration_complete": 1, "reconciled": 0})
		doc.reload()
		doc.mode = "One-way Sync"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.outcome()
		doc.reload()
		self.assertEqual(doc.reconciled, 1)
		doc.mode = "One-way Sync"
		doc.flags.qbo_step = True
		doc.save()
