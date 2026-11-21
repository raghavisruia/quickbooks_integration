"""The Sync Monitor (P6-S16) and the page reads of an Accounts Manager (P6-S18), on the record map
rows of the recorded history import."""

import io

import frappe
from frappe.tests.classes.context_managers import set_user
from openpyxl import load_workbook

from quickbooks_migrate_sync.quickbooks_migrate_sync.page.quickbooks_review import quickbooks_review
from quickbooks_migrate_sync.quickbooks_migrate_sync.page.quickbooks_sync_monitor import (
	quickbooks_sync_monitor as page,
)
from quickbooks_migrate_sync.tests.test_history import HistoryTestCase
from quickbooks_migrate_sync.tests.utils import READER_USER, ensure_user


class TestMonitor(HistoryTestCase):
	def test_p6_s16_each_tab_has_the_right_count_and_filters_on_the_server(self):
		"""P6-S16: each status tab counts the rows of its status, the rows come from the server with
		the filters applied, and the paging total is the filtered count."""
		data = page.get_monitor(self.connection.name)
		counts = data["summary"]["counts"]
		for status in ("Synced", "In Review", "Excluded", "Failed"):
			expected = frappe.db.count(
				"QuickBooks Record Map", {"connection": self.connection.name, "status": status}
			)
			self.assertEqual(counts[status], expected, status)
		self.assertEqual(
			counts["All"], frappe.db.count("QuickBooks Record Map", {"connection": self.connection.name})
		)
		review = page.get_monitor(self.connection.name, status="In Review")
		self.assertTrue(review["rows"])
		self.assertEqual({r.status for r in review["rows"]}, {"In Review"})
		self.assertEqual(review["total"], counts["In Review"])
		invoices = page.get_monitor(self.connection.name, entity="Invoice")
		self.assertEqual({r.qbo_entity for r in invoices["rows"]}, {"Invoice"})
		self.assertEqual(invoices["summary"]["counts"]["All"], invoices["total"])

	def test_p6_s16_the_export_has_the_filtered_rows(self):
		"""P6-S16: the Excel export has a header and one line for each filtered row."""
		page.export_rows(self.connection.name, entity="Invoice")
		sheet = load_workbook(io.BytesIO(frappe.response["filecontent"])).active
		expected = frappe.db.count(
			"QuickBooks Record Map", {"connection": self.connection.name, "qbo_entity": "Invoice"}
		)
		self.assertEqual(sheet.max_row, expected + 1)
		self.assertEqual(frappe.response["type"], "binary")

	def test_p6_s18_an_accounts_manager_reads_the_pages_and_cannot_retry(self):
		"""P6-S18: an Accounts Manager reads the Sync Monitor and the Review page, sees no action, and
		cannot run the retry."""
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			monitor = page.get_monitor(self.connection.name)
			review = quickbooks_review.get_review(self.connection.name)
			self.assertFalse(monitor["can_write"])
			self.assertFalse(review["can_act"])
			self.assertTrue(review["rows"])
			with self.assertRaises(frappe.PermissionError):
				page.retry_rows(self.connection.name, "[]")
