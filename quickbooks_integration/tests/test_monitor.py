"""The Sync Monitor (P6-S16) and the page reads of an Accounts Manager (P6-S18), on the record map
rows of the recorded history import."""

import io

import frappe
from frappe.tests.classes.context_managers import set_user
from openpyxl import load_workbook

from quickbooks_integration.quickbooks_integration.page.quickbooks_review import quickbooks_review
from quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor import (
	quickbooks_sync_monitor as page,
)
from quickbooks_integration.tests.test_history import HistoryTestCase
from quickbooks_integration.tests.utils import READER_USER, ensure_user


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


class TestSyncPageRows(HistoryTestCase):
	"""UX rules of the QuickBooks Sync page that need the recorded rows."""

	def setUp(self):
		super().setUp()
		# The class transaction keeps rows between tests: each test undoes its own changes.
		frappe.db.savepoint("qms_sync_page")
		self.addCleanup(frappe.db.rollback, save_point="qms_sync_page")

	def export_sheet(self, **filters):
		page.export_rows(self.connection.name, **filters)
		return list(load_workbook(io.BytesIO(frappe.response["filecontent"])).active.values)

	def test_the_export_is_the_table_in_the_words_of_the_page(self):
		"""The export has the page's columns and words: plain types, directions, and status labels,
		never a raw QuickBooks entity name, a stored origin, or a 0/1 flag."""
		from quickbooks_integration.engine.monitor_types import TYPE_LABELS

		header, *lines = self.export_sheet()
		self.assertEqual(
			header,
			(
				"Activity Date",
				"Transaction Date",
				"Activity",
				"Type",
				"ERPNext ID",
				"Party",
				"Amount",
				"Currency",
				"Transaction Status",
				"Sync Status",
				"Reason",
				"QuickBooks ID",
			),
		)
		self.assertTrue(lines)
		raw = {entity for entity, words in TYPE_LABELS.items() if entity != words}
		self.assertFalse({line[3] for line in lines} & raw)
		self.assertLessEqual({line[2] for line in lines}, {"Send to QuickBooks", "Copy to ERPNext", "", None})
		self.assertLessEqual({line[8] for line in lines}, {"Draft", "Submitted", "Cancelled", "", None})
		self.assertLessEqual(
			{line[9] for line in lines},
			{
				"Synced",
				"Queued",
				"Failed",
				"In Review",
				"Conflict",
				"Excluded",
				"Cancelled",
				"Failed to cancel",
				"Not sent",
			},
		)

	def test_the_transaction_date_comes_from_the_document_and_filters_the_rows(self):
		"""A row takes the date of its document, and Filter By "Transaction Date" makes From Date and To
		Date filter that date, not the time of the sync (the migrated history of a company syncs on one day)."""
		row = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": self.connection.name, "document_type": "Sales Invoice", "document_name": ("is", "set")},
			fields=["document_name", "transaction_date"],
			limit=1,
		)[0]
		posting = frappe.db.get_value("Sales Invoice", row.document_name, "posting_date")
		self.assertEqual(str(row.transaction_date), str(posting))
		day = str(posting)
		expected = frappe.db.count("QuickBooks Record Map", {"connection": self.connection.name, "transaction_date": day})
		by_transaction = page.get_monitor(
			self.connection.name, date_based_on="transaction_date", from_date=day, to_date=day, page_length=100
		)
		self.assertEqual(by_transaction["total"], expected)
		self.assertEqual({str(r.transaction_date) for r in by_transaction["rows"]}, {day})
		self.assertIn(row.document_name, {r.document_name for r in by_transaction["rows"]})
		# The same dates on the activity date find the rows synced that day, and the history synced today.
		by_activity = page.get_monitor(self.connection.name, from_date=day, to_date=day)
		self.assertNotIn(row.document_name, {r.document_name for r in by_activity["rows"]})
		searched = page.get_monitor(self.connection.name, search=frappe.as_json({"transaction_date": day}), page_length=100)
		self.assertEqual({str(r.transaction_date) for r in searched["rows"]}, {day})

	def test_the_export_is_named_after_the_company_and_the_tab(self):
		"""Two files in one folder say which is which."""
		page.export_rows(self.connection.name, tab="failed")
		self.assertEqual(
			frappe.response["filename"], f"QuickBooks Sync - {self.connection.company} - Failed.xlsx"
		)

	def test_the_export_limit_comes_with_the_data_and_the_server_keeps_it(self):
		"""The page knows the limit before the press; an export over it is refused with a title."""
		from unittest import mock

		from quickbooks_integration.engine import monitor_rows

		self.assertEqual(page.get_monitor(self.connection.name)["export_limit"], monitor_rows.EXPORT_LIMIT)
		with mock.patch.object(monitor_rows, "EXPORT_LIMIT", 1):
			with self.assertRaises(frappe.ValidationError):
				page.export_rows(self.connection.name)

	def test_a_page_past_the_end_shows_the_last_page(self):
		"""After a retry empties the last page, the page shows the new last page, not an empty table."""
		total = page.get_monitor(self.connection.name)["total"]
		data = page.get_monitor(self.connection.name, start=total + 100, page_length=20)
		self.assertTrue(data["rows"])
		self.assertEqual(data["start"], (total - 1) // 20 * 20)

	def test_a_row_in_review_links_its_review_item(self):
		"""The hover card of a row in review opens the review item, where the user fixes it."""
		name = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": self.connection.name, "status": "In Review"},
			pluck="name",
			limit=1,
		)[0]
		item = frappe.get_doc(
			{
				"doctype": "QuickBooks Review Item",
				"connection": self.connection.name,
				"record_map": name,
				"category": "Total Mismatch",
				"status": "Open",
				"summary": "QMS-TEST sample",
			}
		).insert(ignore_permissions=True)
		data = page.get_monitor(self.connection.name, tab="in_review", page_length=100)
		row = next(r for r in data["rows"] if r.name == name)
		self.assertEqual(row["review_item"], item.name)

	def test_retry_counts_only_the_rows_it_can_retry(self):
		"""Of the ticked rows, only a failure and a queued push with no job are sent; the toast count
		is that number."""
		from unittest import mock

		from frappe.utils import add_to_date, now_datetime

		names = frappe.get_all(
			"QuickBooks Record Map", filters={"connection": self.connection.name}, pluck="name", limit=3
		)
		failed, stale, synced = names
		old = add_to_date(now_datetime(), hours=-2)
		frappe.db.set_value("QuickBooks Record Map", failed, "status", "Failed", update_modified=False)
		frappe.db.set_value(
			"QuickBooks Record Map",
			stale,
			{"status": "Queued", "pending_operation": "create", "modified": old},
			update_modified=False,
		)
		frappe.db.set_value("QuickBooks Record Map", synced, "status", "Synced", update_modified=False)
		with mock.patch.object(frappe, "enqueue") as enqueue:
			result = page.retry_rows(self.connection.name, names)
		self.assertEqual(result, {"queued": 2})
		self.assertEqual(sorted(enqueue.call_args.kwargs["names"]), sorted([failed, stale]))
		rows = page.get_monitor(self.connection.name, tab="queued", page_length=100)["rows"]
		row = next(r for r in rows if r.name == stale)
		self.assertEqual((row["label"], row["can_retry"]), ("Not sent", True))
