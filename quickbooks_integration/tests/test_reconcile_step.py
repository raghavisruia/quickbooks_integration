"""The Reconcile step and the Books check page (it replaced the QuickBooks Reconciliation report on
4 Dec 2026): P4-S10, P4-S13, P1-S13."""

from unittest import mock

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.migrate import opening_jobs
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.quickbooks_integration.page.quickbooks_books_check import (
	quickbooks_books_check as books,
)
from quickbooks_integration.tests.test_opening import OpeningTestCase
from quickbooks_integration.tests.utils import READER_USER, ensure_user, make_connection


class TestReconcileStep(OpeningTestCase):
	def test_p4_s10_the_books_check_shows_each_check_with_a_match(self):
		"""P4-S10: the page shows a tab for each group of checks, the rows of each in their groups,
		and the verdict with the two counts. A run that matches has no row that differs."""
		self.outcome()
		data = books.get_books_check(self.connection.name)
		self.assertTrue(data["run"]["match"])
		self.assertTrue(data["match"])
		self.assertEqual(data["differs"], 0)
		keys = [t["key"] for t in data["tabs"]]
		self.assertEqual(keys[:2], ["records", "balances"])
		records = next(t for t in data["tabs"] if t["key"] == "records")
		names = {r["name"] for g in records["views"]["opening"] for r in g["rows"]}
		self.assertIn("Customer", names)
		self.assertNotIn("CompanyCurrency", names)
		groups = [g["name"] for g in records["views"]["opening"]]
		self.assertTrue(set(groups) <= {"Setup", "People & items", "Transactions"}, groups)
		self.assertEqual([s["label"] for s in data["stats"]], ["Masters & Transactions", "Ledger Balances"])

	def test_a_row_that_differs_says_why_and_offers_the_review(self):
		"""A count that differs names how many records are missing; an amount in review says so.
		The difference is ERPNext less QuickBooks, after the amount in review."""
		outcome = {
			"result": "FAIL",
			"checks": [
				{"check": "R1", "result": "FAIL", "rows": [{"entity": "Invoice", "qbo": 4, "erpnext": 3, "ok": False, "missing": ["37"]}]},
				{"check": "R2", "result": "FAIL", "rows": [{"label": "A/R", "qbo": 100, "erpnext": 80, "in_review": 20, "difference": 0, "ok": True}]},
				{"check": "R2 today", "result": "PASS", "rows": [{"label": "A/R", "qbo": 1, "erpnext": 1, "ok": True}]},
			],
		}
		view = books.view_of(self.connection.name, outcome)
		self.assertEqual(view["differs"], 1)
		invoice = view["tabs"][0]["views"]["opening"][0]["rows"][0]
		self.assertEqual((invoice["difference"], invoice["action"]), (-1, "review"))
		self.assertIn("1 QuickBooks record is not in ERPNext", invoice["note"])
		balances = view["tabs"][1]
		self.assertEqual(list(balances["views"]), ["opening", "today"])
		ar = balances["views"]["opening"][0]["rows"][0]
		self.assertTrue(ar["ok"])
		self.assertIn("is in review", ar["note"])

	def test_an_empty_books_check_says_where_the_check_runs(self):
		"""With no run, the page says where the check runs (the page shows the sentence)."""
		connection = make_connection("9800000000000062")
		self.assertIsNone(books.get_books_check(connection.name)["run"])
		with open(frappe.get_app_path("quickbooks_integration", "quickbooks_integration", "page", "quickbooks_books_check", "quickbooks_books_check.js")) as fh:
			self.assertIn("on the Move data step of the company setup", fh.read())

	def test_p4_s10_the_step_state_has_the_result_and_the_opening_runs(self):
		"""P4-S10: the Reconcile step reads the last result and the opening runs."""
		self.outcome()
		state = opening_jobs.reconcile_state(frappe.get_doc("QuickBooks Connection", self.connection.name))
		self.assertEqual(state["reconciliation"]["result"], "PASS")
		self.assertEqual({r["step"] for r in state["opening"]} >= {"opening:ledger", "opening:stock"}, True)

	def test_p4_s13_opening_and_reconciliation_need_the_earlier_steps(self):
		"""P4-S13: the opening step needs a passed check R1, and the reconciliation a complete migration."""
		connection = make_connection("9800000000000061")
		with self.assertRaises(frappe.ValidationError):
			opening_jobs.queue_opening(connection)
		with self.assertRaises(frappe.ValidationError):
			opening_jobs.queue_reconciliation(connection)

	def test_p1_s13_reader_can_read_the_result_and_cannot_start_a_job(self):
		"""P1-S13: a reader sees the Reconcile step and cannot start the opening or the reconciliation."""
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			# Phase 11: the result of the check shows on the Move data step, and the chain starts
			# the opening and the check.
			self.assertIn("result", page.get_migrate_state(self.connection.name))
			for call in (
				lambda: page.start_migration(self.connection.name),
				lambda: page.finish_setup(self.connection.name),
			):
				with self.assertRaises(frappe.PermissionError):
					call()

	def test_p4_s03_a_quickbooks_manager_job_makes_opening_invoices(self):
		"""P4-S03: a job runs as the QuickBooks Manager who started it. ERPNext checks the Item read
		permission inside the invoice, so the role has it (setup/roles.READ_DOCTYPES)."""
		from quickbooks_integration.migrate import opening_invoices
		from quickbooks_integration.migrate.opening_base import OpeningContext
		from quickbooks_integration.setup.roles import QUICKBOOKS_MANAGER, make_read_permissions

		make_read_permissions()
		self.assertTrue(
			frappe.db.exists("Custom DocPerm", {"parent": "Item", "role": QUICKBOOKS_MANAGER, "read": 1})
		)
		ensure_user("qms-only-manager@example.com", ["QuickBooks Manager"])
		record = {**self.data["invoices"][0], "Id": "QMS-MGR1"}
		# The class transaction keeps rows between tests. The savepoint removes this extra invoice.
		frappe.db.savepoint("qms_manager_invoice")
		self.addCleanup(frappe.db.rollback, save_point="qms_manager_invoice")
		with set_user("qms-only-manager@example.com"):
			row = {
				"type": "Invoice",
				"type_id": "QMS-MGR1",
				"party_id": record["CustomerRef"]["value"],
				"open_balance": 10,
			}
			data = {**self.data, "invoices": [record], "receivable": [row]}
			ctx = OpeningContext(frappe.get_doc("QuickBooks Connection", self.connection.name), data)
			made = opening_invoices.run(ctx, "invoices")
		self.assertEqual(len(made), 1)

	def test_p4_s12_every_opening_step_runs_as_a_quickbooks_manager(self):
		"""P4-S12: the whole opening run works for a QuickBooks Manager, and its result is the same."""
		from quickbooks_integration.migrate.opening import run_opening
		from quickbooks_integration.setup.roles import make_read_permissions

		make_read_permissions()
		ensure_user("qms-only-manager@example.com", ["QuickBooks Manager"])
		frappe.db.savepoint("qms_manager_opening")
		self.addCleanup(frappe.db.rollback, save_point="qms_manager_opening")
		# Remove the class run's opening documents, so the manager's run makes them again.
		for doctype in ("Journal Entry", "Stock Reconciliation", "Sales Invoice", "Purchase Invoice"):
			for name in frappe.get_all(
				doctype, filters={"qbo_connection": self.connection.name, "docstatus": 1}, pluck="name"
			):
				doc = frappe.get_doc(doctype, name)
				doc.flags.ignore_links = True
				doc.cancel()
		frappe.db.delete(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": ("in", ("Invoice", "Bill", "Opening"))},
		)
		# The reconciliation runs as the same user: R3 reads each party's balance (round 2 B4).
		with set_user("qms-only-manager@example.com"):
			runs = run_opening(frappe.get_doc("QuickBooks Connection", self.connection.name), self.data)
			outcome = self.outcome()
		self.assertGreater(sum(r.records_created for r in runs), 0)
		self.assertEqual(
			outcome["result"], "PASS", [c["check"] for c in outcome["checks"] if c["result"] != "PASS"]
		)
