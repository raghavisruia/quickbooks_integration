"""The user of the sync jobs and the names of inbound documents (live test of 17 Dec 2026)."""

import copy

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime

from quickbooks_integration.api import webhooks
from quickbooks_integration.engine.sync_user import SYNC_USER, as_sync_user
from quickbooks_integration.mappers.transactions import base, posting
from quickbooks_integration.tests.test_sync import SyncTestCase


class TestWebhookAsGuest(SyncTestCase):
	def webhook(self, record: dict) -> None:
		"""One stored event, and its job as Frappe runs it: as the user of the webhook request."""
		frappe.get_doc(
			{
				"doctype": "QuickBooks Webhook Event",
				"event_id": f"qms-guest-{record['Id']}-{record['SyncToken']}",
				"realm_id": self.connection.realm_id,
				"connection": self.connection.name,
				"entity": "invoice",
				"operation": "updated",
				"qbo_id": record["Id"],
				"event_time": now_datetime(),
				"status": "Received",
			}
		).insert(ignore_permissions=True)
		self.transport.add(
			"GET",
			f"v3/company/{self.connection.realm_id}/invoice/{record['Id']}",
			200,
			{"Invoice": record},
			query={"minorversion": "75"},
		)
		with self.set_user("Guest"):
			webhooks.process_events(self.connection.name)
			self.assertEqual(frappe.session.user, "Guest")

	def test_a_new_invoice_comes_in_and_shows_the_sync_user(self):
		self.webhook(self.change("Invoice", "165"))
		row = self.row("Invoice", "165")
		self.assertEqual(row.status, "Synced", row.reason)
		self.assertEqual(self.document("Invoice", "165").owner, SYNC_USER)

	def test_each_recorded_change_comes_in_with_the_rights_of_the_sync_user(self):
		"""Each transaction type checks other rights (a payment reads Payment Entry). The result must be
		the same as for Administrator."""
		from quickbooks_integration.engine.sync_user import sync_user

		def statuses() -> dict:
			frappe.db.savepoint("qms_statuses")
			self.run_changes(copy.deepcopy(self.changes))
			found = {
				(entity, record["Id"]): (row.status, row.reason)
				if (row := self.row(entity, record["Id"]))
				else None
				for entity, records in self.changes.items()
				for record in records
			}
			frappe.db.rollback(save_point="qms_statuses")
			return found

		expected = statuses()
		with sync_user():
			self.assertEqual(statuses(), expected)

	def test_an_edit_comes_in(self):
		from quickbooks_integration.engine import inbound

		edited = self.change("Invoice", "166")
		self.assertEqual(
			inbound.process(self.ctx, "Invoice", self.first_version(edited), sync=True), "Synced"
		)
		self.webhook(edited)
		self.assertEqual(self.row("Invoice", "166").status, "Synced")
		self.assertEqual(self.document("Invoice", "166").grand_total, edited["TotalAmt"])


class TestSyncUser(IntegrationTestCase):
	def test_a_job_that_a_person_started_keeps_the_person(self):
		@as_sync_user
		def job():
			return frappe.session.user

		self.assertEqual(job(), SYNC_USER)
		with self.set_user("test@example.com"):
			self.assertEqual(job(), "test@example.com")


class TestNumberOfTheErpnextSeries(IntegrationTestCase):
	def test_a_number_of_an_erpnext_series_is_not_the_name(self):
		"""QuickBooks offers the number after the last ERPNext invoice. As a name, it would stop the next
		ERPNext invoice."""
		number = f"ACC-SINV-{now_datetime().year}-98765"
		self.assertTrue(posting.in_own_series("Sales Invoice", number))
		self.assertEqual(posting.free_document_name("Sales Invoice", number), f"{number}-QB2")

	def test_another_number_stays_the_name(self):
		for number in ("1045", "26-INV-07", "ACC-SINV-X"):
			self.assertFalse(posting.in_own_series("Sales Invoice", number), number)
			self.assertEqual(posting.free_document_name("Sales Invoice", number), number)
