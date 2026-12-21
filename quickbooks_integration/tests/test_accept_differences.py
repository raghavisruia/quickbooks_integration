"""Accept the differences and start the sync (mock cycle, X31). D2 holds the sync until the books
match. A user who can change the connection may accept the rows that still differ instead."""

import os
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import finish
from quickbooks_integration.tests.utils import READER_USER, ensure_user, make_connection

FINISH = "quickbooks_integration.setup.finish"


class TestAcceptDifferences(IntegrationTestCase):
	def setUp(self):
		frappe.db.savepoint("qms_accept")
		self.addCleanup(frappe.db.rollback, save_point="qms_accept")
		self.connection = make_connection(
			"9800000000000931", migration_complete=1, sync_after_move="Two-way Sync"
		)

	def test_accept_is_offered_only_when_rows_differ_after_the_move(self):
		self.assertTrue(finish.can_accept(self.connection, 10))
		self.assertFalse(finish.can_accept(self.connection, 0))
		self.assertFalse(finish.can_accept(self.connection, None))
		self.connection.reconciled = 1
		self.assertFalse(finish.can_accept(self.connection, 10), "the books match already")
		self.connection.reconciled, self.connection.sync_after_move = 0, "Migrate"
		self.assertFalse(finish.can_accept(self.connection, 10), "no sync was chosen")

	def test_accept_marks_the_books_reconciled_notes_it_and_finishes(self):
		with (
			mock.patch(f"{FINISH}.latest_differences", return_value=10),
			mock.patch(f"{FINISH}.finish_setup", return_value={"mode": "Two-way Sync"}) as done,
		):
			result = finish.accept_differences(self.connection)
		self.assertEqual(result["mode"], "Two-way Sync")
		done.assert_called_once()
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", self.connection.name, "reconciled"), 1)
		note = frappe.get_all(
			"Comment",
			filters={"reference_doctype": "QuickBooks Connection", "reference_name": self.connection.name},
			pluck="content",
		)
		self.assertTrue(any("accepted 10 rows" in n for n in note), note)

	def test_accept_with_nothing_that_differs_is_refused(self):
		with (
			mock.patch(f"{FINISH}.latest_differences", return_value=0),
			self.assertRaises(frappe.ValidationError),
		):
			finish.accept_differences(self.connection)
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", self.connection.name, "reconciled"), 0)

	def test_a_reader_cannot_accept(self):
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER), self.assertRaises(frappe.PermissionError):
			page.accept_differences(self.connection.name)

	def test_the_done_screen_offers_start_with_differences(self):
		"""Design of 20 Dec 2026: "Start with Differences…" opens a dialog with a tick, and its
		Start Sync accepts the rows that differ."""
		path = os.path.join(
			frappe.get_app_path("quickbooks_integration"),
			"public",
			"js",
			"quickbooks_setup",
			"steps_done.js",
		)
		with open(path) as fh:
			js = fh.read()
		self.assertIn('label: __("Start with Differences…")', js)
		self.assertIn('label: __("I accept these differences")', js)
		self.assertIn('this.call("accept_differences", { connection: this.connection })', js)
