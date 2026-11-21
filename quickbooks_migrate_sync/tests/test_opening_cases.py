"""Opening cases that the US sandbox has no example of: P4-S05, P4-S06, P4-S07.

The US sandbox has no unapplied payment, no open credit, no employee balance, and no
foreign currency invoice. These tests add such records by hand, in the shape of QBO records.
"""

import frappe
from erpnext.accounts.utils import get_balance_on
from frappe.utils import flt

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.migrate import opening_invoices, opening_parties
from quickbooks_migrate_sync.migrate.opening_base import OpeningContext, amounts
from quickbooks_migrate_sync.tests.test_opening import COMPANY, OpeningTestCase

META = {"SyncToken": "0", "MetaData": {"LastUpdatedTime": "2026-10-24T12:17:04-07:00"}}


class TestOpeningCases(OpeningTestCase):
	def context(self, **data):
		return OpeningContext(self.connection, {"opening_date": "2026-10-31", **data})

	def qbo_customer(self):
		return next(r for r in self.masters["Customer"] if not r.get("IsProject") and not r.get("ParentRef"))

	def test_p4_s05_unapplied_payment_and_open_credit_become_advances(self):
		"""P4-S05: an unapplied payment, an open credit memo, and an open vendor credit on the opening
		date (rows of the QBO aged reports) become opening advances for the party (D11)."""
		customer = self.qbo_customer()
		vendor = self.masters["Vendor"][0]
		party = self.ctx_party("Customer", customer["Id"])
		supplier = self.ctx_party("Vendor", vendor["Id"])
		before = get_balance_on(party_type="Customer", party=party, company=COMPANY, date="2026-10-31")
		receivable = [
			{"type": "Payment", "type_id": "QMS-P1", "party_id": customer["Id"], "open_balance": -50},
			{"type": "Credit Memo", "type_id": "QMS-C1", "party_id": customer["Id"], "open_balance": -20},
		]
		payable = [
			{"type": "Vendor Credit", "type_id": "QMS-V1", "party_id": vendor["Id"], "open_balance": -15}
		]
		ctx = self.context(receivable=receivable, payable=payable)
		made = opening_parties.run(ctx)
		self.assertEqual(len(made), 3)
		after = get_balance_on(party_type="Customer", party=party, company=COMPANY, date="2026-10-31")
		self.assertAlmostEqual(flt(after - before), -70, places=2)
		entry = frappe.get_doc("Journal Entry", made[0])
		party_row = next(r for r in entry.accounts if r.party)
		self.assertEqual((party_row.is_advance, entry.is_opening), ("Yes", "Yes"))
		supplier_row = next(r for r in frappe.get_doc("Journal Entry", made[2]).accounts if r.party)
		self.assertEqual((supplier_row.party, supplier_row.is_advance), (supplier, "Yes"))
		self.assertEqual(opening_parties.run(ctx), [], "a second run makes nothing")

	def test_p4_s05_a_journal_entry_on_the_receivable_is_posted_with_its_party(self):
		"""P4-S05 (round 1 B3): an open journal entry on the receivable posts with its customer."""
		customer = self.qbo_customer()
		party = self.ctx_party("Customer", customer["Id"])
		row = {"type": "Journal Entry", "type_id": "QMS-JE9", "party_id": customer["Id"], "open_balance": 33}
		made = opening_parties.run(self.context(receivable=[row], payable=[]))
		party_row = next(r for r in frappe.get_doc("Journal Entry", made[0]).accounts if r.party)
		self.assertEqual(
			(party_row.party, flt(party_row.debit_in_account_currency), party_row.is_advance),
			(party, 33, "No"),
		)

	def test_p4_s03_an_invoice_paid_after_the_opening_date_keeps_its_balance_on_that_date(self):
		"""P4-S03 (round 1 B2): an invoice that was open on the opening date and paid later comes in
		with its balance on the opening date, from the aged report, not with today's zero balance."""
		record = {**self.data["invoices"][0], "Id": "QMS-PAIDLATER", "DocNumber": "QMS-PL", "Balance": 0}
		row = {
			"type": "Invoice",
			"type_id": "QMS-PAIDLATER",
			"party_id": record["CustomerRef"]["value"],
			"open_balance": 40,
		}
		made = opening_invoices.run(self.context(invoices=[record], receivable=[row]), "invoices")
		self.assertAlmostEqual(
			flt(frappe.db.get_value("Sales Invoice", made[0], "outstanding_amount")), 40, places=2
		)

	def test_p4_s06_employee_balance_becomes_an_opening_entry_with_the_employee(self):
		"""P4-S06: an employee advance becomes an opening Journal Entry with the Employee party (D12)."""
		employee = self.masters["Employee"][0]
		receivable = next(r for r in self.masters["Account"] if r["AccountType"] == "Accounts Receivable")
		line = {
			"Amount": 100,
			"JournalEntryLineDetail": {
				"PostingType": "Debit",
				"AccountRef": {"value": receivable["Id"]},
				"Entity": {"Type": "Employee", "EntityRef": {"value": employee["Id"]}},
			},
		}
		ctx = self.context(journal_entries=[{**META, "Id": "QMS-J1", "Line": [line]}])
		made = opening_parties.employees(ctx)
		self.assertEqual(len(made), 1)
		row = next(r for r in frappe.get_doc("Journal Entry", made[0]).accounts if r.party)
		self.assertEqual(
			(row.party_type, row.party, flt(row.debit_in_account_currency)),
			("Employee", self.ctx_party("Employee", employee["Id"]), 100),
		)

	def test_p4_s07_a_foreign_currency_invoice_keeps_its_currency_and_rate(self):
		"""P4-S07: a foreign currency invoice keeps its currency and rate. The receivable in the company
		currency equals the QBO home balance."""
		frappe.db.set_value("Currency", "EUR", "enabled", 1)
		group = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Receivable", "is_group": 0}, "parent_account"
		)
		eur_account = frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": "QMS-TEST Debtors EUR",
				"company": COMPANY,
				"parent_account": group,
				"account_type": "Receivable",
				"account_currency": "EUR",
			}
		).insert()
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "QMS-TEST Euro Customer",
				"customer_type": "Company",
				"default_currency": "EUR",
				"accounts": [{"company": COMPANY, "account": eur_account.name}],
			}
		).insert()
		record_map.store(
			self.connection.name, "Customer", {**META, "Id": "QMS-EURC"}, "Synced", "Customer", customer.name
		)
		item = next(r for r in self.masters["Item"] if r["Type"] == "Service")
		invoice = {
			**META,
			"Id": "QMS-EUR1",
			"DocNumber": "EUR-1",
			"TxnDate": "2026-10-20",
			"DueDate": "2026-11-20",
			"CustomerRef": {"value": "QMS-EURC"},
			"CurrencyRef": {"value": "EUR"},
			"ExchangeRate": 1.1,
			"Balance": 100,
			"TotalAmt": 100,
			"Line": [
				{
					"Id": "1",
					"Amount": 100,
					"DetailType": "SalesItemLineDetail",
					"SalesItemLineDetail": {"ItemRef": {"value": item["Id"]}, "Qty": 1, "UnitPrice": 100},
				}
			],
		}
		# The aged report gives the open balance in the home currency: EUR 100 at 1.1 is USD 110.
		row = {"type": "Invoice", "type_id": "QMS-EUR1", "party_id": "QMS-EURC", "open_balance": 110}
		made = opening_invoices.run(self.context(invoices=[invoice], receivable=[row]), "invoices")
		doc = frappe.get_doc("Sales Invoice", made[0])
		self.assertEqual(
			(doc.currency, flt(doc.conversion_rate), doc.debit_to), ("EUR", 1.1, eur_account.name)
		)
		self.assertAlmostEqual(flt(doc.base_grand_total), 110, places=2)
		self.assertAlmostEqual(flt(doc.outstanding_amount), 100, places=2)
		self.assertEqual(flt(doc.discount_amount), 0, "no false part-paid discount (round 2 B1)")

	def test_p4_s07_a_multi_currency_aging_row_uses_its_foreign_balance(self):
		"""P4-S07 (round 2 B1): a realm with multi-currency gives the foreign open balance in the aged
		report (the CA columns). The invoice takes it, and the base amount is the home balance."""
		row = {
			"type": "Invoice",
			"type_id": "QMS-EUR2",
			"open_balance": 66,
			"foreign_open_balance": 60,
			"currency": "EUR",
		}
		ctx = self.context()
		home, foreign, rate = amounts(ctx, row, "EUR", 1.2)
		self.assertEqual((home, foreign), (66, 60))
		self.assertAlmostEqual(rate, 1.1, places=9)
		self.assertEqual(amounts(ctx, row, ctx.currency), (66, 66, 1))

	def ctx_party(self, entity, qbo_id):
		return frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": entity, "qbo_id": qbo_id},
			"document_name",
		)

	def test_p4_s03_an_invoice_not_open_on_the_opening_date_is_not_an_opening_invoice(self):
		"""P4-S03: an invoice that is not in the aged report as of the opening date (made later, or
		paid before) is no opening invoice. The history import or the sync brings later ones (D6)."""
		later = {**self.data["invoices"][0], "Id": "QMS-LATE", "TxnDate": "2026-11-15"}
		self.assertEqual(opening_invoices.run(self.context(invoices=[later], receivable=[]), "invoices"), [])

	def test_p4_s12_a_record_that_cannot_post_goes_to_review_with_its_amount(self):
		"""P4-S12 (round 1 I7): an invoice whose item is not migrated goes to review. The checks show its
		amount in review, so the rest of the opening still reconciles."""
		from quickbooks_migrate_sync.reconcile import checks

		record = {**self.data["invoices"][0], "Id": "QMS-BADITEM", "DocNumber": "QMS-BI"}
		record["Line"] = [
			{
				**record["Line"][0],
				"SalesItemLineDetail": {
					**record["Line"][0]["SalesItemLineDetail"],
					"ItemRef": {"value": "QMS-NO-ITEM"},
				},
			}
		]
		row = {
			"type": "Invoice",
			"type_id": "QMS-BADITEM",
			"party_id": record["CustomerRef"]["value"],
			"open_balance": 25,
		}
		frappe.db.savepoint("qms_review")
		self.addCleanup(frappe.db.rollback, save_point="qms_review")
		ctx = self.context(invoices=[record], receivable=[row])
		self.assertEqual(opening_invoices.run(ctx, "invoices"), [])
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "QMS-BADITEM"}
		)
		self.assertEqual((item.status, flt(item.qbo_total)), ("Open", 25))
		r5 = checks.opening_account(self.context(**self.data))
		self.assertAlmostEqual(r5["rows"][0]["in_review"], -25, places=2)

	def test_p4_s04_an_invoice_with_cents_keeps_its_exact_balance(self):
		"""P4-S04 (round 1 I4): no rounding: an open balance with cents stays exact."""
		record = {**self.data["invoices"][0], "Id": "QMS-CENTS", "DocNumber": "QMS-CENTS"}
		row = {
			"type": "Invoice",
			"type_id": "QMS-CENTS",
			"party_id": record["CustomerRef"]["value"],
			"open_balance": 105.37,
		}
		frappe.db.savepoint("qms_cents")
		self.addCleanup(frappe.db.rollback, save_point="qms_cents")
		made = opening_invoices.run(self.context(invoices=[record], receivable=[row]), "invoices")
		doc = frappe.get_doc("Sales Invoice", made[0])
		self.assertAlmostEqual(flt(doc.outstanding_amount), 105.37, places=2)
		self.assertEqual(doc.name, "QMS-CENTS", "the QBO number is the name when it is free (D25)")
