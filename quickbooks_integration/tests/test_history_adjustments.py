"""The history import reads each inventory adjustment that the stock pre-check counts (C3): CDC
returns the last 29 days, and the InventoryValuationDetail report gives the IDs of the older ones."""

from frappe.tests import IntegrationTestCase

from quickbooks_integration.migrate.history_data import older_adjustment_ids, read_adjustments

OPENING, TODAY = "2026-06-30", "2026-12-15"
TITLES = ("Date", "Transaction Type", "Num", "Product/Service", "Qty", "Inventory Cost")


def row(kind, num, qty, qbo_id=None, date="2026-08-03"):
	return {"Date": date, "Transaction Type": kind, "Num": num, "Qty": qty, "TxnId": qbo_id}


def report_row(item, kind, num, qty, qbo_id):
	"""One data row in the QBO report format: the transaction ID is on the Transaction Type cell."""
	kind_cell = {"value": kind}
	if qbo_id:
		kind_cell["id"] = qbo_id
	values = ["2026-08-03", kind_cell, num, item, str(qty), "0"]
	return {"type": "Data", "ColData": [v if isinstance(v, dict) else {"value": v} for v in values]}


def adjustment(qbo_id, date):
	return {"Id": qbo_id, "TxnDate": date, "Line": []}


class FakeClient:
	def __init__(self, rows=(), cdc=(), country="US", report_fails=False, get_fails=()):
		self.connection = {"country": country}
		self.rows, self.recent = list(rows), list(cdc)
		self.report_fails, self.get_fails = report_fails, set(get_fails)
		self.read = []

	def cdc(self, entities, since):
		return {"CDCResponse": [{"QueryResponse": [{"InventoryAdjustment": self.recent}]}]}

	def report(self, name, params):
		if self.report_fails:
			raise Exception("report refused")
		return {
			"Columns": {"Column": [{"ColTitle": t} for t in TITLES]},
			"Rows": {"Row": self.rows},
		}

	def get(self, entity, qbo_id):
		self.read.append(qbo_id)
		if qbo_id in self.get_fails:
			raise Exception("not found")
		return {entity: adjustment(qbo_id, "2026-08-03")}


class TestOlderAdjustmentIds(IntegrationTestCase):
	def test_ids(self):
		cases = [
			# A start of an item is read by item_starts, not as an adjustment.
			("start row", {"A": [row("Inventory Adjust", "START", 5, "40")]}, set(), []),
			# CDC returned it already: a second read would post it twice.
			("known to CDC", {"A": [row("Inventory Adjust", "", 3, "41")]}, {"41"}, []),
			# One adjustment of two items has a row under each item.
			(
				"two items",
				{"A": [row("Inventory Adjust", "", 3, "42")], "B": [row("Inventory Adjust", "", -1, "42")]},
				set(),
				["42"],
			),
			("write-off", {"A": [row("Inventory Adjust", "", -20, "43")]}, set(), ["43"]),
			("other types", {"A": [row("Bill", "B1", 10, "44"), row("Invoice", "I1", -2, "45")]}, set(), []),
			("no ID", {"A": [row("Inventory Adjust", "", 2, None)]}, set(), []),
		]
		for name, detail, known, expected in cases:
			with self.subTest(name):
				self.assertEqual(older_adjustment_ids(detail, known), expected)


class TestReadAdjustments(IntegrationTestCase):
	def test_an_adjustment_older_than_cdc_is_read_by_id(self):
		client = FakeClient(
			rows=[
				report_row("Widget", "Inventory Adjust", "", 50, "70"),
				report_row("Widget", "Inventory Adjust", "", -1, "162"),
			],
			cdc=[adjustment("162", "2026-12-01")],
		)
		records, _detail, warnings = read_adjustments(client, OPENING, TODAY)
		self.assertEqual(sorted(r["Id"] for r in records), ["162", "70"])
		self.assertEqual(client.read, ["70"])
		self.assertEqual(warnings, [])

	def test_without_the_report_the_move_goes_on_with_the_cdc_warning(self):
		client = FakeClient(report_fails=True, cdc=[adjustment("162", "2026-12-01")])
		records, detail, warnings = read_adjustments(client, OPENING, TODAY)
		self.assertEqual([r["Id"] for r in records], ["162"])
		self.assertEqual(detail, {})
		self.assertIn("2026-07-01", warnings[0])

	def test_an_adjustment_that_qbo_does_not_return_is_named(self):
		client = FakeClient(rows=[report_row("Widget", "Inventory Adjust", "", 50, "70")], get_fails={"70"})
		records, _detail, warnings = read_adjustments(client, OPENING, TODAY)
		self.assertEqual(records, [])
		self.assertIn("70", warnings[0])

	def test_outside_the_us_no_adjustment_is_read_by_id(self):
		"""Outside the US an "Inventory Adjust" line is in the ledger entries, not the API."""
		client = FakeClient(rows=[report_row("Widget", "Inventory Adjust", "", 50, "70")], country="CA")
		records, _detail, warnings = read_adjustments(client, OPENING, TODAY)
		self.assertEqual((records, client.read, warnings), ([], [], []))
