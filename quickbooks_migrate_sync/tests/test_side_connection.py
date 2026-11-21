"""The client's token handling off the job transaction: P1-S03.

A second database connection cannot share the uncommitted rows of a test, so this file
proves the behavior in one transaction: after a refresh the client holds the new token
and never reads it back through the job's own snapshot.
"""

import frappe
from frappe.utils.password import remove_encrypted_password

from quickbooks_migrate_sync.api.client import QuickBooksClient
from quickbooks_migrate_sync.api.throttle import Throttle
from quickbooks_migrate_sync.api.token_store import TokenStore
from quickbooks_migrate_sync.tests.utils import (
	TOKEN_PATH,
	FakeClock,
	ReplayTestCase,
	add_synthetic,
	company_path,
	make_connection,
)


class TestTokenCache(ReplayTestCase):
	def make_client(self, connection) -> QuickBooksClient:
		clock = FakeClock()
		return QuickBooksClient(
			connection, throttle=Throttle(connection.realm_id, clock=clock.time, sleep=clock.sleep)
		)

	def add_company_info(self, realm: str, times: int = 1) -> None:
		path = company_path(realm, f"companyinfo/{realm}")
		for _ in range(times):
			add_synthetic(
				self.transport, "GET", path, "errors", "company_info_ok", query={"minorversion": "75"}
			)

	def test_p1_s03_client_keeps_the_refreshed_token_without_a_read_through_the_snapshot(self):
		"""P1-S03: after a refresh the client sends the new token on every later call, although the
		stored copy is no longer readable through the job's own transaction."""
		realm = "9500000000000001"
		connection = make_connection(realm, expired=True)
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "refresh")
		self.add_company_info(realm, times=3)
		client = self.make_client(connection)

		client.get("CompanyInfo", realm)
		# Another worker's commit is invisible to this snapshot. Model that by removing the row here.
		remove_encrypted_password("QuickBooks Connection", connection.name, "access_token")
		client.get("CompanyInfo", realm)
		client.get("CompanyInfo", realm)

		self.assertEqual(self.transport.count(path_contains=TOKEN_PATH), 1)
		bearers = [r.headers["Authorization"] for r in self.transport.requests if "companyinfo" in r.url]
		self.assertEqual(bearers, ["Bearer synthetic-access-token-SECOND"] * 3)

	def test_p1_s03_a_401_uses_the_token_that_the_refresh_returned(self):
		"""P1-S03: a 401 on a valid-looking token makes one refresh, and the retry sends the new token."""
		realm = "9500000000000002"
		connection = make_connection(realm)
		add_synthetic(
			self.transport,
			"GET",
			company_path(realm, f"companyinfo/{realm}"),
			"errors",
			"401",
			query={"minorversion": "75"},
		)
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "refresh")
		self.add_company_info(realm)

		data = self.make_client(connection).get("CompanyInfo", realm)

		self.assertEqual(data["CompanyInfo"]["Id"], "1")
		bearers = [r.headers["Authorization"] for r in self.transport.requests if "companyinfo" in r.url]
		self.assertEqual(
			bearers, ["Bearer test-access-token-LIVE-0001", "Bearer synthetic-access-token-SECOND"]
		)
		self.assertEqual(TokenStore(connection.name).read()["access_token"], "synthetic-access-token-SECOND")
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection State", connection.name, "token_version"), 2
		)
