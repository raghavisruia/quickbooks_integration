"""History payments: opening entries, zero payments, closed periods, voids, and transfers (phase 5
review round 3). The tests change copies of the recorded records. Their docstrings say how."""

import copy
import unittest
from unittest.mock import patch

import frappe
from erpnext.accounts.utils import get_balance_on
from frappe.utils import flt

from quickbooks_integration.engine import inbound
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.mappers.transactions.applied import without_skipped
from quickbooks_integration.migrate import opening_parties
from quickbooks_integration.migrate.opening_base import OpeningContext
from quickbooks_integration.tests.test_history import HistoryTestCase

CUSTOMER = "3"
APPLIED = "quickbooks_integration.mappers.transactions.applied"


class TestHistoryPayments(HistoryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_history_payments")
		self.addCleanup(frappe.db.rollback, save_point="qms_history_payments")
		self.ctx = MapperContext.for_connection(self.connection)
		self.party = self.row("Customer", CUSTOMER).document_name

	def copy_of(self, entity: str, marker: str, **values) -> dict:
		record = next(r for r in self.data["history"]["records"][entity] if r.get("PrivateNote") == marker)
		return {**copy.deepcopy(record), **values}

	def opening(self, qbo_type: str, qbo_id: str, balance: float) -> None:
		row = {
			"type": qbo_type,
			"type_id": qbo_id,
			"party_id": CUSTOMER,
			"open_balance": balance,
			"date": "2026-10-20",
		}
		ctx = OpeningContext(self.connection, {**self.data, "receivable": [row], "payable": []})
		self.assertEqual(len(opening_parties.run(ctx)), 1)

	def invoice(self, qbo_id: str) -> dict:
		record = self.copy_of("Invoice", "QMS-TEST-H02", Id=qbo_id, DocNumber=qbo_id)
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "Synced")
		return record

	def payment(self, qbo_id: str, total: float, lines: list) -> dict:
		record = self.copy_of("Payment", "QMS-TEST-H04", Id=qbo_id, TotalAmt=total)
		record["Line"] = [
			{"Amount": amount, "LinkedTxn": [{"TxnId": txn, "TxnType": kind}]} for kind, txn, amount in lines
		]
		return record

	def balance(self) -> float:
		return get_balance_on(party_type="Customer", party=self.party, company=self.connection.company)

	def test_a_payment_of_an_opening_journal_entry_references_it(self):
		"""Round 3 B1: a QBO journal entry that the customer owed on the opening date is an opening
		Journal Entry. A later payment of it references that entry and settles it."""
		self.opening("Journal Entry", "QMS-OJE", 40)
		record = self.payment("QMS-PAY-JE", 40, [("JournalEntry", "QMS-OJE", 40)])
		status = inbound.process(self.ctx, "Payment", record)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-PAY-JE").reason)
		doc = frappe.get_doc("Payment Entry", self.row("Payment", "QMS-PAY-JE").document_name)
		self.assertEqual(
			[(r.reference_doctype, flt(r.allocated_amount)) for r in doc.references], [("Journal Entry", 40)]
		)

	def test_a_zero_payment_applies_a_credit_memo_to_an_invoice(self):
		"""Round 3 B2: a QBO payment with a zero total that applies a credit memo to an invoice is a
		Journal Entry that settles the two, and the customer's balance does not change."""
		self.invoice("QMS-Z-INV")
		memo = self.copy_of("CreditMemo", "QMS-TEST-H03", Id="QMS-Z-CM", DocNumber="QMS-Z-CM", TotalAmt=100)
		memo["Line"][0].update(
			{
				"Amount": 100,
				"SalesItemLineDetail": {**memo["Line"][0]["SalesItemLineDetail"], "Qty": 4, "UnitPrice": 25},
			}
		)
		self.assertEqual(inbound.process(self.ctx, "CreditMemo", memo), "Synced")
		before = self.balance()
		record = self.payment(
			"QMS-Z-PAY", 0, [("Invoice", "QMS-Z-INV", 100), ("CreditMemo", "QMS-Z-CM", 100)]
		)
		status = inbound.process(self.ctx, "Payment", record)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-Z-PAY").reason)
		self.assertEqual(self.row("Payment", "QMS-Z-PAY").document_type, "Journal Entry")
		invoice = self.row("Invoice", "QMS-Z-INV").document_name
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount")), 0)
		self.assertAlmostEqual(self.balance(), before, places=2)

	def test_a_zero_payment_applies_an_opening_credit_to_an_invoice(self):
		"""Round 4 B1: a zero payment that applies an opening credit to an invoice is a Journal Entry that
		settles the invoice. The opening credit and the new debit line stay open for Payment
		Reconciliation, and the customer's balance does not change."""
		self.opening("Credit Memo", "QMS-Z-OC", -100)
		self.invoice("QMS-Z-INV2")
		before = self.balance()
		record = self.payment(
			"QMS-Z-PAY2", 0, [("Invoice", "QMS-Z-INV2", 100), ("CreditMemo", "QMS-Z-OC", 100)]
		)
		status = inbound.process(self.ctx, "Payment", record)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-Z-PAY2").reason)
		invoice = self.row("Invoice", "QMS-Z-INV2").document_name
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount")), 0)
		self.assertAlmostEqual(self.balance(), before, places=2)
		entry = frappe.get_doc("Journal Entry", self.row("Payment", "QMS-Z-PAY2").document_name)
		debit = next(r for r in entry.accounts if flt(r.debit_in_account_currency))
		self.assertFalse(debit.reference_type, "the line of the opening credit has no reference")

	def test_a_zero_payment_that_applies_nothing_is_excluded(self):
		"""Round 4 N1: a zero payment with no applied line is Excluded with the reason."""
		record = self.payment("QMS-Z-NONE", 0, [])
		self.assertEqual(inbound.process(self.ctx, "Payment", record), "Excluded")
		self.assertIn("applies no document", self.row("Payment", "QMS-Z-NONE").reason)

	def test_a_zero_payment_leaves_out_a_credit_from_before_the_history(self):
		"""Mock cycle (Mould payment #196): a zero payment applies a credit dated before the copied
		history. The credit is left out, the same amount comes off the invoice, and the customer's
		balance does not change."""
		self.invoice("QMS-Z-INV3")
		before = self.balance()
		record = self.payment(
			"QMS-Z-PAY3", 0, [("Invoice", "QMS-Z-INV3", 100), ("CreditMemo", "QMS-Z-OLD", 100)]
		)
		with patch(f"{APPLIED}.before_history", return_value=True):
			status = inbound.process(self.ctx, "Payment", record)
		self.assertEqual(status, "Excluded", self.row("Payment", "QMS-Z-PAY3").reason)
		self.assertIn("before the copied history", self.row("Payment", "QMS-Z-PAY3").reason)
		self.assertAlmostEqual(self.balance(), before, places=2)

	def test_a_zero_payment_with_a_missing_credit_in_the_history_waits(self):
		"""A credit in the copied history that is not in ERPNext yet still makes the payment wait."""
		self.invoice("QMS-Z-INV4")
		record = self.payment(
			"QMS-Z-PAY4", 0, [("Invoice", "QMS-Z-INV4", 100), ("CreditMemo", "QMS-Z-NEW", 100)]
		)
		with patch(f"{APPLIED}.before_history", return_value=False):
			inbound.process(self.ctx, "Payment", record)
		self.assertIn("not in ERPNext yet", self.row("Payment", "QMS-Z-PAY4").reason)

	def test_an_opening_row_in_review_sends_the_payment_to_review(self):
		"""Round 3 I1: a payment that applies to an opening credit that is in review goes to review."""
		from quickbooks_integration.engine import record_map

		record_map.store(
			self.connection.name,
			"Opening",
			{"Id": f"aging-receivable-Credit Memo-QMS-HELD-{CUSTOMER}"},
			"In Review",
			reason="test",
		)
		self.invoice("QMS-H-INV")
		record = self.payment(
			"QMS-H-PAY", 70, [("Invoice", "QMS-H-INV", 100), ("CreditMemo", "QMS-HELD", 30)]
		)
		self.assertEqual(inbound.process(self.ctx, "Payment", record), "In Review")

	def test_a_payment_in_a_closed_period_goes_to_review(self):
		"""Round 3 I2: a payment on or before the frozen date of the company goes to review."""
		self.invoice("QMS-C-INV")
		frappe.db.set_value("Company", self.connection.company, "accounts_frozen_till_date", "2026-11-30")
		frappe.clear_document_cache("Company", self.connection.company)
		self.addCleanup(frappe.clear_document_cache, "Company", self.connection.company)
		record = self.payment("QMS-C-PAY", 100, [("Invoice", "QMS-C-INV", 100)])
		self.assertEqual(inbound.process(self.ctx, "Payment", record), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "QMS-C-PAY"}
		)
		self.assertEqual(item.category, "Closed Period")

	def test_a_void_closes_the_open_review_item(self):
		"""Round 3 I3: a record in review that QBO voids is Excluded, and its review item closes."""
		record = self.copy_of("Invoice", "QMS-TEST-H19")
		self.assertEqual(self.row("Invoice", record["Id"]).status, "In Review")
		voided = {**record, "SyncToken": "5", "PrivateNote": "Voided - QMS-TEST-H19", "TotalAmt": 0}
		self.assertEqual(inbound.process(self.ctx, "Invoice", voided), "Excluded")
		self.assertFalse(
			frappe.db.exists(
				"QuickBooks Review Item",
				{"connection": self.connection.name, "qbo_id": record["Id"], "status": "Open"},
			)
		)

	def test_a_vendor_keeps_its_party_on_a_payable_line(self):
		"""Round 3 N6: a journal line on the payable keeps its vendor."""
		payable = self.row("Account", "33").document_name
		record = self.copy_of("JournalEntry", "QMS-TEST-H15", Id="QMS-JE-AP", DocNumber="QMS-JE-AP")
		record["Line"][1]["JournalEntryLineDetail"] = {
			"PostingType": "Credit",
			"AccountRef": {"value": "33"},
			"Entity": {"Type": "Vendor", "EntityRef": {"value": "41"}},
		}
		self.assertEqual(inbound.process(self.ctx, "JournalEntry", record), "Synced")
		doc = frappe.get_doc("Journal Entry", self.row("JournalEntry", "QMS-JE-AP").document_name)
		line = next(r for r in doc.accounts if r.account == payable)
		self.assertEqual((line.party_type, line.party), ("Supplier", self.row("Vendor", "41").document_name))

	def test_a_payment_with_a_history_journal_credit_leaves_it_unallocated(self):
		"""Round 4 B1: a payment of 50 for an invoice of 100 and a history journal entry credit of 50
		posts. The credit part stays unallocated, so the invoice keeps 50 open and the balance is right."""
		self.invoice("QMS-J-INV")
		invoice = self.row("Invoice", "QMS-J-INV").document_name
		journal = self.copy_of("JournalEntry", "QMS-TEST-H15", Id="QMS-J-CR", DocNumber="QMS-J-CR")
		journal["Line"] = [
			{"Amount": 50, "JournalEntryLineDetail": {"PostingType": "Debit", "AccountRef": {"value": "15"}}},
			{
				"Amount": 50,
				"JournalEntryLineDetail": {
					"PostingType": "Credit",
					"AccountRef": {"value": "84"},
					"Entity": {"Type": "Customer", "EntityRef": {"value": CUSTOMER}},
				},
			},
		]
		self.assertEqual(inbound.process(self.ctx, "JournalEntry", journal), "Synced")
		before = self.balance()
		record = self.payment(
			"QMS-J-PAY", 50, [("Invoice", "QMS-J-INV", 100), ("JournalEntry", "QMS-J-CR", 50)]
		)
		status = inbound.process(self.ctx, "Payment", record)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-J-PAY").reason)
		doc = frappe.get_doc("Payment Entry", self.row("Payment", "QMS-J-PAY").document_name)
		self.assertEqual(
			[(r.reference_name, flt(r.allocated_amount)) for r in doc.references], [(invoice, 50)]
		)
		self.assertAlmostEqual(flt(before - self.balance()), 50, places=2)

	def test_an_opening_entry_of_another_customer_does_not_match(self):
		"""Round 4 I1: one QBO journal entry gave opening rows for two customers. A payment of one
		customer references that customer's opening entry only."""
		other = "6"
		rows = [
			{
				"type": "Journal Entry",
				"type_id": "QMS-MULTI",
				"party_id": other,
				"open_balance": 25,
				"date": "2026-10-20",
			},
			{
				"type": "Journal Entry",
				"type_id": "QMS-MULTI",
				"party_id": CUSTOMER,
				"open_balance": 40,
				"date": "2026-10-20",
			},
		]
		ctx = OpeningContext(self.connection, {**self.data, "receivable": rows, "payable": []})
		self.assertEqual(len(opening_parties.run(ctx)), 2)
		record = self.payment("QMS-MULTI-PAY", 40, [("JournalEntry", "QMS-MULTI", 40)])
		status = inbound.process(self.ctx, "Payment", record)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-MULTI-PAY").reason)
		doc = frappe.get_doc("Payment Entry", self.row("Payment", "QMS-MULTI-PAY").document_name)
		entry = doc.references[0].reference_name
		parties = {r.party for r in frappe.get_doc("Journal Entry", entry).accounts if r.party}
		self.assertEqual(parties, {self.party})

	def test_two_payments_of_two_opening_rows_use_what_is_still_open(self):
		"""Phase 5 follow-up 2: one QBO transaction gave two opening rows for one customer (30 and 15).
		A payment of 20 takes 20 from the first. A payment of 25 takes the 10 left on the first and 15
		from the second, so ERPNext never gets more than the open amount of an entry."""
		rows = [
			{
				"type": "Journal Entry",
				"type_id": "QMS-TWO",
				"party_id": CUSTOMER,
				"open_balance": 30,
				"date": "2026-10-20",
			},
			{
				"type": "Journal Entry",
				"type_id": "QMS-TWO",
				"party_id": CUSTOMER,
				"open_balance": 15,
				"date": "2026-10-21",
			},
		]
		ctx = OpeningContext(self.connection, {**self.data, "receivable": rows, "payable": []})
		self.assertEqual(len(opening_parties.run(ctx)), 2)
		first = self.payment("QMS-TWO-P1", 20, [("JournalEntry", "QMS-TWO", 20)])
		self.assertEqual(
			inbound.process(self.ctx, "Payment", first), "Synced", self.row("Payment", "QMS-TWO-P1").reason
		)
		second = self.payment("QMS-TWO-P2", 25, [("JournalEntry", "QMS-TWO", 25)])
		status = inbound.process(self.ctx, "Payment", second)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-TWO-P2").reason)
		doc = frappe.get_doc("Payment Entry", self.row("Payment", "QMS-TWO-P2").document_name)
		self.assertEqual(sorted(flt(r.allocated_amount) for r in doc.references), [10, 15])


class TestWithoutSkipped(unittest.TestCase):
	def test_the_skipped_credit_comes_off_the_last_charge(self):
		"""Mould payment #196: invoice 670, credit 320 in ERPNext, credit 350 left out."""
		refs = [("Sales Invoice", "INV-1", 670), ("Sales Invoice", "CM-1", -320)]
		out = without_skipped(refs, [("CreditMemo", "70", 350)])
		self.assertEqual(out, [("Sales Invoice", "INV-1", 320), ("Sales Invoice", "CM-1", -320)])
		self.assertEqual(sum(a for _d, _n, a in out), 0)

	def test_a_charge_that_goes_to_zero_is_left_out(self):
		refs = [
			("Sales Invoice", "INV-1", 100),
			("Sales Invoice", "INV-2", 50),
			("Sales Invoice", "CM-1", -60),
		]
		out = without_skipped(refs, [("CreditMemo", "70", 90)])
		self.assertEqual(out, [("Sales Invoice", "INV-1", 60), ("Sales Invoice", "CM-1", -60)])
