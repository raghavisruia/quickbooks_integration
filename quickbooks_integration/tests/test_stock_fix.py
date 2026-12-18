"""Fix on the screen: stock that goes below zero (Part 3, section 9, mock cycle 18 Dec 2026)."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup import stock_fix
from quickbooks_integration.setup.stock_precheck import item_shortage


def detail(date, kind, num, qty):
	return {"Date": date, "Transaction Type": kind, "Num": num, "Qty": qty}


class FakeClient:
	def __init__(self, fail_at=None):
		self.writes, self.next_id, self.fail_at = [], 100, fail_at

	def write(self, entity, payload, request_id=None, reference=None, params=None):
		if self.fail_at is not None and len(self.writes) == self.fail_at:
			raise Exception("refused")
		self.writes.append((entity, payload, params))
		self.next_id += 1
		return {entity: {"Id": str(self.next_id), "SyncToken": "0"}}

	def get(self, entity, qbo_id):
		return {entity: {"Id": qbo_id, "SyncToken": "3"}}


class TestShortage(IntegrationTestCase):
	def test_the_first_day_and_the_lowest_point_are_both_kept(self):
		rows = [
			detail("2026-01-05", "Bill", "B1", 12),
			detail("2026-01-08", "Invoice", "I1", -27),
			detail("2026-01-09", "Bill", "B2", 30),
			detail("2026-10-09", "Invoice", "I9", -20),
			detail("2026-10-09", "Invoice", "I10", -12),
		]
		(found,) = item_shortage("Widget", 0, rows)
		self.assertEqual((found["first_date"], found["first_document"]), ("2026-01-08", "Invoice I1"))
		self.assertEqual((found["date"], found["lowest"]), ("2026-10-09", -17))
		self.assertEqual(found["history"][0]["document"], "Opening")

	def test_receipts_come_first_on_one_date(self):
		rows = [detail("2026-02-01", "Invoice", "I1", -5), detail("2026-02-01", "Bill", "B1", 5)]
		self.assertEqual(item_shortage("Widget", 0, rows), [])


class TestStockFix(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.connection = frappe._dict(name="QBC-FIX-TEST", region_module="US")
		stock_fix.store(self.connection.name, None)
		self.rows = [
			{"item_id": "7", "item": "Widget", "date": "2026-01-08", "qty": 15, "cost": 12},
			{"item_id": "8", "item": "Gadget", "date": "2026-03-09", "qty": 8, "cost": 8},
		]
		self.started = mock.patch("quickbooks_integration.setup.migration.started", return_value=False)
		self.started.start()
		self.check = mock.patch.object(stock_fix, "queue_check")
		self.check.start()

	def tearDown(self):
		self.started.stop()
		self.check.stop()
		stock_fix.store(self.connection.name, None)
		super().tearDown()

	def test_an_adjustment_adds_the_quantity_on_the_day(self):
		body = stock_fix.payload("adjustment", stock_fix.clean_rows(self.rows)[0], "55", None)
		line = body["Line"][0]["ItemAdjustmentLineDetail"]
		self.assertEqual((body["TxnDate"], body["AdjustAccountRef"], line["QtyDiff"]), ("2026-01-08", {"value": "55"}, 15))

	def test_a_bill_has_the_supplier_and_the_value(self):
		body = stock_fix.payload("bill", stock_fix.clean_rows(self.rows)[0], None, "9")
		self.assertEqual((body["VendorRef"], body["Line"][0]["Amount"]), ({"value": "9"}, 180))

	def test_the_shrinkage_account_is_the_default(self):
		accounts = [
			{"Id": "1", "Name": "Cost of Goods Sold", "AccountType": "Cost of Goods Sold"},
			{"Id": "2", "Name": "Inventory Shrinkage", "AccountType": "Cost of Goods Sold"},
		]
		self.assertEqual(stock_fix.default_account(accounts), "2")
		self.assertEqual(stock_fix.default_account(accounts[:1]), "1")

	def test_a_row_with_no_quantity_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			stock_fix.clean_rows([{**self.rows[0], "qty": 0}])

	def test_fix_writes_each_row_keeps_the_ids_and_undo_deletes_them(self):
		client = FakeClient()
		stock_fix.fix(self.connection, client, self.rows, "adjustment", "55", None)
		state = stock_fix.stored(self.connection.name)
		self.assertEqual([d["id"] for d in state["made"]], ["101", "102"])
		self.assertEqual(stock_fix.fix_view(self.connection.name)["count"], 2)
		stock_fix.undo(self.connection, client)
		deletes = [w for w in client.writes if w[2] == {"operation": "delete"}]
		self.assertEqual([d[1]["Id"] for d in deletes], ["101", "102"])
		self.assertIsNone(stock_fix.stored(self.connection.name))

	def test_a_refused_row_keeps_the_rows_made_before_it(self):
		with self.assertRaises(frappe.ValidationError):
			stock_fix.fix(self.connection, FakeClient(fail_at=1), self.rows, "adjustment", "55", None)
		self.assertEqual(len(stock_fix.stored(self.connection.name)["made"]), 1)

	def test_a_second_fix_waits_for_undo(self):
		stock_fix.fix(self.connection, FakeClient(), self.rows[:1], "adjustment", "55", None)
		with self.assertRaises(frappe.ValidationError):
			stock_fix.fix(self.connection, FakeClient(), self.rows[:1], "adjustment", "55", None)

	def test_outside_the_us_the_fix_is_a_bill(self):
		with self.assertRaises(frappe.ValidationError):
			stock_fix.fix(frappe._dict(name="QBC-FIX-TEST", region_module="CA"), FakeClient(), self.rows, "adjustment", "55", None)

	def test_fix_and_undo_stop_once_the_move_started(self):
		with mock.patch("quickbooks_integration.setup.migration.started", return_value=True):
			with self.assertRaises(frappe.ValidationError):
				stock_fix.fix(self.connection, FakeClient(), self.rows, "adjustment", "55", None)
			with self.assertRaises(frappe.ValidationError):
				stock_fix.undo(self.connection, FakeClient())
