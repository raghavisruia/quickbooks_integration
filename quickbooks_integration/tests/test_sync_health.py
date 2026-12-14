"""The sync health rules of 14 Dec 2026: a refused sign-in stops the jobs, the poll is a safety net
while webhooks work, a failed poll waits longer, webhooks that miss changes are found, a retry waits
longer after each try, a webhook reads only its records, and an empty poll writes no run."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from quickbooks_integration.api import webhooks
from quickbooks_integration.engine import monitor, poll, retry, sync_health
from quickbooks_integration.tests.utils import make_connection

REALM = "9341450000001414"


class TestSyncHealth(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.connection = make_connection(REALM, environment="Production")
		cls.connection.db_set({"migration_complete": 1, "reconciled": 1, "mode": "One-way Sync"})

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_sync_health")
		self.addCleanup(frappe.db.rollback, save_point="qms_sync_health")
		self.addCleanup(sync_health.poll_worked, self.connection.name)
		self.addCleanup(frappe.db.set_default, sync_health.late_key(self.connection.name), 0)
		self.connection.reload()

	def test_a_refused_sign_in_stops_the_jobs_and_shows_one_alert(self):
		"""Nothing runs while QuickBooks refuses the sign-in: no poll, no retry, and one alert with
		Reconnect, not one failed run each tick."""
		self.assertIsNone(poll.not_polling(self.connection))
		frappe.db.set_value("QuickBooks Connection State", self.connection.name, "status", "Reconnect Needed")
		self.assertIn("connect to QuickBooks again", poll.not_polling(self.connection))
		alerts = monitor.alerts_of(self.connection, {"budget": 0, "ratio": 0})
		self.assertEqual([(a["key"], a["reconnect"]) for a in alerts if a["key"] == "poll"], [("poll", True)])
		with mock.patch.object(retry, "retry_connection") as retry_connection:
			retry.retry_failures()
		self.assertNotIn(self.connection.name, [c.args[0].name for c in retry_connection.call_args_list])

	def test_the_poll_is_a_safety_net_while_webhooks_work(self):
		"""Every 6 hours with working webhooks; the interval of the connection without them, or when
		they miss changes; longer after failed polls, up to 6 hours."""
		self.connection.sync_speed = "Every 15 minutes"
		self.connection.poll_interval_minutes = 15
		self.assertEqual(poll.interval_minutes(self.connection), 15)
		self.connection.sync_speed = "Instantly"
		self.assertEqual(poll.interval_minutes(self.connection), sync_health.SAFETY_NET_MINUTES)
		frappe.db.set_default(sync_health.late_key(self.connection.name), 1)
		self.assertEqual(poll.interval_minutes(self.connection), 15)
		sync_health.poll_failed(self.connection.name)
		sync_health.poll_failed(self.connection.name)
		self.assertEqual(poll.interval_minutes(self.connection), 60)
		for _i in range(10):
			sync_health.poll_failed(self.connection.name)
		self.assertEqual(poll.interval_minutes(self.connection), sync_health.MAX_BACKOFF_MINUTES)
		sync_health.poll_worked(self.connection.name)
		self.assertEqual(poll.interval_minutes(self.connection), 15)

	def test_a_change_that_no_webhook_announced_marks_the_webhooks_late(self):
		"""Self-healing: a poll that finds an unannounced change marks the webhooks late; a poll whose
		changes were all announced clears it. A connection with no token is never judged."""
		since = add_to_date(now_datetime(), minutes=-10)
		self.connection.sync_speed = "Instantly"
		frappe.get_doc(
			{
				"doctype": "QuickBooks Webhook Event",
				"event_id": "qms-health-1",
				"realm_id": REALM,
				"connection": self.connection.name,
				"entity": "invoice",
				"operation": "updated",
				"qbo_id": "145",
				"event_time": now_datetime(),
				"status": "Processed",
			}
		).insert(ignore_permissions=True)
		sync_health.judge_webhooks(self.connection, {"Invoice": [{"Id": "145"}]}, since)
		self.assertFalse(sync_health.webhooks_late(self.connection.name))
		sync_health.judge_webhooks(self.connection, {"Invoice": [{"Id": "145"}, {"Id": "999"}]}, since)
		self.assertTrue(sync_health.webhooks_late(self.connection.name))
		self.assertIn("webhooks", [a["key"] for a in monitor.alerts_of(self.connection, {"budget": 0, "ratio": 0})])
		sync_health.judge_webhooks(self.connection, {"Invoice": [{"Id": "145"}]}, since)
		self.assertFalse(sync_health.webhooks_late(self.connection.name))
		self.connection.sync_speed = "Every 15 minutes"
		sync_health.judge_webhooks(self.connection, {"Invoice": [{"Id": "999"}]}, since)
		self.assertFalse(sync_health.webhooks_late(self.connection.name))

	def test_a_retry_waits_longer_after_each_try(self):
		"""As in TaxJar, only up to 5 tries; the wait grows: 5 minutes, 30 minutes, 2 hours, 6 hours,
		a day. One run tries at most RETRIES_PER_RUN rows of a connection."""
		now = now_datetime()
		row = frappe._dict(retry_count=0, modified=add_to_date(now, minutes=-10))
		self.assertTrue(retry.due(row, now))
		row.retry_count = 1
		self.assertFalse(retry.due(row, now))
		row.modified = add_to_date(now, minutes=-31)
		self.assertTrue(retry.due(row, now))
		row.retry_count = 4
		self.assertFalse(retry.due(row, now))
		self.assertEqual(retry.BACKOFF_MINUTES, (5, 30, 120, 360, 1440))
		self.assertEqual(retry.RETRIES_PER_RUN, 50)

	def test_a_webhook_reads_only_the_records_that_it_names(self):
		"""The webhook job reads each named record by ID, and a delete needs no read; the poll is
		not queued when the records were applied."""
		events = [
			frappe._dict(entity="invoice", operation="updated", qbo_id="145"),
			frappe._dict(entity="invoice", operation="deleted", qbo_id="146"),
		]
		client = mock.MagicMock()
		client.get.return_value = {"Invoice": {"Id": "145", "SyncToken": "1"}}
		with (
			mock.patch("quickbooks_integration.api.client.QuickBooksClient", return_value=client),
			mock.patch("quickbooks_integration.engine.poll.apply_changes") as apply_changes,
			mock.patch("quickbooks_integration.engine.poll.queue_poll") as queue_poll,
		):
			webhooks.apply_events(self.connection.name, events)
		client.get.assert_called_once_with("Invoice", "145")
		changes = apply_changes.call_args.args[1]
		self.assertEqual(changes["Invoice"], [{"Id": "145", "SyncToken": "1"}, {"Id": "146", "status": "Deleted"}])
		queue_poll.assert_not_called()
		self.assertTrue(
			frappe.db.exists("QuickBooks Sync Run", {"connection": self.connection.name, "run_type": "Webhook", "status": "Completed"})
		)

	def test_an_empty_poll_writes_no_run_and_a_failed_poll_counts(self):
		"""A poll that finds no change moves the cursor and writes no Sync Run row; a failed poll
		writes its row and makes the next poll wait longer."""
		before = frappe.db.count("QuickBooks Sync Run", {"connection": self.connection.name})
		with (
			mock.patch("quickbooks_integration.api.client.QuickBooksClient"),
			mock.patch.object(poll, "read_changes", return_value=({}, "2026-12-14T10:00:00-08:00")),
		):
			result = poll.poll_locked(self.connection, False)
		self.assertIsNone(result["run"])
		self.assertEqual(frappe.db.count("QuickBooks Sync Run", {"connection": self.connection.name}), before)
		with (
			mock.patch("quickbooks_integration.api.client.QuickBooksClient"),
			mock.patch.object(poll, "read_changes", side_effect=RuntimeError("down")),
		):
			self.assertIn("error", poll.poll_locked(self.connection, False))
		self.assertEqual(sync_health.poll_failures(self.connection.name), 1)
