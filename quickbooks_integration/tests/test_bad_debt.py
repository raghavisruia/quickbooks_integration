"""Bad Debt lines on invoices (Step 5.9): found by the account, a Journal Entry after Accept."""

import copy
import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from quickbooks_integration.setup import bad_debt as bd
from quickbooks_integration.setup import negative_lines as nl
from quickbooks_integration.setup.check_groups import check_groups
from quickbooks_integration.tests.test_history import HistoryTestCase

DATA = {
	"Account": [
		{"Id": "61", "Name": "Bad Debt", "AccountSubType": "BadDebts"},
		{"Id": "40", "Name": "Sales", "AccountSubType": "SalesOfProductIncome"},
	],
	"Item": [
		{"Id": "7", "Name": "Bad Debt", "IncomeAccountRef": {"value": "61"}},
		{"Id": "8", "Name": "Sales", "IncomeAccountRef": {"value": "40"}},
	],
}


def line(amount, item, account=None):
	detail = {"ItemRef": {"value": item, "name": "x"}, "Qty": 1, "UnitPrice": amount}
	if account:
		detail["ItemAccountRef"] = {"value": account}
	return {"Amount": amount, "DetailType": "SalesItemLineDetail", "SalesItemLineDetail": detail}


class TestFind(IntegrationTestCase):
	def test_by_the_account_not_by_the_name(self):
		ids = bd.bad_ids(DATA)
		self.assertEqual((ids["accounts"], ids["items"]), (["61"], ["7"]))
		self.assertTrue(bd.line_is_bad_debt(line(-27.21, "8", account="61"), ids))
		self.assertTrue(bd.line_is_bad_debt(line(-5, "7"), ids))
		self.assertFalse(
			bd.line_is_bad_debt(line(-0.93, "8", account="40"), ids), "item Sales on the sales account"
		)

	def test_the_report_keeps_the_ids_and_the_lines(self):
		sample = [
			{"Id": "1", "DocNumber": "214", "_entity": "Invoice", "Line": [line(100, "8"), line(-27.21, "7")]}
		]
		item = bd.readiness_item(DATA, sample)
		self.assertEqual((item["count"], item["accounts"], item["items"]), (1, ["61"], ["7"]))
		self.assertIsNone(bd.readiness_item({"Account": [], "Item": []}, sample))
		self.assertEqual(bd.readiness_item(DATA, None)["count"], 0, "the ids stay with no sample")

	def test_negative_lines_leave_bad_debt_out(self):
		sample = [{"Id": "1", "_entity": "Invoice", "Line": [line(-27.21, "7"), line(-3, "8")]}]
		self.assertEqual(nl.scan(sample, DATA["Item"], bd.bad_ids(DATA))["count"], 1)

	def test_the_row_is_in_invoices_and_payments(self):
		report = [{"key": bd.KEY, "count": 12, "examples": []}]
		with patch("quickbooks_integration.engine.pattern_rules.rules_of", return_value={}):
			groups = check_groups(report, "QBC-X")
		row = groups[0]["rows"][0]
		self.assertEqual(
			(groups[0]["key"], row["title"], row["count"], row["open"]),
			("payments", "Bad Debt Lines on Invoices", "12 lines", True),
		)
		self.assertEqual([o["id"] for o in row["options"]], ["retry", "deduct", "keep"])


class TestMove(HistoryTestCase):
	"""A copy of the recorded invoice QMS-TEST-H02 with one more line of -15 on the recorded account
	15 (Office Expenses), which the report names a Bad Debt account for this test."""

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_bad_debt")
		self.addCleanup(frappe.db.rollback, save_point="qms_bad_debt")
		report = json.loads(self.connection.readiness_report or "[]")
		report = [i for i in report if i.get("key") != bd.KEY] + [
			{"key": bd.KEY, "accounts": ["15"], "items": []}
		]
		self.connection.readiness_report = json.dumps(report)

	def record(self, new_id):
		source = next(
			r for r in self.data["history"]["records"]["Invoice"] if r.get("PrivateNote") == "QMS-TEST-H02"
		)
		record = {**copy.deepcopy(source), "Id": new_id, "DocNumber": new_id}
		first = next(x for x in record["Line"] if x.get("DetailType") == "SalesItemLineDetail")
		extra = copy.deepcopy(first)
		extra.update({"Id": "98", "Amount": -15, "Description": "Bad Debt"})
		extra["SalesItemLineDetail"].update(
			{"Qty": 1, "UnitPrice": -15, "ItemAccountRef": {"value": "15", "name": "Office Expenses"}}
		)
		record["Line"].append(extra)
		self.sale = flt(record["TotalAmt"])
		record["TotalAmt"] = self.sale - 15
		return record

	def process(self, record):
		from quickbooks_integration.engine import inbound
		from quickbooks_integration.engine.mapper import MapperContext

		return inbound.process(MapperContext.for_connection(self.connection), "Invoice", record)

	def rule(self, fix):
		frappe.get_doc(
			{
				"doctype": "QuickBooks Pattern Rule",
				"connection": self.connection.name,
				"pattern": bd.PATTERN,
				"fix": fix,
			}
		).insert(ignore_permissions=True)

	def test_without_a_rule_the_invoice_waits_in_the_pattern(self):
		from quickbooks_integration.engine.patterns import pattern_of

		self.assertEqual(self.process(self.record("QMS-BD-1")), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "QMS-BD-1"}
		)
		self.assertEqual(pattern_of(item).id, "bad_debt_lines")

	def test_journal_entry_against_the_invoice_on_its_date(self):
		self.rule("retry")
		self.assertEqual(self.process(self.record("QMS-BD-2")), "Synced")
		invoice = frappe.get_doc("Sales Invoice", {"qbo_id": "QMS-BD-2"})
		self.assertEqual(flt(invoice.grand_total), self.sale, "the invoice keeps its sale amount")
		row = frappe.get_doc(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": "Invoice", "qbo_id": "QMS-BD-2"},
		)
		self.assertEqual(row.second_document_type, "Journal Entry")
		je = frappe.get_doc("Journal Entry", row.second_document_name)
		self.assertEqual((je.docstatus, str(je.posting_date)), (1, str(invoice.posting_date)))
		debit = [r for r in je.accounts if flt(r.debit_in_account_currency)]
		credit = [r for r in je.accounts if flt(r.credit_in_account_currency)]
		self.assertEqual([flt(r.debit_in_account_currency) for r in debit], [15])
		self.assertEqual(
			(credit[0].reference_type, credit[0].reference_name, flt(credit[0].credit_in_account_currency)),
			("Sales Invoice", invoice.name, 15),
		)
		self.assertEqual(
			flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), self.sale - 15
		)

	def test_deduct_row_on_the_bad_debt_account(self):
		self.rule("deduct")
		self.assertEqual(self.process(self.record("QMS-BD-3")), "Synced")
		invoice = frappe.get_doc("Sales Invoice", {"qbo_id": "QMS-BD-3"})
		self.assertEqual(flt(invoice.grand_total), self.sale - 15)
		self.assertEqual([flt(r.tax_amount) for r in invoice.taxes if r.description == "Bad Debt"], [-15])
