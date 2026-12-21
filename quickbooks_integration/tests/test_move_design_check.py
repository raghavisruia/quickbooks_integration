"""Check Your Data and the screen after the move (design of 20 Dec 2026).

Check Your Data puts the readiness report under headings, with the open rows first, and other
modules add rows through a hook. The books result names the day of each check, so the screen
after the move can group the checks that differ by date."""

import json
import os
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup import check_groups as cg
from quickbooks_integration.setup.books_result import books_result
from quickbooks_integration.setup.migration import migrate_view
from quickbooks_integration.setup.readiness import item
from quickbooks_integration.tests.utils import make_connection

HOOK_PATH = "quickbooks_integration.tests.test_move_design_check.pattern_rows"
FAILING_HOOK = "quickbooks_integration.tests.test_move_design_check.failing_rows"


def pattern_rows(connection):
	"""A stand-in for the data patterns of the Exceptions page: one row with a rule, one open."""
	return [
		cg.check_row(
			"zero",
			"accounts",
			"Entries with No Amount",
			"17 records",
			is_open=False,
			rule="Leave Out the Empty Line",
		),
		cg.check_row(
			"writeoff",
			"payments",
			"Write-Off Added After Payment",
			"719 records",
			action="Choose Fix",
			target={"type": "route", "route": ["quickbooks-review"], "options": {"pattern": "writeoff"}},
		),
	]


def failing_rows(connection):
	raise ValueError("boom")


def report_with_everything():
	tax_ids = item(
		"masked_tax_ids", "warning", "Tax IDs are masked", "3 suppliers have one.", 3, ["A", "B", "C"]
	)
	shortage = item("stock_shortage", "action", "Stock goes below zero: Pipe", "From 2026-01-02.", 1)
	shortage["shortage"] = {"item": "Pipe", "lowest": -5}
	return [
		tax_ids,
		item("payroll", "info", "Payroll is not included", "Payroll data does not move."),
		item(
			"name_collision",
			"action",
			"Name collision: Acme",
			"Acme exists as Customer in QuickBooks, Supplier in ERPNext.",
			1,
			["Acme"],
		),
		item(
			"name_collision",
			"action",
			"Name collision: Bolt",
			"Bolt exists as Customer in QuickBooks, Customer in ERPNext.",
			1,
			["Bolt"],
		),
		shortage,
	]


class TestCheckYourData(IntegrationTestCase):
	def test_the_rows_stand_under_their_headings_with_title_count_and_arrow(self):
		groups = cg.check_groups(report_with_everything())
		self.assertEqual([g["key"] for g in groups], ["parties", "stock"])
		parties, stock = groups
		self.assertEqual(parties["label"], "Customers and Suppliers")
		self.assertEqual(parties["state"], "", "a group with an open row has no Done")
		tax, names = parties["rows"]
		self.assertEqual(
			(tax["title"], tax["count"], tax["action"]),
			("Supplier Tax IDs Hidden by QuickBooks", "3 suppliers", "See the Suppliers"),
		)
		self.assertEqual(tax["names"], ["A", "B", "C"])
		self.assertEqual((names["title"], names["count"]), ("Names Used Twice", "2 names"))
		self.assertEqual(len(names["names"]), 2)
		self.assertEqual(stock["rows"][0]["count"], "1 item")
		self.assertEqual(stock["rows"][0]["target"], {"type": "shortages"})

	def test_counts_of_one_use_the_singular(self):
		report = [
			item("masked_tax_ids", "warning", "t", "d", 1, ["A"]),
			item("name_collision", "action", "t", "d", 1, ["A"]),
		]
		rows = cg.readiness_rows(report)
		self.assertEqual([r["count"] for r in rows], ["1 supplier", "1 name"])
		self.assertEqual(cg.plural(1250, "1 item", "{0} items"), "1,250 items")

	def test_a_check_with_no_tax_ids_and_no_problem_has_no_rows(self):
		report = [item("masked_tax_ids", "warning", "t", "d", 0), item("payroll", "info", "t", "d")]
		self.assertEqual(cg.check_groups(report), [])

	def test_a_stock_check_that_did_not_run_offers_check_again(self):
		report = [item("stock_shortage", "action", "Stock check did not run", "Click Check again.", 1)]
		row = cg.check_groups(report)[0]["rows"][0]
		self.assertEqual(
			(row["title"], row["action"], row["target"]),
			("Stock Check Did Not Run", "Check Again", {"type": "check"}),
		)
		self.assertEqual(row["detail"], "Click Check again.")

	def test_other_modules_add_rows_through_the_hook_and_done_groups_say_done(self):
		with mock.patch.object(frappe, "get_hooks", return_value=[HOOK_PATH]):
			groups = cg.check_groups([], connection=frappe._dict(name="x"))
		self.assertEqual([g["key"] for g in groups], ["accounts", "payments"])
		accounts, payments = groups
		self.assertEqual(accounts["state"], "Done")
		self.assertEqual(accounts["rows"][0]["rule"], "Leave Out the Empty Line")
		self.assertEqual(payments["state"], "")
		self.assertEqual(payments["rows"][0]["target"]["options"], {"pattern": "writeoff"})

	def test_open_rows_come_first(self):
		rows = [
			cg.check_row("a", "stock", "Done one", "1", is_open=False),
			cg.check_row("b", "stock", "Open one", "2"),
		]
		with mock.patch.object(cg, "readiness_rows", return_value=rows):
			group = cg.check_groups([{"key": "x"}])[0]
		self.assertEqual([r["key"] for r in group["rows"]], ["b", "a"])

	def test_a_failing_hook_adds_nothing_and_logs(self):
		with (
			mock.patch.object(frappe, "get_hooks", return_value=[FAILING_HOOK]),
			mock.patch.object(frappe, "log_error") as log,
		):
			self.assertEqual(cg.hook_rows(frappe._dict(name="x")), [])
		log.assert_called_once()

	def test_the_notes_leave_out_what_the_rows_show(self):
		notes = cg.note_items(report_with_everything())
		self.assertEqual([n["key"] for n in notes], ["payroll"])


