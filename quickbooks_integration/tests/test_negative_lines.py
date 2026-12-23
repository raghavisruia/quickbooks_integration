"""Negative lines on invoices and bills (OI-10): the scan, the row, and the move on recorded data."""

import copy
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from quickbooks_integration.setup import negative_lines as nl
from quickbooks_integration.setup.check_groups import check_groups
from quickbooks_integration.tests.test_history import HistoryTestCase


def line(amount, kind="SalesItemLineDetail", item="1", qty=1, account=None, text=None):
	detail = {"ItemRef": {"value": item}, "Qty": qty, "UnitPrice": abs(amount)}
	if account:
		detail = {"AccountRef": {"name": account}}
	return {"Amount": amount, "DetailType": kind, kind: detail, "Description": text}


def doc(entity, lines, number="1"):
	return {"Id": number, "DocNumber": number, "Line": lines, "_entity": entity}


ITEMS = [
	{"Id": "1", "Name": "Diesel", "IncomeAccountRef": {"name": "Diesel Sales"}},
	{"Id": "2", "Name": "Gasoline", "TrackQtyOnHand": True, "ExpenseAccountRef": {"name": "COGS"}},
]


class TestScan(IntegrationTestCase):
	def test_negative_lines_with_their_account_and_document(self):
		found = nl.scan(
			[
				doc("Invoice", [line(100), line(-556.97, text="Price cut")], "21877"),
				doc("Bill", [line(-1.58, "AccountBasedExpenseLineDetail", account="MD Gasoline Tax")], "609"),
				doc("CreditMemo", [line(-5)]),
			],
			ITEMS,
		)
		self.assertEqual(found["count"], 2, "a credit memo is a return and keeps its lines")
		first, second = found["examples"]
		self.assertEqual(
			(first["text"], first["amount"], first["doc"], first["account"]),
			("Price cut", -556.97, "Invoice 21877", "Diesel Sales"),
		)
		self.assertEqual((second["doc"], second["account"]), ("Bill 609", "MD Gasoline Tax"))

	def test_stock_lines_stay_for_review(self):
		found = nl.scan(
			[
				doc("Invoice", [line(-20, item="2", qty=-1)]),
				doc("Bill", [line(-5, "ItemBasedExpenseLineDetail", item="2")]),
				doc("Invoice", [{"DetailType": "GroupLineDetail", "GroupLineDetail": {"Line": [line(-3)]}}]),
			],
			ITEMS,
		)
		self.assertEqual((found["count"], found["stock"]), (1, 2))

	def test_no_item_without_negative_lines(self):
		self.assertIsNone(nl.readiness_item(nl.scan([doc("Invoice", [line(10)])], ITEMS)))


REPORT = ({"key": nl.KEY, "severity": "action", "count": 339, "stock": 1, "examples": []},)


class TestRow(IntegrationTestCase):
	report = REPORT

	def test_open_without_a_rule_and_done_with_one(self):
		with patch("quickbooks_integration.engine.pattern_rules.rules_of", return_value={}):
			row = check_groups(list(self.report), "QBC-X")[0]["rows"][0]
		self.assertEqual((row["group"], row["count"], row["open"]), ("accounts", "339 lines", True))
		with patch(
			"quickbooks_integration.engine.pattern_rules.rules_of",
			return_value={"negative_amounts": frappe._dict(fix="retry")},
		):
			row = check_groups(list(self.report), "QBC-X")[0]["rows"][0]
		self.assertEqual((row["open"], row["rule"]), (False, "Deduct Row on the Line Account"))

	def test_the_exceptions_row_wins_when_records_wait(self):
		hooked = [{"key": "pattern:negative_amounts", "group": "accounts", "open": True}]
		with patch("quickbooks_integration.setup.check_groups.hook_rows", return_value=hooked):
			rows = check_groups(list(self.report), "QBC-X")[0]["rows"]
		self.assertEqual([r["key"] for r in rows], ["pattern:negative_amounts"])


class TestMove(HistoryTestCase):
	"""The recorded invoice QMS-TEST-H19 has a line of the service item "Hours", -1 x 20."""

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_negative")
		self.addCleanup(frappe.db.rollback, save_point="qms_negative")

	def process(self, entity, record):
		from quickbooks_integration.engine import inbound
		from quickbooks_integration.engine.mapper import MapperContext

		return inbound.process(MapperContext.for_connection(self.connection), entity, record)

	def copy_of(self, entity, marker, new_id):
		source = next(r for r in self.data["history"]["records"][entity] if r.get("PrivateNote") == marker)
		return {**copy.deepcopy(source), "Id": new_id, "DocNumber": new_id}

	def rule(self, fix):
		from quickbooks_integration.engine.pattern_rules import RULE

		frappe.get_doc(
			{"doctype": RULE, "connection": self.connection.name, "pattern": "negative_amounts", "fix": fix}
		).insert(ignore_permissions=True)

	def test_without_a_rule_the_invoice_waits_in_the_pattern(self):
		from quickbooks_integration.engine.patterns import pattern_of

		record = self.copy_of("Invoice", "QMS-TEST-H19", "QMS-NEG-1")
		self.assertEqual(self.process("Invoice", record), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "QMS-NEG-1"}
		)
		self.assertEqual(pattern_of(item).id, "negative_amounts")

	def test_with_the_rule_the_invoice_posts_with_a_deduct_row(self):
		self.rule("retry")
		record = self.copy_of("Invoice", "QMS-TEST-H19", "QMS-NEG-2")
		self.assertEqual(self.process("Invoice", record), "Synced")
		invoice = frappe.get_doc("Sales Invoice", {"qbo_id": "QMS-NEG-2"})
		self.assertEqual(flt(invoice.grand_total), 80)
		self.assertEqual([flt(r.qty) for r in invoice.items], [4])
		self.assertEqual([flt(r.tax_amount) for r in invoice.taxes if r.charge_type == "Actual"], [-20])

	def test_with_keep_the_invoice_stays_in_review(self):
		self.rule("keep")
		record = self.copy_of("Invoice", "QMS-TEST-H19", "QMS-NEG-3")
		self.assertEqual(self.process("Invoice", record), "In Review")

	def test_with_the_rule_a_bill_posts_with_a_deduct_row(self):
		bills = self.data["history"]["records"].get("Bill") or []
		source = next(
			(
				b
				for b in bills
				if any(l.get("DetailType") == "AccountBasedExpenseLineDetail" for l in b.get("Line") or [])
			),
			None,
		)
		if not source:
			self.skipTest("the recording has no bill with an account line")
		self.rule("retry")
		record = {**copy.deepcopy(source), "Id": "QMS-NEG-4", "DocNumber": "QMS-NEG-4"}
		first = next(l for l in record["Line"] if l.get("DetailType") == "AccountBasedExpenseLineDetail")
		record["Line"].append({**copy.deepcopy(first), "Id": "99", "Amount": -10, "Description": "Rebate"})
		record["TotalAmt"] = flt(record["TotalAmt"]) - 10
		status = self.process("Bill", record)
		reason = frappe.db.get_value("QuickBooks Record Map", {"qbo_id": "QMS-NEG-4"}, "reason")
		self.assertEqual(status, "Synced", reason)
		bill = frappe.get_doc("Purchase Invoice", {"qbo_id": "QMS-NEG-4"})
		deduct = [r for r in bill.taxes if r.add_deduct_tax == "Deduct"]
		self.assertEqual([(flt(r.tax_amount), r.description) for r in deduct], [(10, "Rebate")])
		self.assertEqual(flt(bill.grand_total), flt(record["TotalAmt"]))
