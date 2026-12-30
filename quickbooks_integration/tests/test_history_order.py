"""The history import posts a document before each payment that applies to it, also when QuickBooks
dates the payment before the document."""

from frappe.tests import IntegrationTestCase

from quickbooks_integration.migrate.history import ordered


def record(record_id: str, date: str, *links: tuple[str, str]) -> dict:
	lines = [{"LinkedTxn": [{"TxnType": entity, "TxnId": linked_id} for entity, linked_id in links]}]
	return {"Id": record_id, "TxnDate": date, "Line": lines if links else []}


class TestHistoryOrder(IntegrationTestCase):
	def test_order(self):
		cases = [
			(
				"a payment dated before one of its invoices comes after that invoice",
				{
					"Invoice": [record("831", "2026-11-11"), record("885", "2026-12-10")],
					"Payment": [record("832", "2026-11-21", ("Invoice", "831"), ("Invoice", "885"))],
				},
				[("Invoice", "831"), ("Invoice", "885"), ("Payment", "832")],
			),
			(
				"a payment after its invoice keeps its own date among other documents",
				{
					"Invoice": [record("1", "2026-01-05"), record("3", "2026-01-20")],
					"Payment": [record("2", "2026-01-10", ("Invoice", "1"))],
				},
				[("Invoice", "1"), ("Payment", "2"), ("Invoice", "3")],
			),
			(
				"on one date the invoice comes before the payment",
				{
					"Payment": [record("2", "2026-02-01", ("Invoice", "1"))],
					"Invoice": [record("1", "2026-02-01")],
				},
				[("Invoice", "1"), ("Payment", "2")],
			),
			(
				"a link to a document outside the import does not move the payment",
				{
					"Invoice": [record("5", "2026-03-10")],
					"Payment": [record("4", "2026-03-01", ("Invoice", "99"))],
				},
				[("Payment", "4"), ("Invoice", "5")],
			),
		]
		for name, records, expected in cases:
			with self.subTest(name):
				self.assertEqual([(entity, r["Id"]) for entity, r in ordered(records)], expected)
