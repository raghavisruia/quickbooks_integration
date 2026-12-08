"""OAuth connect and callback: P1-S01, P1-S02."""

from unittest import mock
from urllib.parse import parse_qs, urlsplit

import frappe

from quickbooks_integration.api import oauth
from quickbooks_integration.api.constants import SCOPE
from quickbooks_integration.tests.utils import TOKEN_PATH, ReplayTestCase, add_synthetic, make_connection


class TestOAuth(ReplayTestCase):
	def test_p1_s01_connect_url_has_client_id_scope_redirect_and_state(self):
		"""P1-S01: the connect URL has the client ID, the scope, the redirect URI, and a state value."""
		connection = make_connection("9000000000000001")
		url = connection.get_connect_url()
		parts = urlsplit(url)
		query = parse_qs(parts.query)
		self.assertEqual(parts.netloc, "appcenter.intuit.com")
		self.assertEqual(query["client_id"], ["test-client-id"])
		self.assertEqual(query["scope"], [SCOPE])
		self.assertEqual(query["redirect_uri"], [connection.redirect_uri])
		self.assertEqual(query["response_type"], ["code"])
		self.assertEqual(len(query["state"][0]), 32)
		self.assertIn("/api/method/quickbooks_integration.api.oauth.callback", connection.redirect_uri)

	def test_p1_s01_callback_refuses_wrong_state(self):
		"""P1-S01: the callback refuses a wrong state and stores nothing."""
		connection = make_connection("9000000000000002")
		connection.get_connect_url()
		oauth.callback(code="abc", state="not-the-state", realmId="123")
		# A plain page with one way out, not the raw error page (UX pass of the messages).
		self.assertEqual(frappe.local.response.get("type"), "page")
		self.assertEqual(frappe.local.response.get("http_status_code"), 403)
		self.assertEqual(self.transport.count(), 0)

	def test_p1_s01_state_can_be_used_once(self):
		"""P1-S01: a state value works one time only."""
		connection = make_connection("9000000000000003")
		state = parse_qs(urlsplit(connection.get_connect_url()).query)["state"][0]
		self.assertEqual(oauth.pop_state(state)["connection"], connection.name)
		with self.assertRaises(frappe.PermissionError):
			oauth.pop_state(state)

	def test_p1_s02_callback_stores_tokens_realm_and_status(self):
		"""P1-S02: the callback stores the tokens in Password fields, sets the realm ID and the status Connected."""
		connection = frappe.get_doc(
			{
				"doctype": "QuickBooks Connection",
				"environment": "Sandbox",
				"company": "",
				"client_id": "test-client-id",
				"client_secret": "secret-1234",
			}
		).insert()
		state = parse_qs(urlsplit(connection.get_connect_url()).query)["state"][0]
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "code_exchange")

		oauth.callback(code="auth-code", state=state, realmId="9000000000000004")

		connection.reload()
		self.assertEqual(connection.status, "Connected")
		self.assertEqual(connection.realm_id, "9000000000000004")
		self.assertEqual(connection.get_secret("access_token"), "synthetic-access-token-FIRST")
		self.assertEqual(connection.get_secret("refresh_token"), "synthetic-refresh-token-FIRST")
		self.assertTrue(connection.access_token_is_valid())
		self.assertNotEqual(
			connection.access_token, "synthetic-access-token-FIRST", "the column never holds the token"
		)
		self.assertEqual(frappe.local.response.get("type"), "redirect")
		self.assertIn(f"/desk/quickbooks-connection/{connection.name}", frappe.local.response.get("location"))
		self.assertTrue(frappe.local.flags.commit)

	def test_p1_s02_callback_with_error_keeps_status(self):
		"""P1-S02: an Intuit error on the callback records the error and makes no token call."""
		connection = frappe.get_doc(
			{
				"doctype": "QuickBooks Connection",
				"environment": "Sandbox",
				"company": "",
				"client_id": "test-client-id",
				"client_secret": "secret-5678",
			}
		).insert()
		# The realm is a step field, so only the connect flow sets it.
		connection.db_set("realm_id", "9000000000000005")
		state = parse_qs(urlsplit(connection.get_connect_url()).query)["state"][0]
		oauth.callback(code=None, state=state, realmId=None, error="access_denied")
		self.assertEqual(
			frappe.db.get_value("QuickBooks Connection", connection.name, "status"), "Not Connected"
		)
		mirror = connection.mirror_values()
		# Plain words, with no Intuit code (UX round 7 of phase 13).
		self.assertEqual(
			mirror["last_error"],
			"You did not allow ERPNext to use QuickBooks. Click Connect to QuickBooks, then click Connect.",
		)
		self.assertEqual(mirror["status"], "Not Connected", "a new state row starts with the row status")
		self.assertEqual(self.transport.count(), 0)
		# Another Intuit error: a plain message on the screen, and the code in the Error Log (round 8).
		state = parse_qs(urlsplit(connection.get_connect_url()).query)["state"][0]
		with mock.patch.object(frappe, "log_error") as log_error:
			oauth.callback(code=None, state=state, realmId=None, error="invalid_client")
		self.assertEqual(
			connection.mirror_values()["last_error"],
			"QuickBooks did not finish the sign-in. Check the Client ID and the Client Secret, then click Connect to QuickBooks.",
		)
		self.assertIn("invalid_client", log_error.call_args.kwargs["message"])