class TestMoveDataView(IntegrationTestCase):
	def setUp(self):
		frappe.db.savepoint("qms_move_design")
		self.addCleanup(frappe.db.rollback, save_point="qms_move_design")
		self.connection = make_connection(
			"9800000000002012", migration_complete=1, sync_after_move="Two-way Sync"
		)

	def test_the_step_view_holds_the_groups_and_the_notes(self):
		self.connection.db_set("readiness_report", json.dumps(report_with_everything()))
		self.connection.reload()
		view = migrate_view(self.connection)
		self.assertEqual([g["key"] for g in view["check_groups"]], ["parties", "stock"])
		self.assertEqual([n["key"] for n in view["check_notes"]], ["payroll"])

	def test_with_no_report_the_view_has_no_groups(self):
		view = migrate_view(self.connection)
		self.assertEqual((view["check_groups"], view["check_notes"]), ([], []))

	def test_the_books_result_names_the_day_of_each_check(self):
		detail = {
			"result": "FAIL",
			"checks": [
				{"check": "R2", "result": "FAIL", "rows": [{"ok": False}, {"ok": False}, {"ok": True}]},
				{"check": "R3 today", "result": "FAIL", "rows": [{"ok": False}]},
				{"check": "R5", "result": "PASS", "rows": []},
			],
		}
		frappe.get_doc(
			{
				"doctype": "QuickBooks Sync Run",
				"connection": self.connection.name,
				"run_type": "Reconciliation",
				"step": "reconcile",
				"status": "Completed",
				"detail": json.dumps(detail),
			}
		).insert()
		result = books_result(self.connection)
		self.assertFalse(result["match"])
		by_check = {c["check"]: c for c in result["checks"]}
		r2 = by_check["Each account has the same balance"]
		self.assertEqual((r2["when"], r2["differences"], r2["ok"]), ("opening", 2, False))
		r3 = by_check["Each customer and supplier owes the same amount"]
		self.assertEqual(r3["when"], "today")
		self.assertTrue(r3["label"].endswith("today"))
		self.assertTrue(by_check["The opening balance account is zero"]["ok"])


class TestMoveDataScreens(IntegrationTestCase):
	"""The two screens are page scripts. Their parts must be present and loaded in this order."""

	def read(self, relative):
		with open(os.path.join(frappe.get_app_path("quickbooks_integration"), relative)) as fh:
			return fh.read()

	def test_the_page_loads_the_new_screens_after_the_move_file(self):
		files = frappe.get_hooks("page_js")["quickbooks-setup"]
		migrate = files.index("public/js/quickbooks_setup/steps_migrate.js")
		self.assertGreater(files.index("public/js/quickbooks_setup/steps_check.js"), migrate)
		self.assertGreater(files.index("public/js/quickbooks_setup/steps_done.js"), migrate)

	def test_check_your_data_uses_the_parts_of_the_design(self):
		js = self.read("public/js/quickbooks_setup/steps_check.js")
		for part in (
			"P.band(",
			"P.check_row(",
			"flush: true",
			'__("Check Your Data")',
			'__("Start Migration")',
		):
			self.assertIn(part, js)

	def test_the_done_screen_has_the_two_steps_and_the_accept_dialog(self):
		js = self.read("public/js/quickbooks_setup/steps_done.js")
		for part in (
			'__("Before the Sync Starts")',
			'__("1 record waits in Exceptions")',
			'__("The books match")',
			'__("Start Sync")',
			'__("Start with Differences…")',
			'__("I accept these differences")',
			'this.call("accept_differences", { connection: this.connection })',
			'__("The Sync Is On")',
		):
			self.assertIn(part, js)
		# The move file sends the end of the move to the done screen.
		self.assertIn(
			"return this.paint_done($holder, view);", self.read("public/js/quickbooks_setup/steps_migrate.js")
		)
