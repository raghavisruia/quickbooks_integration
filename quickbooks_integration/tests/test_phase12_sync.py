"""Phase 12: the QuickBooks row on documents and the QuickBooks Sync page (P12-S01 to P12-S11).

The class uses the recorded US migration of tests/test_history.py, so it has synced invoices,
rows in review, and excluded rows.
"""

import os
from unittest import mock

import frappe

from quickbooks_integration.api import document_sync
from quickbooks_integration.engine import monitor
from quickbooks_integration.engine.monitor_types import TYPE_LABELS, type_label, words_of
from quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor import (
	quickbooks_sync_monitor as page,
)
from quickbooks_integration.tests.test_history import HistoryTestCase


def source(relative: str) -> str:
	with open(os.path.join(frappe.get_app_path("quickbooks_integration"), relative)) as fh:
		return fh.read()


BADGE_JS = "public/js/qbo_form_badge.js"
PAGE_JS = "quickbooks_integration/page/quickbooks_sync_monitor/quickbooks_sync_monitor.js"


class TestPhase12Sync(HistoryTestCase):
	def setUp(self):
		super().setUp()
		self.connection.db_set(
			{"mode": "One-way Sync", "migration_complete": 1, "reconciled": 1, "paused": 0}
		)

	def invoice_row(self, status: str = "Synced"):
		row = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": self.connection.name, "document_type": "Sales Invoice", "status": status},
			fields=["name", "document_name"],
			limit=1,
		)
		self.assertTrue(row, f"the recorded data has a {status} invoice")
		return row[0]

	def test_p12_s01_a_synced_invoice_shows_the_green_synced_row_after_the_meta_details(self):
		"""P12-S01: a synced Sales Invoice gives the label Synced in green, with the time of the sync.
		The row goes after .sidebar-meta-details, with the logo and the caption QuickBooks."""
		row = self.invoice_row()
		status = document_sync.get_document_sync("Sales Invoice", row.document_name)
		self.assertEqual((status["label"], status["theme"]), ("Synced", "green"))
		self.assertTrue(status["last_synced"])
		self.assertEqual(status["link"]["label"], "Open in QuickBooks")
		js = source(BADGE_JS)
		# The sidebar of this form, not of a hidden form (round 1 of phase 12).
		self.assertIn('$(frm.page.sidebar).find(".sidebar-meta-details").first().after($section)', js)
		# W-25: the logo has the 16px size of the native row icons, and the row uses their markup.
		self.assertIn('width="16" height="16"', js)
		self.assertIn('<span class="form-sidebar-label">', js)
		self.assertNotIn("font-weight: 600", js)
		self.assertIn('__("QuickBooks")', js)

	def test_p12_s02_a_draft_in_two_way_sync_shows_submit_to_sync_and_migrate_mode_shows_nothing(self):
		"""P12-S02: a draft in Two-way Sync shows "Submit to sync". In Migrate mode no row shows."""
		source_name = self.invoice_row().document_name
		draft = frappe.copy_doc(frappe.get_doc("Sales Invoice", source_name))
		for field in ("qbo_connection", "qbo_id", "qbo_doc_number", "qbo_sync_status"):
			draft.set(field, None)
		draft.docstatus = 0
		draft.insert()
		self.connection.db_set("mode", "Two-way Sync")
		status = document_sync.get_document_sync("Sales Invoice", draft.name)
		self.assertEqual((status["label"], status["theme"]), ("Submit to sync", "amber"))
		self.connection.db_set("mode", "Migrate")
		self.assertIsNone(document_sync.get_document_sync("Sales Invoice", draft.name))
		self.assertIsNone(document_sync.get_document_sync("Sales Invoice", source_name))

	def test_p12_s03_a_failed_document_shows_its_reason_and_retry_is_in_the_toolbar(self):
		"""P12-S03: a failed document gives its reason for the hover card. Retry is one toolbar button,
		not a menu of one, and the log link is in the hover card."""
		row = self.invoice_row()
		frappe.get_doc("QuickBooks Record Map", row.name).db_set(
			{"status": "Failed", "reason": "QuickBooks refused it."}
		)
		status = document_sync.get_document_sync("Sales Invoice", row.document_name)
		self.assertEqual(
			(status["label"], status["theme"], status["text"]), ("Failed", "red", "QuickBooks refused it.")
		)
		self.assertTrue(status["can_retry"])
		js = source(BADGE_JS)
		self.assertIn('frm.add_custom_button(__("Retry QuickBooks Sync")', js)
		self.assertNotIn('__("View Log")', js)
		self.assertIn('__("Activity log")', js)
		self.assertNotIn('add_custom_button(__("Open in QuickBooks")', js)

	def test_p12_s04_cancelled_and_failed_to_cancel(self):
		"""P12-S04: a cancelled synced document shows Cancelled; a failed void shows Failed to cancel.
		A row that never reached QuickBooks shows Failed."""
		row = self.invoice_row()
		# The document is cancelled in ERPNext (the test sets the state; a cancel would run the hooks).
		frappe.db.set_value("Sales Invoice", row.document_name, "docstatus", 2)
		status = document_sync.get_document_sync("Sales Invoice", row.document_name)
		self.assertEqual((status["label"], status["theme"]), ("Cancelled", "gray"))
		# The void waits as the pending "cancel" (the real cancel is in test_phase12_outbound.py).
		frappe.get_doc("QuickBooks Record Map", row.name).db_set(
			{"status": "Failed", "reason": "QuickBooks did not void it.", "pending_operation": "cancel"}
		)
		status = document_sync.get_document_sync("Sales Invoice", row.document_name)
		self.assertEqual((status["label"], status["theme"]), ("Failed to cancel", "red"))
		# A failed update of a document that is cancelled later is not a failed void (round 2).
		frappe.get_doc("QuickBooks Record Map", row.name).db_set("pending_operation", "update")
		self.assertEqual(
			document_sync.get_document_sync("Sales Invoice", row.document_name)["label"], "Failed"
		)

	def test_p12_s05_a_status_change_publishes_the_realtime_update_of_the_document(self):
		"""P12-S05: a new status of a row sends qbo_document_sync_update to the room of its document,
		and to the room of its second document, after the commit; the form repaints the row."""
		paired = frappe.get_all(
			"QuickBooks Record Map",
			filters={
				"connection": self.connection.name,
				"second_document_name": ("is", "set"),
				"document_name": ("is", "set"),
			},
			fields=["name", "document_type", "document_name", "second_document_type", "second_document_name"],
			limit=1,
		)
		self.assertTrue(paired, "the recorded data has a paired row")
		row = paired[0]
		doc = frappe.get_doc("QuickBooks Record Map", row.name)
		with mock.patch.object(frappe, "publish_realtime") as publish:
			doc.db_set("status", "Queued")
		for doctype, name in (
			(row.document_type, row.document_name),
			(row.second_document_type, row.second_document_name),
		):
			publish.assert_any_call(
				"qbo_document_sync_update",
				{"doctype": doctype, "name": name},
				doctype=doctype,
				docname=name,
				after_commit=True,
			)
		# A write that does not change the status or the reason sends nothing.
		doc = frappe.get_doc("QuickBooks Record Map", row.name)
		with mock.patch.object(frappe, "publish_realtime") as publish:
			doc.db_set("retry_count", 1)
		publish.assert_not_called()
		self.assertIn("frappe.realtime.on(QBS_SYNC_EVENT", source(BADGE_JS))

	def test_p12_s06_the_summary_gives_the_four_groups_and_a_card_selects_its_tab(self):
		"""P12-S06: monitor.summary gives All, Needs attention, In progress, and Done; a card click selects
		its tab."""
		summary = monitor.summary(self.connection.name)
		counts, groups = summary["counts"], summary["groups"]
		self.assertEqual(groups["all"], counts["All"])
		self.assertEqual(groups["needs_you"], counts["Failed"] + counts["In Review"] + counts["Conflict"])
		self.assertEqual(groups["in_progress"], counts["Queued"])
		self.assertEqual(groups["done"], counts["Synced"] + counts["Excluded"])
		self.assertTrue(groups["needs_you"], "the recorded data has rows in review")
		self.assertIn("on_select: (card) => this.on_summary_select(card)", source(PAGE_JS))
		in_review = page.get_monitor(self.connection.name, tab="in_review")
		self.assertEqual({r.status for r in in_review["rows"]} - {"In Review", "Conflict"}, set())
		self.assertEqual(in_review["total"], summary["tabs"]["in_review"])

	def test_p12_s07_the_type_column_uses_plain_words(self):
		"""P12-S07: the Record column is the ERPNext DocType on every row (owner decision of
		14 Dec 2026), and its tooltip has the QuickBooks words; no raw QuickBooks entity name shows."""
		from quickbooks_integration.engine.monitor_types import record_type

		data = page.get_monitor(self.connection.name, page_length=100)
		self.assertTrue(data["rows"])
		for row in data["rows"]:
			self.assertEqual(row["type"], record_type(row))
			self.assertEqual(row["qbo_type"], type_label(row.qbo_entity))
			if row.document_type:
				self.assertEqual(row["type"], row.document_type)
			if row.qbo_entity in ("VendorCredit", "BillPayment", "JournalEntry", "Vendor", "CreditMemo"):
				self.assertNotEqual(row["qbo_type"], row.qbo_entity)
		self.assertEqual(type_label("Vendor"), "Supplier")
		self.assertEqual(words_of("RecurringTransaction"), "Recurring transaction")
		self.assertTrue(all(" " not in key for key in TYPE_LABELS))

	def test_p12_s08_the_direction_type_and_company_filters_run_on_the_server(self):
		"""P12-S08: the Company, Direction, and Type filters limit the rows on the server."""
		company = self.connection.company
		inbound = page.get_monitor(company=company, direction="from_qb", page_length=100)
		self.assertEqual(inbound["connection"], self.connection.name)
		self.assertEqual({r.origin for r in inbound["rows"]}, {"QuickBooks"})
		outbound = page.get_monitor(company=company, direction="to_qb")
		self.assertEqual(
			outbound["total"],
			frappe.db.count(
				"QuickBooks Record Map", {"connection": self.connection.name, "origin": "ERPNext"}
			),
		)
		invoices = page.get_monitor(company=company, record_type="Invoice", page_length=100)
		self.assertTrue(invoices["rows"])
		self.assertEqual({r.qbo_entity for r in invoices["rows"]}, {"Invoice"})
		self.assertIsNone(page.resolve(None, "QMS No Such Company"))

	def test_p12_s09_paging_gives_20_50_or_100_rows(self):
		"""P12-S09: a page has 20, 50, or 100 rows; another size falls back to 20."""
		total = frappe.db.count("QuickBooks Record Map", {"connection": self.connection.name})
		self.assertGreater(total, 50, "the recorded data has more than 50 rows")
		for length in (20, 50, 100):
			data = page.get_monitor(self.connection.name, page_length=length)
			self.assertEqual(len(data["rows"]), min(length, total))
			self.assertEqual(data["page_length"], length)
		self.assertEqual(page.get_monitor(self.connection.name, page_length=7)["page_length"], 20)
		second = page.get_monitor(self.connection.name, page_length=20, start=20)
		first = page.get_monitor(self.connection.name, page_length=20)
		self.assertFalse({r.name for r in first["rows"]} & {r.name for r in second["rows"]})

	def test_p12_s10_the_budget_alert_shows_only_above_90_and_paused_has_resume(self):
		"""P12-S10: the budget alert shows above 90 % only; the paused alert has Resume, which turns
		the sync on again."""
		doc = frappe.get_doc("QuickBooks Connection", self.connection.name)
		keys = lambda ratio: {a["key"] for a in monitor.alerts_of(doc, {"budget": 1000, "ratio": ratio})}  # noqa: E731
		self.assertNotIn("budget", keys(0.9))
		self.assertIn("budget", keys(0.95))
		self.assertNotIn("paused", keys(0.1))
		self.connection.db_set("paused", 1)
		doc.reload()
		self.assertIn("paused", keys(0.1))
		self.assertIn('alert.key === "paused"', source(PAGE_JS))
		page.resume_sync(self.connection.name)
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", self.connection.name, "paused"), 0)

	def test_p12_s11_the_status_hover_card_has_the_reason_the_log_link_and_open_in_quickbooks(self):
		"""P12-S11: each row carries its reason, the time window of its API log, and its QuickBooks
		link; the hover card shows them."""
		data = page.get_monitor(self.connection.name, tab="excluded", page_length=100)
		row = next(r for r in data["rows"] if r.reason and r.qbo_id and r.last_synced)
		base = monitor.qbo_base(frappe.get_doc("QuickBooks Connection", self.connection.name))
		self.assertTrue(row["qbo_url"].startswith(f"{base}/"), row["qbo_url"])
		self.assertTrue(row["log_from"] < row["log_to"])
		js = source(PAGE_JS)
		self.assertIn('__("Activity log"))', js)
		self.assertIn('__("Open in QuickBooks"), true)', js)
		self.assertIn("row.reason ||", js)

	def test_p12_s05_no_event_in_migrate_mode(self):
		"""Round 1 issue 2: in Migrate mode, the rows of the migration send no event."""
		frappe.get_doc("QuickBooks Connection", self.connection.name).db_set("mode", "Migrate")
		frappe.clear_document_cache("QuickBooks Connection", self.connection.name)
		doc = frappe.get_doc("QuickBooks Record Map", self.invoice_row().name)
		with mock.patch.object(frappe, "publish_realtime") as publish:
			doc.db_set("status", "Queued")
		publish.assert_not_called()

	def test_p12_s03_retry_queues_one_job_and_the_review_link_needs_read(self):
		"""Round 2 issue 5: Retry on the form queues one job for the row; a row in review links to its
		review item only for a user who can read it."""
		from frappe.tests.classes.context_managers import set_user

		from quickbooks_integration.tests.utils import ensure_user

		row = self.invoice_row()
		frappe.get_doc("QuickBooks Record Map", row.name).db_set({"status": "Failed", "reason": "x"})
		with mock.patch.object(frappe, "enqueue") as enqueue:
			document_sync.retry_document("Sales Invoice", row.document_name)
		kwargs = enqueue.call_args.kwargs
		self.assertEqual(enqueue.call_args.args[0], "quickbooks_integration.engine.monitor.retry")
		self.assertEqual(kwargs["job_id"], f"qbo-doc-retry::{row.name}")
		self.assertTrue(kwargs["deduplicate"] and kwargs["enqueue_after_commit"])
		self.assertEqual(kwargs["names"], [row.name])

		frappe.get_doc("QuickBooks Record Map", row.name).db_set("status", "In Review")
		item = frappe.get_doc(
			{
				"doctype": "QuickBooks Review Item",
				"connection": self.connection.name,
				"record_map": row.name,
				"category": "Total Mismatch",
				"status": "Open",
				"summary": "QMS-TEST sample",
				"document_type": "Sales Invoice",
				"document_name": row.document_name,
			}
		).insert(ignore_permissions=True)
		link = document_sync.get_document_sync("Sales Invoice", row.document_name)["link"]
		from urllib.parse import urlencode

		query = urlencode({"connection": self.connection.name, "item": item.name})
		self.assertEqual(link["url"], f"/desk/quickbooks-review?{query}")
		ensure_user("qms-p12-accounts@example.com", ["Accounts User"])
		with set_user("qms-p12-accounts@example.com"):
			self.assertFalse(frappe.has_permission("QuickBooks Review Item", "read", item.name))
			link = document_sync.get_document_sync("Sales Invoice", row.document_name).get("link") or {}
			self.assertNotIn("quickbooks-review-item", link.get("url", ""))

	def test_p12_s03_the_row_and_the_actions_check_permission(self):
		"""Round 1 issue 5: a user who cannot read the document gets no row; a user who cannot write
		the connection cannot resume or retry; the amount of a document the user cannot read is empty."""
		from frappe.tests.classes.context_managers import set_user

		from quickbooks_integration.engine.monitor_types import add_amounts
		from quickbooks_integration.tests.utils import READER_USER, ensure_user

		row = self.invoice_row()
		ensure_user("qms-p12-noread@example.com", ["Website Manager"])
		with set_user("qms-p12-noread@example.com"):
			with self.assertRaises(frappe.PermissionError):
				document_sync.get_document_sync("Sales Invoice", row.document_name)
			rows = [frappe._dict(document_type="Sales Invoice", document_name=row.document_name)]
			add_amounts(rows)
			self.assertIsNone(rows[0]["amount"])
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			for call in (
				lambda: page.resume_sync(self.connection.name),
				lambda: page.retry_rows(self.connection.name, "[]"),
				lambda: document_sync.retry_document("Sales Invoice", row.document_name),
			):
				with self.assertRaises(frappe.PermissionError):
					call()
