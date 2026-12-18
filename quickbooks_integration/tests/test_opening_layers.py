"""OI-1: the FIFO layers of the opening stock. The rows copy the QBO sandbox cases of
18 December 2026 (QBC-0002, Plus, FIFO), where the replay matched QBO for all 12 items."""

from unittest.mock import MagicMock

from frappe.tests import UnitTestCase

from quickbooks_integration.migrate.opening_layers import opening_layers, replay


def row(date, kind, qty, rate, cost, num=""):
	return {
		"Date": date,
		"Transaction Type": kind,
		"Num": num,
		"Qty": str(qty),
		"Rate": str(rate),
		"Inventory Cost": str(cost),
	}


START = row("2026-11-01", "Inventory Starting Value", 0, 10, 0, "START")


class TestReplay(UnitTestCase):
	def test_two_bills_and_an_adjustment_keep_three_layers(self):
		layers, short = replay(
			[
				START,
				row("2026-12-01", "Bill", 10, 10, 100),
				row("2026-12-02", "Bill", 10, 20, 200),
				row("2026-12-03", "Inventory Adjust", 1, 20, 20, "12"),
			]
		)
		self.assertEqual(short, 0)
		self.assertEqual(layers, [["2026-12-01", 10, 10], ["2026-12-02", 10, 20], ["2026-12-03", 1, 20]])

	def test_a_sale_takes_the_oldest_layer_first(self):
		layers, _short = replay(
			[
				START,
				row("2026-12-01", "Bill", 10, 10, 100),
				row("2026-12-02", "Bill", 10, 20, 200),
				row("2026-12-03", "Invoice", -12, 10, -120),
			]
		)
		self.assertEqual(layers, [["2026-12-02", 8, 20]])

	def test_vendor_credit_correction_row_is_skipped(self):
		# QBO removes the line amount ($50), then adds a zero-quantity correction (+$40) on the
		# same document. The net removal is the FIFO cost ($10).
		layers, _short = replay(
			[
				START,
				row("2026-12-01", "Bill", 10, 10, 100),
				row("2026-12-02", "Bill", 10, 20, 200),
				row("2026-12-03", "Invoice", -3, 10, -30),
				row("2026-12-04", "Sales Receipt", -1, 10, -10),
				row("2026-12-05", "Credit Memo", 1, 20, 20),
				row("2026-12-06", "Vendor Credit", -1, 50, -50),
				row("2026-12-06", "Vendor Credit", 0, 40, 40),
				row("2026-12-07", "Expense", 2, 30, 60),
				row("2026-12-08", "Inventory Adjust", -1, 10, -10, "9"),
			]
		)
		self.assertEqual(sum(q for _d, q, _r in layers), 17)
		self.assertAlmostEqual(sum(q * r for _d, q, r in layers), 320)

	def test_a_shortage_is_filled_by_the_next_receipt(self):
		layers, short = replay(
			[START, row("2026-12-03", "Invoice", -5, 10, -50), row("2026-12-05", "Bill", 10, 12, 120)]
		)
		self.assertEqual(short, 0)
		self.assertEqual(layers, [["2026-12-05", 5, 12]])

	def test_an_open_shortage_is_reported(self):
		_layers, short = replay([START, row("2026-12-03", "Invoice", -5, 10, -50)])
		self.assertEqual(short, 5)


class TestOpeningLayers(UnitTestCase):
	def client(self, rows_by_item):
		report = {
			"Columns": {
				"Column": [
					{"ColTitle": t}
					for t in (
						"Product/Service",
						"Date",
						"Transaction Type",
						"Num",
						"Name",
						"Qty",
						"Rate",
						"Inventory Cost",
						"Qty On Hand",
						"Asset Value",
					)
				]
			},
			"Rows": {
				"Row": [
					{
						"type": "Section",
						"Header": {"ColData": [{"value": name}]},
						"Rows": {
							"Row": [
								{
									"type": "Data",
									"ColData": [{"value": name}]
									+ [
										{"value": r.get(k, "")}
										for k in (
											"Date",
											"Transaction Type",
											"Num",
											"Name",
											"Qty",
											"Rate",
											"Inventory Cost",
										)
									]
									+ [{"value": ""}, {"value": ""}],
								}
								for r in rows
							]
						},
					}
					for name, rows in rows_by_item.items()
				]
			},
		}
		client = MagicMock()
		client.report.return_value = report
		return client

	def test_layers_that_add_up_are_used_and_others_are_reported(self):
		client = self.client(
			{
				"Pump": [
					START,
					row("2026-12-01", "Bill", 10, 10, 100),
					row("2026-12-02", "Bill", 10, 20, 200),
				],
				"Fountain": [START, row("2026-12-01", "Bill", 2, 125, 250)],
			}
		)
		layers, issues = opening_layers(
			client, "2026-12-31", {"1": (20, 300.0), "2": (2, 999.0)}, {"1": "Pump", "2": "Fountain"}
		)
		self.assertEqual(layers["1"], [["2026-12-01", 10, 10], ["2026-12-02", 10, 20]])
		self.assertNotIn("2", layers)
		self.assertIn("2", issues)

	def test_the_newest_layer_takes_the_rounding(self):
		client = self.client({"Pipe": [START, row("2026-12-01", "Bill", 3, 3.333, 10)]})
		layers, _issues = opening_layers(client, "2026-12-31", {"1": (3, 10.01)}, {"1": "Pipe"})
		self.assertAlmostEqual(layers["1"][-1][1] * layers["1"][-1][2], 10.01)
