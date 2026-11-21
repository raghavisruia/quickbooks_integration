"""History import cases on the recorded US data: P5-S17 to P5-S25, and the dimensions (D26).

P5-S20, P5-S22, and P5-S23 change copies of the recorded records, because the sandbox has no
unmapped tax code, no total that differs, and too few records for many slices. The docstrings say so.
"""

import copy

import frappe
from erpnext.accounts.utils import get_balance_on
from frappe.utils import flt

from quickbooks_migrate_sync.engine import inbound
from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.migrate import history
from quickbooks_migrate_sync.migrate.opening_base import OpeningContext
from quickbooks_migrate_sync.reconcile import run as reconcile
from quickbooks_migrate_sync.tests.test_history import HistoryTestCase


class TestHistoryCases(HistoryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_history_case")
		self.addCleanup(frappe.db.rollback, save_point="qms_history_case")

	def record(self, entity: str, marker: str) -> dict:
		return next(r for r in self.data["history"]["records"][entity] if r.get("PrivateNote") == marker)

	def review(self, qbo_id: str):
		return frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": qbo_id}
		)

	def test_p5_s17_one_payment_for_two_invoices_and_a_credit_memo(self):
		"""P5-S17: the payment has three references, and the two invoices and the memo are settled."""
		payment = self.record("Payment", "QMS-TEST-H04")
		doc = frappe.get_doc("Payment Entry", self.row("Payment", payment["Id"]).document_name)
		self.assertEqual(len(doc.references), 3)
		for ref in doc.references:
			self.assertEqual(
				flt(frappe.db.get_value(ref.reference_doctype, ref.reference_name, "outstanding_amount")), 0
			)

	def test_p5_s18_undeposited_funds_and_bank_after_the_deposit(self):
		"""P5-S18: the payment goes to Undeposited Funds, and the deposit takes it to the bank, so
		Undeposited Funds and the bank equal the QBO trial balance as of today."""
		today = self.data["history"]
		ctx = OpeningContext(self.connection, {**today, "opening_date": today["today"]})
		for qbo_id in ("4", "35"):
			account = self.row("Account", qbo_id).document_name
			erpnext = get_balance_on(account, today["today"], company=ctx.company, in_account_currency=False)
			self.assertAlmostEqual(erpnext, today["trial_balance"][qbo_id], places=2)

	def test_p5_s19_a_duplicate_number_gets_a_suffix_and_keeps_the_true_number(self):
		"""P5-S19: the credit memo has the number of an invoice (QMS-H01). Its name gets a suffix, and
		the custom field keeps the QBO number (D25)."""
		invoice = frappe.get_doc(
			"Sales Invoice", self.row("Invoice", self.record("Invoice", "QMS-TEST-H01")["Id"]).document_name
		)
		memo = frappe.get_doc(
			"Sales Invoice",
			self.row("CreditMemo", self.record("CreditMemo", "QMS-TEST-H03")["Id"]).document_name,
		)
		# The site can hold cancelled documents with these names, so the test checks the rule.
		self.assertRegex(invoice.name, r"^QMS-H01(-QB\d+)?$")
		self.assertNotEqual(memo.name, invoice.name)
		# "-QB<n>", not "-<n>", which Frappe gives an amendment (round 1 I8).
		self.assertRegex(memo.name, r"^QMS-H01-QB\d+$")
		self.assertEqual((invoice.qbo_doc_number, memo.qbo_doc_number), ("QMS-H01", "QMS-H01"))

	def test_p5_s20_a_tax_with_no_mapping_holds_the_document_in_review(self):
		"""P5-S20 (a changed copy): with the tax code unmapped, the invoice becomes a review item with
		the category Tax Not Mapped, and no document posts (D21)."""
		record = {
			**copy.deepcopy(self.record("Invoice", "QMS-TEST-H01")),
			"Id": "QMS-S20",
			"DocNumber": "QMS-S20",
		}
		code = record["TxnTaxDetail"]["TxnTaxCodeRef"]["value"]
		frappe.db.set_value(
			"QuickBooks Tax Map",
			{"connection": self.connection.name, "qbo_tax_code_id": code},
			"status",
			"Needs Mapping",
		)
		status = inbound.process(MapperContext.for_connection(self.connection), "Invoice", record)
		self.assertEqual((status, self.review("QMS-S20").category), ("In Review", "Tax Not Mapped"))
		self.assertFalse(frappe.db.exists("Sales Invoice", {"qbo_id": "QMS-S20"}))

	def test_p5_s21_an_unsupported_structure_goes_to_review_with_no_journal(self):
		"""P5-S21: the recorded invoice with a negative quantity line is a review item with the
		category Unsupported Structure. No Journal Entry posts for it (D19)."""
		record = self.record("Invoice", "QMS-TEST-H19")
		item = self.review(record["Id"])
		self.assertEqual(
			(item.category, item.status, flt(item.qbo_total)), ("Unsupported Structure", "Open", 80)
		)
		self.assertFalse(frappe.db.exists("Journal Entry", {"qbo_id": record["Id"]}))
		self.assertFalse(frappe.db.exists("Sales Invoice", {"qbo_id": record["Id"]}))

	def test_p5_s22_a_total_that_differs_goes_to_review_with_the_two_totals(self):
		"""P5-S22 (a changed copy): a QBO total that differs from the mapped total opens a review item
		with the two totals, and no rounding entry posts (D20)."""
		record = {
			**copy.deepcopy(self.record("Invoice", "QMS-TEST-H02")),
			"Id": "QMS-S22",
			"DocNumber": "QMS-S22",
			"TotalAmt": 100.01,
		}
		status = inbound.process(MapperContext.for_connection(self.connection), "Invoice", record)
		item = self.review("QMS-S22")
		self.assertEqual(
			(status, item.category, flt(item.qbo_total), flt(item.erpnext_total)),
			("In Review", "Total Mismatch", 100.01, 100),
		)
		self.assertFalse(frappe.db.exists("Sales Invoice", {"qbo_id": "QMS-S22"}))
		self.assertFalse(frappe.db.exists("Journal Entry", {"qbo_id": "QMS-S22"}))

	def test_p5_s23_the_import_runs_in_batches_in_date_order_and_continues(self):
		"""P5-S23 (changed copies): five invoices in slices of two. Each slice says that more remain, a
		stop after a slice loses nothing, and the import posts each record once in date order."""
		base = self.record("Invoice", "QMS-TEST-H02")
		records = [
			{
				**copy.deepcopy(base),
				"Id": f"QMS-S23-{n}",
				"DocNumber": f"QMS-S23-{n}",
				"TxnDate": f"2026-11-{19 - n:02d}",
			}
			for n in range(5)
		]
		data = {**self.data, "history": {**self.data["history"], "records": {"Invoice": records}}}
		slices = []
		while True:
			ctx = OpeningContext(self.connection, data)
			made = history.run(ctx, 2)
			slices.append(len(made))
			if not ctx.more:
				break
		self.assertEqual(slices, [2, 2, 1])
		names = frappe.get_all(
			"Sales Invoice",
			filters={"qbo_id": ("like", "QMS-S23-%")},
			order_by="creation asc",
			pluck="posting_date",
		)
		self.assertEqual([str(d) for d in names], sorted(str(d) for d in names))
		self.assertEqual(
			history.run(OpeningContext(self.connection, data)), [], "a second run creates nothing"
		)

	def test_p5_s24_ledger_and_parties_pass_as_of_today(self):
		"""P5-S24: after the history import, R2 and R3 pass as of today. The invoice in review is an
		explained difference on its customer, its receivable, and its income account."""
		outcome = reconcile.run(self.connection.name, self.data, self.masters, raise_on_fail=False)
		failed = {
			c["check"]: [r for r in c["rows"] if not r["ok"]][:3]
			for c in outcome["checks"]
			if c["result"] != "PASS"
		}
		self.assertEqual(outcome["result"], "PASS", failed)
		parties = next(c for c in outcome["checks"] if c["check"] == "R3 today")
		explained = [r for r in parties["rows"] if r["in_review"]]
		self.assertEqual([(r["in_review"], r["difference"]) for r in explained], [(80, 0)])

	def test_p5_s25_an_invoice_of_a_stock_item_reduces_the_stock(self):
		"""P5-S25: the invoice of two pumps takes two from the stock, and R4 as of today passes."""
		invoice = self.row("Invoice", self.record("Invoice", "QMS-TEST-H01")["Id"]).document_name
		moved = sum(
			frappe.get_all(
				"Stock Ledger Entry", filters={"voucher_no": invoice, "is_cancelled": 0}, pluck="actual_qty"
			)
		)
		self.assertEqual(flt(moved), -2)
		outcome = reconcile.run(self.connection.name, self.data, self.masters, raise_on_fail=False)
		self.assertEqual(next(c for c in outcome["checks"] if c["check"] == "R4 today")["result"], "PASS")

	def test_p5_a_line_class_maps_to_its_cost_center(self):
		"""D26 (a changed copy): the sandbox has no class tracking, so the test adds a mapped class to a
		copy of a recorded invoice line. The line gets the Cost Center of the class."""
		from quickbooks_migrate_sync.engine import record_map

		center = frappe.get_doc(
			{
				"doctype": "Cost Center",
				"cost_center_name": "QMS-TEST Class",
				"company": self.connection.company,
				"parent_cost_center": frappe.db.get_value(
					"Cost Center", {"company": self.connection.company, "is_group": 1}
				),
			}
		).insert()
		record_map.store(
			self.connection.name, "Class", {"Id": "QMS-CLASS"}, "Synced", "Cost Center", center.name
		)
		record = {
			**copy.deepcopy(self.record("Invoice", "QMS-TEST-H02")),
			"Id": "QMS-DIM",
			"DocNumber": "QMS-DIM",
		}
		record["Line"][0]["SalesItemLineDetail"]["ClassRef"] = {"value": "QMS-CLASS"}
		self.assertEqual(
			inbound.process(MapperContext.for_connection(self.connection), "Invoice", record), "Synced"
		)
		doc = frappe.get_doc("Sales Invoice", {"qbo_id": "QMS-DIM"})
		self.assertEqual(doc.items[0].cost_center, center.name)

	def test_r6_a_second_history_run_creates_nothing(self):
		"""R6: a second run of the history step creates 0 documents."""
		self.assertEqual(history.run(OpeningContext(self.connection, self.data)), [])

	def test_p5_s23_the_migrate_card_has_one_row_for_each_step_in_order(self):
		"""P5-S23 (screen check fault): a second chain adds runs, but the card has one row for each
		step, in step order, with the totals of its runs and the count in review."""
		from quickbooks_migrate_sync.migrate.opening import run_step
		from quickbooks_migrate_sync.migrate.opening_jobs import opening_totals

		run_step(self.connection, self.data, "history")
		rows = opening_totals(self.connection)
		self.assertEqual(
			[r["step"] for r in rows],
			[f"opening:{s}" for s in ("ledger", "invoices", "bills", "parties", "stock", "history")],
		)
		history_row = rows[-1]
		self.assertEqual((history_row["records_created"], history_row["records_in_review"]), (21, 1))
