"""Phase 7: conflicts (P7-S19), the statuses of SPEC 6.3 (P7-S23), and 20 mixed changes (P7-S30)."""

import copy

import frappe
from frappe.utils import add_to_date, now_datetime, today

from quickbooks_integration.engine.outbound import row_of
from quickbooks_integration.tests.outbound_case import (
	CHECKING,
	CUSTOMER_A,
	OFFICE,
	PUMP,
	SAVINGS,
	OutboundTestCase,
)
from quickbooks_integration.tests.replay import load_fixture

W_DATE, AS_OF = "2026-12-10", "2026-12-15"


class TestTwoWay(OutboundTestCase):
	def test_p7_s19_quickbooks_wins(self):
		"""P7-S19, rule "QuickBooks wins" (default): the QBO version replaces the ERPNext change, and a
		resolved Conflict item records it (D17)."""
		name, items, row = self.conflict("QuickBooks wins")
		self.assertEqual(name, "QMS-TEST-Conflict QuickBooks", (row.status, row.reason, items))
		self.assertEqual([i.status for i in items], ["Resolved"])

	def test_p7_s19_erpnext_wins(self):
		"""P7-S19, rule "ERPNext wins": the poll keeps the ERPNext version and sends it to QBO."""
		name, items, row = self.conflict("ERPNext wins")
		self.assertEqual(name, "QMS-TEST-Conflict ERPNext")
		self.assertEqual([i.status for i in items], ["Resolved"])
		customer = frappe.get_doc("Customer", row.document_name)
		self.assertEqual(self.push_doc(customer, "update"), "Synced")
		self.assertEqual(
			self.realm.records[("Customer", row.qbo_id)]["DisplayName"], "QMS-TEST-Conflict ERPNext"
		)

	def test_p7_s19_latest_change_wins(self):
		"""P7-S19, rule "Latest change wins": the QBO change is later than the ERPNext change, so the
		QBO version stays. An earlier QBO change would keep the ERPNext version."""
		name, items, _row = self.conflict("Latest change wins", qbo_minutes=60)
		self.assertEqual(name, "QMS-TEST-Conflict QuickBooks")
		self.assertEqual([i.status for i in items], ["Resolved"])

	def test_p7_s19_latest_change_wins_with_an_earlier_qbo_change(self):
		"""P7-S19, rule "Latest change wins": the QBO change is earlier, so the ERPNext version stays."""
		name, items, _row = self.conflict("Latest change wins", qbo_minutes=-60)
		self.assertEqual(name, "QMS-TEST-Conflict ERPNext")
		self.assertEqual(len(items), 1)

	def test_p7_s19_hold_for_manual_review(self):
		"""P7-S19, rule "Hold for manual review": neither version is applied; the row is Conflict and
		the Conflict item stays open. A second QBO change opens no second item."""
		name, items, row = self.conflict("Hold for manual review")
		self.assertEqual(name, "QMS-TEST-Conflict ERPNext")
		self.assertEqual([i.status for i in items], ["Open"])
		self.assertEqual(row.status, "Conflict")
		self.run_changes({"Customer": [self.qbo_change(row.qbo_id, "QMS-TEST-Conflict Third")]})
		self.assertEqual(
			frappe.db.count(
				"QuickBooks Review Item", {"document_name": row.document_name, "category": "Conflict"}
			),
			1,
		)

	def test_p7_s23_a_delivery_note_a_sales_order_and_a_transfer(self):
		"""P7-S23 (SPEC 6.3): a Delivery Note has a ledger effect that QBO cannot represent, so it is
		In Review; a Sales Order has no QBO form and no ledger effect, so it is Excluded; a transfer
		between warehouses goes to review."""
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"company": self.connection.company,
				"customer": self.erp("Customer", CUSTOMER_A),
				"transaction_date": today(),
				"delivery_date": today(),
				"items": [
					{"item_code": self.erp("Item", PUMP), "qty": 1, "rate": 10, "delivery_date": today()}
				],
				**self.price_fields(),
			}
		)
		self.submitted(so)
		row = row_of(self.connection.name, so)
		self.assertEqual(row.status, "Excluded")
		self.assertIn("no sales orders", row.reason)
		warehouse = self.warehouse()
		note = frappe.get_doc(
			{
				"doctype": "Delivery Note",
				"company": self.connection.company,
				"customer": self.erp("Customer", CUSTOMER_A),
				"posting_date": today(),
				"set_warehouse": warehouse,
				"items": [
					{"item_code": self.erp("Item", PUMP), "qty": 1, "rate": 10, "warehouse": warehouse}
				],
				**self.price_fields(),
			}
		)
		self.submitted(note)
		self.assertEqual(row_of(self.connection.name, note).status, "In Review")
		self.assertEqual(
			frappe.db.get_value("QuickBooks Review Item", {"document_name": note.name}, "direction"),
			"Outbound",
		)
		other = frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": "QMS Second", "company": self.connection.company}
		).insert()
		transfer = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"company": self.connection.company,
				"stock_entry_type": "Material Transfer",
				"purpose": "Material Transfer",
				"posting_date": today(),
				"items": [
					{
						"item_code": self.erp("Item", PUMP),
						"qty": 1,
						"s_warehouse": warehouse,
						"t_warehouse": other.name,
					}
				],
			}
		)
		self.submitted(transfer)
		self.assertEqual(self.push_doc(transfer), "In Review")
		self.assertIn("one location", row_of(self.connection.name, transfer).reason)

	def warehouse(self) -> str:
		"""The warehouse that holds the recorded stock of Pump."""
		return frappe.db.get_value(
			"Bin", {"item_code": self.erp("Item", PUMP), "actual_qty": (">", 0)}, "warehouse"
		)


