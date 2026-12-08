"""API client: P1-S03, P1-S04, P1-S06, P1-S07, P1-S08."""

import frappe
from frappe.deferred_insert import save_to_db

from quickbooks_integration.api.client import QuickBooksAuthError, QuickBooksClient
from quickbooks_integration.api.constants import MAX_REQUESTS_PER_SECOND, THROTTLE_WAIT_SECONDS
from quickbooks_integration.api.errors import QuickBooksAPIError
from quickbooks_integration.api.throttle import Throttle
from quickbooks_integration.tests.replay import ReplayTransport
from quickbooks_integration.tests.utils import (
	ACCESS_TOKEN,
	CLIENT_SECRET,
	REFRESH_TOKEN,
	TOKEN_PATH,
	FakeClock,
	ReplayTestCase,
	add_synthetic,
	company_path,
	make_connection,
)

SECRETS = (
	ACCESS_TOKEN,
	REFRESH_TOKEN,
	CLIENT_SECRET,
	"synthetic-access-token-SECOND",
	"synthetic-refresh-token-SECOND",
)


class TimedReplayTransport(ReplayTransport):
	"""Records the fake clock time of each request."""

	def __init__(self, clock: FakeClock):
		super().__init__()
		self.clock = clock
		self.times: list[float] = []

	def send(self, request):
		self.times.append(self.clock.time())
		return super().send(request)


