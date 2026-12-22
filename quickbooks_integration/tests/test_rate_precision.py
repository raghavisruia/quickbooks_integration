"""The decimals of unit prices (OI-9): the rule, the scan, the row, the gate and Accept."""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup import rate_precision as rp
from quickbooks_integration.setup.check_groups import rate_rows


def line(qty, price, amount, item="Dyed ULSDiesel", kind="SalesItemLineDetail"):
	return {
		"DetailType": kind,
		"Amount": amount,
		kind: {"Qty": qty, "UnitPrice": price, "ItemRef": {"name": item}},
	}


def doc(lines, number="1001", entity="Invoice"):
	return {"Id": number, "DocNumber": number, "Line": lines, "_entity": entity}


class TestRule(IntegrationTestCase):
	def test_the_decimals_that_give_back_the_amount(self):
		self.assertEqual(rp.line_decimals(700.1, 0.0026, 1.82), 4)
		self.assertEqual(rp.line_decimals(1000, 3.1032, 3103.20), 4)
		self.assertEqual(rp.line_decimals(2, 5, 10), 0)
		self.assertEqual(rp.line_decimals(None, 12.5, 12.5), 1)

	def test_float_noise_does_not_count(self):
		self.assertEqual(rp.line_decimals(1000, 3.10320000001, 3103.20), 4)

	def test_an_amount_that_is_not_qty_times_price(self):
		self.assertIsNone(rp.line_decimals(2, 5, 11))

	def test_the_digits_of_an_item_price(self):
		self.assertEqual(rp.price_decimals(0.001), 3)
		self.assertEqual(rp.price_decimals(12.5), 1)

	def test_lines_of_a_bundle_and_of_a_bill(self):
		record = doc(
			[
				{"DetailType": "GroupLineDetail", "GroupLineDetail": {"Line": [line(100, 1.2346, 123.46)]}},
				line(3, 2.5, 7.5, kind="ItemBasedExpenseLineDetail"),
				{"DetailType": "SubTotalLineDetail", "Amount": 130.96},
			]
		)
		self.assertEqual(len(list(rp.record_lines(record))), 2)
		self.assertEqual(rp.record_decimals(record), 4)


class TestScan(IntegrationTestCase):
	def test_the_report_keeps_counts_and_examples(self):
		found = rp.scan(
			[doc([line(700.1, 0.0026, 1.82), line(1000, 3.1032, 3103.2), line(2, 5, 10)])],
			[{"Name": "LUST Tax", "UnitPrice": 0.001}, {"Name": "Fee", "PurchaseCost": 12.5}],
		)
		item = rp.readiness_item(found)
		self.assertEqual(item["decimals"], 4)
		self.assertEqual(item["counts"], {"3": 1, "4": 2})
		self.assertEqual(item["examples"][0]["d"], 4)
		self.assertEqual(item["severity"], "action")

	def test_no_item_when_two_decimals_are_enough(self):
		self.assertIsNone(rp.readiness_item(rp.scan([doc([line(2, 5.25, 10.5)])], [])))
		self.assertIsNone(rp.readiness_item(None))

	def test_one_batch_that_only_reads(self):
		class Client:
			def __init__(self):
				self.calls = []

			def request(self, method, path, payload=None, **kw):
				self.calls.append((method, path, payload))
				answers = [{"bId": "Invoice:desc", "QueryResponse": {"Invoice": [{"Id": "1"}]}}]
				answers.append({"bId": "Invoice:asc", "QueryResponse": {"Invoice": [{"Id": "1"}]}})
				return {"BatchItemResponse": answers}

		client = Client()
		records = rp.read_sample(client)
		self.assertEqual(len(client.calls), 1)
		queries = [i["Query"] for i in client.calls[0][2]["BatchItemRequest"]]
		self.assertTrue(all(q.startswith("select * from ") for q in queries))
		self.assertEqual(len(records), 1, "the same record from both ends is kept once")


ITEM = {"key": rp.KEY, "decimals": 4, "counts": {"3": 2, "4": 5}, "examples": []}


class TestRowAndGate(IntegrationTestCase):
	item = ITEM

	def test_the_row_is_open_and_holds_while_the_site_keeps_fewer(self):
		with patch.object(rp, "site_decimals", return_value=2):
			row = rate_rows([self.item])[0]
		self.assertTrue(row["open"])
		self.assertTrue(row["holds"])
		self.assertEqual(row["group"], "prices")
		self.assertEqual(row["count"], "7 prices")

	def test_the_row_is_done_when_the_site_keeps_enough(self):
		with patch.object(rp, "site_decimals", return_value=5):
			row = rate_rows([self.item])[0]
		self.assertFalse(row["open"])
		self.assertFalse(row["holds"])
		self.assertEqual(row["rule"], "Rates keep 5 decimals")

	def test_the_start_refuses_while_the_row_is_open(self):
		from quickbooks_integration.setup.migration import accept_readiness

		connection = frappe._dict(readiness_report=json.dumps([self.item]))
		connection.db_set = lambda *a, **k: None
		with patch.object(rp, "site_decimals", return_value=2), self.assertRaises(frappe.ValidationError):
			accept_readiness(connection)
		with patch.object(rp, "site_decimals", return_value=4):
			accept_readiness(connection)
		self.assertEqual(connection.readiness_accepted, 1)

	def test_the_move_names_the_decimals(self):
		# The package first, as the other tests do: posting alone meets an old import cycle.
		from quickbooks_integration.mappers.transactions import base, posting

		decimals_reason = posting.decimals_reason

		record = doc([line(1000, 3.1032, 3103.2)])
		with patch.object(rp, "site_decimals", return_value=2):
			self.assertIn("need 4 decimals, and ERPNext keeps 2", decimals_reason(record))
		with patch.object(rp, "site_decimals", return_value=4):
			self.assertIsNone(decimals_reason(record))


class TestAccept(IntegrationTestCase):
	def setUp(self):
		self.before = set(frappe.get_all("Property Setter", filters={"property": "precision"}, pluck="name"))

	def tearDown(self):
		for name in (
			set(frappe.get_all("Property Setter", filters={"property": "precision"}, pluck="name"))
			- self.before
		):
			frappe.delete_doc("Property Setter", name, force=True)
		for doctype in rp.TABLES:
			frappe.clear_cache(doctype=doctype)

	def test_accept_sets_the_rates_and_keeps_the_amounts(self):
		amount_before = frappe.get_meta("Sales Invoice Item").get_field("amount").precision
		rp.set_precision(5)
		self.assertEqual(rp.site_decimals(), 5)
		self.assertEqual(frappe.get_meta("Sales Invoice Item").get_field("amount").precision, amount_before)
		made = frappe.get_all(
			"Property Setter", filters={"property": "precision", "value": "5"}, pluck="name"
		)
		self.assertTrue(made)
		rp.set_precision(5)
		again = frappe.get_all(
			"Property Setter", filters={"property": "precision", "value": "5"}, pluck="name"
		)
		self.assertEqual(sorted(made), sorted(again), "a second Accept adds nothing")