class TestTwoWayChanges(OutboundTestCase):
	def test_p7_s30_after_20_mixed_changes_r1_to_r4_pass(self):
		"""P7-S30: the 10 recorded QBO changes of phase 6 come in, the 10 ERPNext documents of the
		"two_way" recording go out, and R1 to R4 pass against the reports recorded after them."""
		from quickbooks_integration.migrate.opening_base import OpeningContext
		from quickbooks_integration.reconcile import checks
		from quickbooks_integration.reconcile.counts import check_counts

		self.run_changes(self.changes)
		for doc in self.erpnext_changes():
			self.assertEqual(
				self.push_doc(self.submitted(doc)), "Synced", row_of(self.connection.name, doc).reason
			)
		data = self.recorded_reports()
		ctx = OpeningContext(self.connection, {**data, "opening_date": AS_OF, "today": AS_OF})
		live = {e: [r for r in rows if r.get("status") != "Deleted"] for e, rows in self.changes.items()}
		for (entity, _id), record in self.realm.records.items():
			live.setdefault(entity, []).append(record)
		results = [
			check_counts(self.connection.name, live),
			checks.ledger(ctx),
			checks.parties(ctx),
			checks.stock(ctx),
		]
		failed = {
			r["check"]: [x for x in r["rows"] if not x["ok"]][:4] for r in results if r["result"] != "PASS"
		}
		self.maxDiff = None
		self.assertEqual(failed, {})

	def erpnext_changes(self) -> list:
		"""The 10 documents of tests/two_way_scenario.py, as ERPNext documents."""
		# Without set_posting_time, ERPNext moves the posting date to today.
		dated = {
			"posting_date": W_DATE,
			"due_date": W_DATE,
			"transaction_date": W_DATE,
			"set_posting_time": 1,
		}
		invoice = self.submitted(self.sales_doc(**dated))
		self.assertEqual(self.push_doc(invoice), "Synced")
		receipt = self.sales_doc(is_pos=1, **dated)
		receipt.append(
			"payments", {"mode_of_payment": "Cash", "account": self.account(CHECKING), "amount": 108.88}
		)
		memo = self.sales_doc(is_return=1, tax=-8.88, **dated)
		memo.items[0].qty = -2
		payment = self.payment_for("Sales Invoice", invoice.name)
		payment.update({"posting_date": W_DATE, "reference_date": W_DATE, "paid_to": self.account(CHECKING)})
		bill = self.submitted(self.purchase_doc(**dated))
		self.assertEqual(self.push_doc(bill), "Synced")
		bill_payment = self.payment_for("Purchase Invoice", bill.name)
		bill_payment.update(
			{"posting_date": W_DATE, "reference_date": W_DATE, "paid_from": self.account(CHECKING)}
		)
		purchase = self.purchase_doc(
			is_paid=1,
			cash_bank_account=self.account(CHECKING),
			mode_of_payment="Cash",
			paid_amount=40,
			**dated,
		)
		journal = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": W_DATE,
				"accounts": [
					{"account": self.account(OFFICE), "debit_in_account_currency": 25},
					{"account": self.account(CHECKING), "credit_in_account_currency": 25},
				],
			}
		)
		transfer = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Internal Transfer",
				"company": self.connection.company,
				"posting_date": W_DATE,
				"paid_from": self.account(CHECKING),
				"paid_to": self.account(SAVINGS),
				"paid_amount": 15,
				"received_amount": 15,
				"reference_no": "QMS-TEST",
				"reference_date": W_DATE,
			}
		)
		credit = self.purchase_doc(is_return=1, **dated)
		credit.items[0].qty = -1
		return [receipt, memo, payment, bill_payment, purchase, journal, transfer, credit]

	def recorded_reports(self) -> dict:
		from quickbooks_integration.api.client import QuickBooksClient
		from quickbooks_integration.api.reports import aging_detail, inventory_valuation, trial_balance
		from quickbooks_integration.api.transport import set_transport
		from quickbooks_integration.tests.replay import ReplayTransport
		from quickbooks_integration.tests.scenarios import RECORDED_YEAR_START

		set_transport(ReplayTransport.from_fixtures(("US", "two_way")))
		client = QuickBooksClient(self.connection)
		return {
			"trial_balance": trial_balance(client, RECORDED_YEAR_START, AS_OF),
			"inventory": inventory_valuation(client, AS_OF),
			"receivable": aging_detail(client, "AgedReceivableDetail", AS_OF),
			"payable": aging_detail(client, "AgedPayableDetail", AS_OF),
		}
