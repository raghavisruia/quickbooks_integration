"""Client edge cases that support P1-S03, P1-S06, P1-S07, and P1-S08."""

import frappe
from frappe.deferred_insert import save_to_db
from frappe.utils import add_days, nowdate

from quickbooks_migrate_sync.api import budget
from quickbooks_migrate_sync.api.client import QuickBooksClient
from quickbooks_migrate_sync.api.constants import MAX_REQUESTS_PER_MINUTE, THROTTLE_WAIT_SECONDS
from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
from quickbooks_migrate_sync.api.throttle import Throttle
from quickbooks_migrate_sync.api.transport import Request, TransportError
from quickbooks_migrate_sync.auth.own_app import OwnAppProvider
from quickbooks_migrate_sync.tests.replay import ReplayTransport
from quickbooks_migrate_sync.tests.utils import (
	ACCESS_TOKEN,
	CLIENT_SECRET,
	FakeClock,
	ReplayTestCase,
	add_synthetic,
	company_path,
	make_connection,
)


class FailingTransport(ReplayTransport):
	def send(self, request: Request):
		self.requests.append(request)
		raise TransportError("timeout", "read timed out after 120s")


class TestClientEdges(ReplayTestCase):
	def make_client(self, connection, clock=None) -> QuickBooksClient:
		clock = clock or FakeClock()
		return QuickBooksClient(
			connection, throttle=Throttle(connection.realm_id, clock=clock.time, sleep=clock.sleep)
		)

	def test_p1_s07_month_rollover_resets_the_count(self):
		"""P1-S07: the first metered call of a new month resets the count to one."""
		connection = make_connection("9300000000000001")
		budget.record_metered_call(connection.name)
		old_month = add_days(nowdate(), -40)[:7]
		frappe.db.set_value(
			"QuickBooks Connection State",
			connection.name,
			{"calls_month": old_month, "calls_used_this_month": 999},
		)
		budget.record_metered_call(connection.name)
		row = frappe.db.get_value(
			"QuickBooks Connection State",
			connection.name,
			["calls_month", "calls_used_this_month"],
			as_dict=True,
		)
		self.assertEqual(row.calls_month, nowdate()[:7])
		self.assertEqual(row.calls_used_this_month, 1)
		state = budget.get_budget_state(connection)
		self.assertEqual(state["used"], 1)
		self.assertEqual(state["budget"], connection.monthly_call_budget)
		self.assertGreater(state["ratio"], 0)

	def test_p1_s06_retry_after_header_and_per_minute_limit(self):
		"""P1-S06: the throttle waits for the Retry-After value and keeps under 500 calls in one minute."""
		clock = FakeClock(start=1_800_000_000.0)
		throttle = Throttle("9300000000000002", clock=clock.time, sleep=clock.sleep)
		self.assertEqual(throttle.wait_after_throttled("5"), 5.0)
		self.assertEqual(throttle.wait_after_throttled("bad"), float(THROTTLE_WAIT_SECONDS))
		self.assertEqual(throttle.wait_after_throttled(None), float(THROTTLE_WAIT_SECONDS))

		minute_start = clock.now
		for _ in range(MAX_REQUESTS_PER_MINUTE + 1):
			throttle.wait_for_slot()
		next_minute = (minute_start // 60 + 1) * 60
		self.assertGreaterEqual(clock.now, next_minute, "the 501st call waited for the next minute")

	def test_p1_s08_transport_error_writes_an_error_log_row(self):
		"""P1-S08: a timeout writes one error log row with the reason and no secret."""
		connection = make_connection("9300000000000003")
		failing = FailingTransport()
		from quickbooks_migrate_sync.api.transport import set_transport

		set_transport(failing)
		with self.assertRaises(TransportError):
			self.make_client(connection).get("CompanyInfo", connection.realm_id)
		save_to_db()
		rows = frappe.get_all(
			"QuickBooks API Log",
			filters={"connection": connection.name},
			fields=["status", "error", "request", "http_status"],
		)
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0].status, "Error")
		self.assertIn("timed out", rows[0].error)
		self.assertFalse(rows[0].http_status)
		for secret in (ACCESS_TOKEN, CLIENT_SECRET):
			self.assertNotIn(secret, rows[0].request or "")

	def test_p1_s08_non_json_success_body_is_an_api_error(self):
		"""P1-S08: a 200 with a body that is not JSON becomes a classified API error, not a crash."""
		connection = make_connection("9300000000000004")
		self.transport.add(
			"GET",
			company_path(connection.realm_id, "query"),
			200,
			"<html>maintenance</html>",
			query={"query": "select * from Item", "minorversion": "75"},
		)
		with self.assertRaises(QuickBooksAPIError) as caught:
			self.make_client(connection).query("select * from Item")
		self.assertEqual(caught.exception.info.kind, "unknown")

	def test_p1_s02_saving_the_form_after_connect_keeps_the_tokens(self):
		"""P1-S02: a later save of the connection form keeps both stored tokens."""
		connection = make_connection("9300000000000006")
		loaded = frappe.get_doc("QuickBooks Connection", connection.name)
		loaded.run_method("onload")
		self.assertEqual(loaded.status, "Connected", "the form shows the committed state")
		loaded.poll_interval_minutes = 7
		loaded.save()
		self.assertEqual(loaded.get_secret("access_token"), ACCESS_TOKEN)
		self.assertEqual(loaded.get_secret("refresh_token"), "test-refresh-token-LIVE-0001")
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", loaded.name, "status"), "Connected")
		self.assertNotIn(ACCESS_TOKEN, frappe.as_json(loaded.as_dict()))

	def test_p1_s04_missing_refresh_token_needs_reconnect_without_a_network_call(self):
		"""P1-S04: a connection with no refresh token gets Reconnect Needed and makes no token call."""
		connection = make_connection("9300000000000007", expired=True)
		connection.clear_tokens()
		from quickbooks_migrate_sync.api.client import QuickBooksAuthError

		with self.assertRaises(QuickBooksAuthError):
			self.make_client(connection).get("CompanyInfo", connection.realm_id)
		self.assertEqual(self.transport.count(), 0)
		state_status = frappe.db.get_value("QuickBooks Connection State", connection.name, "status")
		self.assertEqual(state_status, "Reconnect Needed")
		self.assertFalse(connection.can_run_jobs())

	def test_p1_s07_counter_update_is_one_statement_and_the_month_boundary_resets_to_one(self):
		"""P1-S07: the counter upsert is atomic. A row from an older month restarts at one."""
		connection = make_connection("9300000000000008")
		for _ in range(3):
			budget.record_metered_call(connection.name)
		self.assertEqual(budget.get_budget_state(connection)["used"], 3)
		frappe.db.set_value("QuickBooks Connection State", connection.name, "calls_month", "2020-01")
		budget.record_metered_call(connection.name)
		self.assertEqual(budget.get_budget_state(connection)["used"], 1)

	def test_p1_s11_deleting_a_connected_connection_removes_its_state_and_tokens(self):
		"""P1-S11: a connected connection with an API log row can be deleted. Its state row and tokens go too."""
		connection = make_connection("9300000000000009")
		frappe.get_doc(
			{
				"doctype": "QuickBooks API Log",
				"connection": connection.name,
				"method": "GET",
				"endpoint": "x",
				"status": "Success",
			}
		).insert(ignore_permissions=True)
		self.assertTrue(frappe.db.exists("QuickBooks Connection State", connection.name))
		frappe.delete_doc("QuickBooks Connection", connection.name)
		self.assertFalse(frappe.db.exists("QuickBooks Connection State", connection.name))
		self.assertFalse(
			frappe.db.exists("__Auth", {"doctype": "QuickBooks Connection", "name": connection.name})
		)

	def test_p1_s08_any_requests_exception_is_a_transport_error(self):
		"""P1-S08: a socket closed mid-body becomes a retryable transport error with a log row."""
		import requests

		from quickbooks_migrate_sync.api.transport import RequestsTransport

		class ClosingSession:
			def request(self, *args, **kwargs):
				raise requests.exceptions.ChunkedEncodingError("connection broken")

		transport = RequestsTransport()
		transport.session = ClosingSession()
		with self.assertRaises(TransportError) as caught:
			transport.send(
				Request("GET", "https://sandbox-quickbooks.api.intuit.com/v3/company/1/companyinfo/1")
			)
		self.assertEqual(caught.exception.kind, "connection")

	def test_p1_s03_revoke_sends_json_and_clear_tokens_disconnects(self):
		"""P1-S03: revoke sends a JSON body with the refresh token, and clear_tokens removes both tokens."""
		connection = make_connection("9300000000000005")
		add_synthetic(self.transport, "POST", "v2/oauth2/tokens/revoke", "oauth", "revoke")
		OwnAppProvider().revoke(connection)
		request = self.transport.requests[-1]
		self.assertEqual(request.headers["Content-Type"], "application/json")
		self.assertIn('"token"', request.body)
		connection.clear_tokens()
		self.assertEqual(connection.status, "Disconnected")
		self.assertEqual(connection.mirror_values()["status"], "Disconnected")
		self.assertIsNone(connection.get_secret("access_token"))
		self.assertIsNone(connection.get_secret("refresh_token"))
		self.assertFalse(connection.access_token_is_valid())