class TestClient(ReplayTestCase):
	def make_client(self, connection, clock: FakeClock | None = None) -> QuickBooksClient:
		clock = clock or FakeClock()
		return QuickBooksClient(
			connection, throttle=Throttle(connection.realm_id, clock=clock.time, sleep=clock.sleep)
		)

	def add_company_info(self, realm_id: str, name: str = "company_info_ok") -> None:
		add_synthetic(
			self.transport,
			"GET",
			company_path(realm_id, f"companyinfo/{realm_id}"),
			"errors",
			name,
			query={"minorversion": "75"},
		)

	def log_rows(self, connection) -> list[dict]:
		save_to_db()
		return frappe.get_all(
			"QuickBooks API Log",
			filters={"connection": connection.name},
			fields=[
				"endpoint",
				"http_status",
				"duration_ms",
				"intuit_tid",
				"status",
				"request",
				"response",
				"error",
				"metered",
			],
			order_by="creation asc",
		)

	# ---------------------------------------------------------------- P1-S03

	def test_p1_s03_expired_token_refreshes_once_and_stores_new_refresh_token(self):
		"""P1-S03: an expired access token starts one refresh and the new refresh token is stored."""
		realm = "9100000000000001"
		connection = make_connection(realm, expired=True)
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "refresh")
		self.add_company_info(realm)

		data = self.make_client(connection).get("CompanyInfo", realm)

		self.assertEqual(data["CompanyInfo"]["CompanyName"], "Synthetic Co")
		self.assertEqual(self.transport.count(path_contains=TOKEN_PATH), 1)
		connection = frappe.get_doc("QuickBooks Connection", connection.name)
		self.assertEqual(connection.get_secret("refresh_token"), "synthetic-refresh-token-SECOND")
		self.assertEqual(connection.get_secret("access_token"), "synthetic-access-token-SECOND")
		self.assertFalse(connection.access_token_is_valid(), "the row copy lags until a request mirrors it")
		connection.reload_token_state()
		self.assertTrue(connection.access_token_is_valid())
		bearer = self.transport.requests[-1].headers["Authorization"]
		self.assertEqual(bearer, "Bearer synthetic-access-token-SECOND")

	def test_p1_s03_two_clients_with_stale_state_make_one_refresh_call(self):
		"""P1-S03: two calls at the same time make one refresh call. The second re-reads under the lock."""
		realm = "9100000000000002"
		connection = make_connection(realm, expired=True)
		stale_copy = frappe.get_doc("QuickBooks Connection", connection.name)
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "refresh")
		self.add_company_info(realm)
		self.add_company_info(realm)

		self.make_client(connection).get("CompanyInfo", realm)
		self.make_client(stale_copy).get("CompanyInfo", realm)

		self.assertEqual(self.transport.count(path_contains=TOKEN_PATH), 1)
		self.assertEqual(self.transport.count(path_contains="companyinfo"), 2)

	def test_p1_s03_valid_token_makes_no_refresh_call(self):
		"""P1-S03: a valid token is used as it is."""
		realm = "9100000000000003"
		connection = make_connection(realm)
		self.add_company_info(realm)
		self.make_client(connection).get("CompanyInfo", realm)
		self.assertEqual(self.transport.count(path_contains=TOKEN_PATH), 0)

	# ---------------------------------------------------------------- P1-S04

	def test_p1_s04_invalid_grant_sets_reconnect_needed_and_stops_jobs(self):
		"""P1-S04: a refresh that fails with invalid_grant sets Reconnect Needed and stops the jobs."""
		realm = "9100000000000004"
		connection = make_connection(realm, expired=True)
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "invalid_grant")
		self.assertTrue(connection.can_run_jobs())

		with self.assertRaises(QuickBooksAuthError):
			self.make_client(connection).get("CompanyInfo", realm)

		state = connection.reload_token_state()
		self.assertEqual(state["status"], "Reconnect Needed")
		self.assertFalse(connection.can_run_jobs())
		self.assertIn("connect to QuickBooks again", state["last_error"])
		fresh = frappe.get_doc("QuickBooks Connection", connection.name)
		self.assertEqual(fresh.mirror_values()["status"], "Reconnect Needed")
		self.assertEqual(self.transport.count(path_contains="companyinfo"), 0)

	# ---------------------------------------------------------------- P1-S06

	def test_p1_s06_429_waits_and_tries_once_more(self):
		"""P1-S06: a 429 response causes a wait and one more attempt."""
		realm = "9100000000000006"
		connection = make_connection(realm)
		clock = FakeClock()
		self.add_company_info(realm, "429")
		self.add_company_info(realm, "company_info_ok")

		data = self.make_client(connection, clock).get("CompanyInfo", realm)

		self.assertEqual(data["CompanyInfo"]["Id"], "1")
		self.assertEqual(self.transport.count(path_contains="companyinfo"), 2)
		self.assertIn(float(THROTTLE_WAIT_SECONDS), clock.sleeps)

	def test_p1_s06_request_rate_stays_under_the_limits(self):
		"""P1-S06: the request rate stays under 10 calls in one second."""
		realm = "9100000000000007"
		connection = make_connection(realm)
		clock = FakeClock()
		timed = TimedReplayTransport(clock)
		from quickbooks_integration.api.transport import set_transport

		set_transport(timed)
		self.transport = timed
		for _ in range(25):
			self.add_company_info(realm)

		client = self.make_client(connection, clock)
		for _ in range(25):
			client.get("CompanyInfo", realm)

		per_second = {}
		for t in timed.times:
			per_second[int(t)] = per_second.get(int(t), 0) + 1
		self.assertEqual(sum(per_second.values()), 25)
		self.assertLessEqual(max(per_second.values()), MAX_REQUESTS_PER_SECOND)
		self.assertGreaterEqual(len(per_second), 3)

	# ---------------------------------------------------------------- P1-S07

	def test_p1_s07_metered_calls_count_and_writes_do_not(self):
		"""P1-S07: each metered call increases the monthly count. A write call does not."""
		realm = "9100000000000008"
		connection = make_connection(realm)
		self.add_company_info(realm)
		self.add_company_info(realm)
		add_synthetic(
			self.transport,
			"POST",
			company_path(realm, "customer"),
			"errors",
			"customer_write_ok",
			query={"minorversion": "75"},
		)
		client = self.make_client(connection)

		client.get("CompanyInfo", realm)
		client.get("CompanyInfo", realm)
		client.write("Customer", {"DisplayName": "QMS-TEST-Customer"})

		from quickbooks_integration.api.budget import get_budget_state

		state = get_budget_state(connection)
		self.assertEqual(state["used"], 2)
		self.assertEqual(state["month"], frappe.utils.nowdate()[:7])
		stored = frappe.db.get_value("QuickBooks Connection State", connection.name, "calls_used_this_month")
		self.assertEqual(stored, 2)
		write_request = self.transport.requests[-1]
		self.assertIn("requestid", write_request.params)
		self.assertLessEqual(len(write_request.params["requestid"]), 50)

	# ---------------------------------------------------------------- P1-S08

	def test_p1_s08_each_call_writes_one_log_row_without_secrets(self):
		"""P1-S08: each API call writes one log row with status, duration, and intuit_tid, and no secret."""
		realm = "9100000000000009"
		connection = make_connection(realm, expired=True)
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "refresh")
		self.add_company_info(realm)
		self.add_company_info(realm, "610")
		client = self.make_client(connection)

		client.get("CompanyInfo", realm)
		with self.assertRaises(QuickBooksAPIError) as caught:
			client.get("CompanyInfo", realm)

		rows = self.log_rows(connection)
		self.assertEqual(len(rows), 3, "one refresh call, one success, one error")
		self.assertEqual([r.http_status for r in rows], [200, 200, 400])
		self.assertEqual([r.status for r in rows], ["Success", "Success", "Error"])
		self.assertEqual(rows[1].intuit_tid, "synthetic-tid-companyinfo")
		self.assertTrue(all(r.duration_ms >= 0 for r in rows))
		self.assertTrue(rows[1].metered)
		self.assertFalse(rows[0].metered)
		for row in rows:
			blob = " ".join(str(v) for v in row.values())
			for secret in SECRETS:
				self.assertNotIn(secret, blob)
			self.assertNotIn("Bearer ", blob.replace("Bearer [REDACTED]", ""))
		for secret in SECRETS:
			self.assertNotIn(secret, str(caught.exception))
			self.assertNotIn(secret, caught.exception.info.detail)
