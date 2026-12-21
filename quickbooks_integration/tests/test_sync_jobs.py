"""Sync jobs: the webhook (P6-S09, P6-S10), an old cursor (P6-S12), the retry job (P6-S13), the
call budget (P6-S14), and a paused connection (P6-S17)."""

import json
from unittest import mock

import frappe
from frappe.utils import add_days, getdate, now_datetime, today
from frappe.utils.password import set_encrypted_password
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from quickbooks_integration.api import webhooks
from quickbooks_integration.api.query import select_where
from quickbooks_integration.engine import poll, retry
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.tests.utils import ReplayTestCase, make_connection

REALM = "9341450000000777"
TOKEN = "qms-test-verifier"


class TestSyncJobs(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.connection = make_connection(REALM, environment="Production")
		# D2: a sync mode needs a complete, reconciled migration first.
		cls.connection.db_set({"migration_complete": 1, "reconciled": 1, "mode": "One-way Sync"})
		set_encrypted_password("QuickBooks Connection", cls.connection.name, TOKEN, "webhook_verifier_token")

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_sync_jobs")
		self.addCleanup(frappe.db.rollback, save_point="qms_sync_jobs")
		self.connection.reload()

	def post(self, events, signature: str | None):
		body = json.dumps(events).encode()
		headers = {
			"intuit-signature": signature if signature is not None else webhooks.signature_of(body, TOKEN)
		}
		frappe.local.request = Request(
			EnvironBuilder(method="POST", data=body, headers=headers).get_environ()
		)
		frappe.local.response = frappe._dict()
		self.addCleanup(setattr, frappe.local, "request", None)
		return webhooks.receive()

	def event(self, event_id: str) -> dict:
		return {
			"specversion": "1.0",
			"id": event_id,
			"type": "qbo.invoice.updated.v1",
			"intuitaccountid": REALM,
			"intuitentityid": "145",
			"time": "2026-11-21T07:00:00.000Z",
			"data": {},
		}

	def test_p6_s09_a_wrong_signature_gets_401_and_stores_nothing(self):
		"""P6-S09: a wrong signature gets 401 and stores no event."""
		self.assertEqual(self.post([self.event("qms-e1")], "bm90IHRoZSBzaWduYXR1cmU="), {"ok": False})
		self.assertEqual(frappe.local.response.http_status_code, 401)
		self.assertFalse(frappe.db.exists("QuickBooks Webhook Event", {"event_id": "qms-e1"}))

	def test_p6_s09_a_right_signature_stores_one_event_with_no_api_call(self):
		"""P6-S09: a right signature stores the event and returns 200 before any API call."""
		self.assertEqual(self.post([self.event("qms-e2")], None), {"ok": True})
		self.assertNotEqual(frappe.local.response.get("http_status_code"), 401)
		self.assertEqual(frappe.db.count("QuickBooks Webhook Event", {"event_id": "qms-e2"}), 1)
		self.assertEqual(self.transport.requests, [])

	def test_p6_s10_the_same_event_two_times_stores_one(self):
		"""P6-S10: the same event ID two times stores one event."""
		self.post([self.event("qms-e3")], None)
		self.post([self.event("qms-e3"), self.event("qms-e3")], None)
		self.assertEqual(frappe.db.count("QuickBooks Webhook Event", {"event_id": "qms-e3"}), 1)

	def test_p6_s12_a_cursor_older_than_30_days_uses_queries_and_warns(self):
		"""P6-S12: a cursor older than the CDC look-back reads each entity with a query by
		MetaData.LastUpdatedTime, and the run keeps a warning for the page."""
		since = add_days(now_datetime(), -40).replace(microsecond=0)
		self.connection.db_set("cdc_cursor", since)
		stamp = poll.qbo_time(since)
		path = f"v3/company/{REALM}/query"
		masters = {e.entity for e in registry.ordered("master")}
		for entity in poll.poll_entities():
			where = f"MetaData.LastUpdatedTime > '{stamp}'"
			if entity in masters:
				where = f"Active IN (true, false) and {where}"
			statement = select_where(entity, where)
			self.transport.add(
				"GET", path, 200, {"QueryResponse": {}}, query={"query": statement, "minorversion": "75"}
			)
		result = poll.poll(self.connection.name)
		self.assertNotIn("error", result, result)
		detail = frappe.parse_json(frappe.db.get_value("QuickBooks Sync Run", result["run"], "detail"))
		self.assertIn("30 days", detail["warnings"][0])
		self.assertFalse(any("cdc" in r.url for r in self.transport.requests))

	def test_p6_s13_a_retryable_failure_is_tried_up_to_5_times(self):
		"""P6-S13: the retry job takes a retryable failure until its count is 5. A failure that is not
		retryable is not tried again."""
		# This test is about the tries, not the wait between them (14 Dec 2026).
		skip_wait = mock.patch.object(retry, "due", return_value=True)
		skip_wait.start()
		self.addCleanup(skip_wait.stop)
		from quickbooks_integration.engine import record_map

		rows = {}
		for qbo_id, retryable, tries in (("QMS-R1", 1, 0), ("QMS-R2", 0, 0), ("QMS-R3", 1, 5)):
			row = record_map.store(self.connection.name, "Invoice", {"Id": qbo_id}, "Failed", reason="test")
			row.db_set({"retryable": retryable, "retry_count": tries})
			rows[qbo_id] = row.name
		self.transport.add(
			"GET",
			f"v3/company/{REALM}/invoice/QMS-R1",
			200,
			{"Invoice": {"Id": "QMS-R1"}},
			query={"minorversion": "75"},
		)
		with mock.patch("quickbooks_integration.engine.inbound.process", return_value="Failed") as process:
			retry.retry_connection(self.connection)
		self.assertEqual([c.args[2]["Id"] for c in process.call_args_list], ["QMS-R1"])
		counts = {q: frappe.db.get_value("QuickBooks Record Map", n, "retry_count") for q, n in rows.items()}
		self.assertEqual(counts, {"QMS-R1": 1, "QMS-R2": 0, "QMS-R3": 5})

	def test_p6_s14_the_budget_doubles_the_interval_and_then_stops_the_poll(self):
		"""P6-S14: at 90% of the call budget the interval doubles; at 100% the poll stops with a message."""
		self.connection.db_set("poll_interval_minutes", 10)
		with mock.patch("quickbooks_integration.engine.poll.get_budget_state", return_value={"ratio": 0.9}):
			self.assertEqual(poll.interval_minutes(self.connection), 20)
			self.assertIsNone(poll.not_polling(self.connection))
		with mock.patch("quickbooks_integration.engine.poll.get_budget_state", return_value={"ratio": 1.0}):
			self.assertIn("budget", poll.not_polling(self.connection))
			self.assertIn("skipped", poll.poll(self.connection.name))
		self.assertEqual(self.transport.requests, [])

	def test_p6_s17_a_paused_connection_runs_no_poll(self):
		"""P6-S17: a paused connection runs no poll and makes no call, and the scheduler queues none."""
		self.connection.db_set("paused", 1)
		self.assertIn("skipped", poll.poll(self.connection.name))
		self.assertEqual(self.transport.requests, [])
		with mock.patch("quickbooks_integration.engine.poll.queue_poll") as queued:
			poll.schedule_polls()
		self.assertNotIn(self.connection.name, [c.args[0] for c in queued.call_args_list])

	def test_a_failed_poll_stores_a_poll_run_and_the_monitor_shows_it(self):
		"""Round 1 I2: a failed poll stores a Failed run of the type CDC Poll, and the Sync Monitor shows
		"The last poll stopped"."""
		from quickbooks_integration.engine import monitor

		self.connection.db_set("cdc_cursor", now_datetime())
		result = poll.poll(self.connection.name)
		self.assertIn("error", result)
		run = frappe.get_last_doc("QuickBooks Sync Run", filters={"connection": self.connection.name})
		self.assertEqual((run.run_type, run.status), ("CDC Poll", "Failed"))
		alerts = [a["title"] for a in monitor.summary(self.connection.name)["alerts"]]
		# Phase 12: the alert says "The last check of QuickBooks failed" (W8).
		self.assertTrue(any("last check of QuickBooks failed" in a for a in alerts), alerts)

	def test_a_retry_of_a_record_that_qbo_no_longer_has_is_not_retried(self):
		"""Round 1 I3: a 404 on a retry stays on that row, which is then not retryable."""
		# This test is about the tries, not the wait between them (14 Dec 2026).
		skip_wait = mock.patch.object(retry, "due", return_value=True)
		skip_wait.start()
		self.addCleanup(skip_wait.stop)
		from quickbooks_integration.engine import record_map

		row = record_map.store(self.connection.name, "Invoice", {"Id": "QMS-GONE"}, "Failed", reason="test")
		row.db_set("retryable", 1)
		fault = {
			"Fault": {"Error": [{"Message": "Object Not Found", "code": "610"}], "type": "ValidationFault"}
		}
		self.transport.add(
			"GET", f"v3/company/{REALM}/invoice/QMS-GONE", 400, fault, query={"minorversion": "75"}
		)
		retry.retry_connection(self.connection)
		self.assertEqual(frappe.db.get_value("QuickBooks Record Map", row.name, "retryable"), 0)

	def test_one_sync_job_of_a_connection_at_a_time(self):
		"""Round 1 I4: while a sync job holds the lock, a poll does not run."""
		token = poll.take_sync_lock(self.connection.name)
		self.assertTrue(token)
		self.addCleanup(poll.release_sync_lock, self.connection.name, token)
		self.assertIn("skipped", poll.poll(self.connection.name))
		self.assertEqual(self.transport.requests, [])

	def test_cdc_times_compare_with_their_offsets(self):
		"""Round 1 I5: two QBO times with other offsets compare as times, not as text."""
		from quickbooks_integration.api.cdc import later

		self.assertEqual(
			later("2026-11-21T10:00:00-08:00", "2026-11-21T19:00:00+01:00"), "2026-11-21T10:00:00-08:00"
		)
		self.assertEqual(
			later("2026-11-21T10:00:00-08:00", "2026-11-21T20:00:01+01:00"), "2026-11-21T20:00:01+01:00"
		)

	def test_the_daily_full_pass_is_a_mark_that_the_next_poll_honours(self):
		"""Round 1 I8: the daily job marks a full pass due; the next poll reads the last day and the tax
		lists, then clears the mark."""
		with mock.patch("quickbooks_integration.engine.poll.queue_poll"):
			poll.daily_full_pass()
		self.assertTrue(frappe.cache.get_value(poll.full_pass_key(self.connection.name)))
		self.addCleanup(frappe.cache.delete_value, poll.full_pass_key(self.connection.name))
		with mock.patch("quickbooks_integration.engine.poll.poll_locked", return_value={}) as locked:
			poll.poll(self.connection.name)
		self.assertTrue(locked.call_args.args[1], "the poll runs as a full pass")

	def test_the_end_of_the_migration_sets_the_first_cursor(self):
		"""Round 1 I9 (D6): the migration end sets the CDC cursor to the time the migration read its data."""
		from quickbooks_integration.migrate.opening_jobs import mark_complete

		mark_complete(self.connection.name, "2026-11-21 06:00:00")
		self.assertEqual(
			str(frappe.db.get_value("QuickBooks Connection", self.connection.name, "cdc_cursor")),
			"2026-11-21 06:00:00",
		)

	def test_the_monitor_shows_the_budget_alert_and_the_cursor_moves_after_commit(self):
		"""Round 1 nit 7: at 90% of the budget the monitor shows the alert. Outside tests the cursor
		waits for the commit (an after-commit callback)."""
		from quickbooks_integration.engine import monitor

		with mock.patch(
			"quickbooks_integration.api.budget.get_budget_state",
			# Phase 12 (P12-S10): the alert shows above 90 %, so the test uses 95 %.
			return_value={"ratio": 0.95, "budget": 100, "used": 95},
		):
			alerts = [a["title"] for a in monitor.summary(self.connection.name)["alerts"]]
		self.assertTrue(any("95%" in a for a in alerts), alerts)
		run = poll.start_run(self.connection.name, 0, None)
		before = (
			len(frappe.db.after_commit._functions) if hasattr(frappe.db.after_commit, "_functions") else None
		)
		frappe.flags.in_test = False
		try:
			poll.finish_run(run, self.connection.name, "2026-11-21T07:00:00-08:00")
		finally:
			frappe.flags.in_test = True
		if before is not None:
			self.assertGreater(len(frappe.db.after_commit._functions), before)
		self.assertIsNone(frappe.db.get_value("QuickBooks Connection", self.connection.name, "cdc_cursor"))

	def test_a_blocked_lock_try_does_not_extend_the_lock(self):
		"""Round 2 B4: a second try to take the lock fails and does not reset its time, and only the
		holder releases it."""
		token = poll.take_sync_lock(self.connection.name)
		self.addCleanup(poll.release_sync_lock, self.connection.name, token)
		pipe = frappe.cache.pipeline()
		pipe.expire(poll.lock_key(self.connection.name), 50)
		pipe.execute()
		self.assertIsNone(poll.take_sync_lock(self.connection.name))
		pipe = frappe.cache.pipeline()
		pipe.ttl(poll.lock_key(self.connection.name))
		(ttl,) = pipe.execute()
		self.assertLessEqual(ttl, 50)
		poll.release_sync_lock(self.connection.name, "not-the-holder")
		self.assertIsNone(poll.take_sync_lock(self.connection.name))

	def test_the_first_poll_after_the_migration_reads_the_future_dated_records(self):
		"""Round 2 B3 (D6): after the migration, the first poll also queries each transaction dated
		after the history import, then clears the mark."""
		from quickbooks_integration.engine.poll import future_key
		from quickbooks_integration.migrate.history_data import CDC_DAYS, CDC_ENTITIES, HISTORY_ENTITIES

		# A cursor of yesterday: a fixed date turns older than 30 days, and the poll then reads by
		# query in place of the change feed.
		day = add_days(today(), -1)
		since = f"{day} 06:00:00"
		self.connection.db_set("cdc_cursor", since)
		frappe.db.set_default(future_key(self.connection.name), day)
		base = f"v3/company/{REALM}"
		self.transport.add(
			"GET",
			f"{base}/cdc",
			200,
			{"CDCResponse": [], "time": f"{day}T07:00:00-08:00"},
			query={
				"entities": ",".join(poll.poll_entities()),
				"changedSince": poll.qbo_time(since),
				"minorversion": "75",
			},
		)
		cdc_since = add_days(today(), -CDC_DAYS)
		self.transport.add(
			"GET",
			f"{base}/cdc",
			200,
			{"CDCResponse": []},
			query={
				"entities": "InventoryAdjustment",
				"changedSince": f"{cdc_since}T00:00:00",
				"minorversion": "75",
			},
		)
		for entity in HISTORY_ENTITIES:
			if entity not in CDC_ENTITIES:
				statement = select_where(entity, f"TxnDate > '{day}'")
				self.transport.add(
					"GET",
					f"{base}/query",
					200,
					{"QueryResponse": {}},
					query={"query": statement, "minorversion": "75"},
				)
		result = poll.poll(self.connection.name)
		self.assertNotIn("error", result, result)
		self.assertFalse(frappe.db.get_default(future_key(self.connection.name)))
		self.assertEqual(
			sum("TxnDate" in str(r.params) for r in self.transport.requests),
			len(HISTORY_ENTITIES) - len(CDC_ENTITIES),
		)
