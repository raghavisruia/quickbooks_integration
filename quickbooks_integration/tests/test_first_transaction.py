"""The first QuickBooks transaction on the History step: one batch read, the earliest date wins."""

from types import SimpleNamespace

import frappe
from frappe.tests import UnitTestCase

from quickbooks_integration.setup import first_transaction as ft


class FakeClient:
	def __init__(self, answers):
		self.answers = answers
		self.calls = []

	def request(self, method, path, payload=None, **kwargs):
		self.calls.append((method, path, payload))
		return {"BatchItemResponse": self.answers}


def answer(entity, date):
	body = ft.BODY_KEYS.get(entity, entity)
	return {"bId": entity, "QueryResponse": {body: [{"TxnDate": date}]}}


class TestFirstTransaction(UnitTestCase):
	def setUp(self):
		self.connection = SimpleNamespace(name="QBC-TEST-FIRST")
		frappe.cache.delete_value(ft.cache_key(self.connection.name))

	def tearDown(self):
		frappe.cache.delete_value(ft.cache_key(self.connection.name))

	def test_one_batch_of_read_queries(self):
		client = FakeClient([])
		ft.oldest(client)
		self.assertEqual(len(client.calls), 1)
		method, path, payload = client.calls[0]
		self.assertEqual((method, path), ("POST", "batch"))
		queries = [item["Query"] for item in payload["BatchItemRequest"]]
		self.assertTrue(
			all(q.startswith("select * from ") and "orderby TxnDate maxresults 1" in q for q in queries)
		)
		self.assertNotIn("select * from Estimate orderby TxnDate maxresults 1", queries)
		self.assertNotIn("select * from InventoryAdjustment orderby TxnDate maxresults 1", queries)

	def test_the_earliest_date_wins_and_a_fault_is_skipped(self):
		client = FakeClient(
			[
				answer("Invoice", "2019-03-14"),
				answer("Bill", "2018-11-02"),
				answer("CreditCardPayment", "2020-01-01"),
				{"bId": "Deposit", "Fault": {"Error": [{"code": "5000"}]}},
				{"bId": "Transfer", "QueryResponse": {}},
			]
		)
		self.assertEqual(ft.oldest(client), {"date": "2018-11-02", "entity": "Bill"})

	def test_no_transactions(self):
		self.assertEqual(ft.oldest(FakeClient([{"bId": "Invoice", "QueryResponse": {}}])), {"date": None})

	def test_the_cache_stops_a_second_read(self):
		client = FakeClient([answer("Invoice", "2019-03-14")])
		first = ft.first_transaction(self.connection, client)
		again = ft.first_transaction(self.connection, client)
		self.assertEqual(first, again)
		self.assertEqual(len(client.calls), 1)

	def test_a_failed_read_shows_no_date_and_is_not_kept(self):
		class Refused:
			def request(self, *a, **k):
				raise Exception("The connection has no stored sign-in")

		self.assertEqual(ft.first_transaction(self.connection, Refused()), {"date": None})
		self.assertIsNone(frappe.cache.get_value(ft.cache_key(self.connection.name)))
