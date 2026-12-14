"""Phase 12 on the outbound test base: a cancel in Two-way Sync shows "Cancelled" when QuickBooks
takes the void, and "Failed to cancel" when it does not (P12-S04, rounds 2 to 4 of the review)."""

from unittest import mock

import frappe

from quickbooks_integration.api import document_sync
from quickbooks_integration.api.transport import TransportError
from quickbooks_integration.tests.outbound_case import OutboundTestCase


class TestPhase12Outbound(OutboundTestCase):
	def test_p12_s04_a_real_cancel_with_a_failed_void_shows_failed_to_cancel(self):
		"""P12-S04: a synced invoice is cancelled in ERPNext; QuickBooks does not take the void. The
		row shows "Failed to cancel" in red. Before the cancel it shows "Synced". The void call fails on
		the network, so the row waits with the pending cancel."""
		self.run_changes({"Invoice": [self.change("Invoice", "165")]})
		row = self.row("Invoice", "165")
		self.realm.add_record("Invoice", self.change("Invoice", "165"))
		self.assertEqual(
			document_sync.get_document_sync(row.document_type, row.document_name)["label"], "Synced"
		)
		doc = frappe.get_doc(row.document_type, row.document_name)
		doc.cancel()
		with mock.patch(
			"quickbooks_integration.engine.push_cancel.cancel",
			side_effect=TransportError("connection", "down"),
		):
			self.assertEqual(self.push_doc(doc, "cancel"), "Failed")
		status = document_sync.get_document_sync(row.document_type, row.document_name)
		self.assertEqual((status["label"], status["theme"]), ("Failed to cancel", "red"))

	def test_p12_s04_a_real_cancel_that_quickbooks_takes_shows_cancelled(self):
		"""P12-S04: a synced invoice is cancelled in ERPNext, and QuickBooks takes the void. The row
		shows "Cancelled" in gray (round 3 of the phase 12 review)."""
		self.run_changes({"Invoice": [self.change("Invoice", "165")]})
		row = self.row("Invoice", "165")
		# The replay realm holds the record, so the void can find and change it.
		self.realm.add_record("Invoice", self.change("Invoice", "165"))
		doc = frappe.get_doc(row.document_type, row.document_name)
		doc.cancel()
		self.assertNotEqual(self.push_doc(doc, "cancel"), "Failed")
		# The void reached QuickBooks: the row is Synced with the reason of the void, as TaxJar keeps
		# a cancel it sent (14 Dec 2026).
		self.assertEqual(self.row("Invoice", "165").status, "Synced")
		status = document_sync.get_document_sync(row.document_type, row.document_name)
		self.assertEqual((status["label"], status["theme"]), ("Cancelled", "gray"))
