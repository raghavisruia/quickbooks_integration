"""Connection document: P1-S09, P1-S10, P1-S13."""

import json
from urllib.parse import parse_qs, urlsplit

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_migrate_sync.api import oauth
from quickbooks_migrate_sync.tests.utils import (
	ACCESS_TOKEN,
	CLIENT_SECRET,
	READER_USER,
	REFRESH_TOKEN,
	ReplayTestCase,
	ensure_user,
	make_connection,
)


class TestConnection(ReplayTestCase):
	def test_p1_s09_no_decrypted_secret_reaches_the_browser(self):
		"""P1-S09: the client never gets a decrypted secret. The form gets the last four characters only."""
		connection = make_connection("9200000000000001", webhook_verifier_token="verifier-token-QRST")
		for payload in (
			frappe.client.get("QuickBooks Connection", connection.name),
			frappe.get_doc("QuickBooks Connection", connection.name).as_dict(),
		):
			blob = json.dumps(payload, default=str)
			for secret in (CLIENT_SECRET, ACCESS_TOKEN, REFRESH_TOKEN, "verifier-token-QRST"):
				self.assertNotIn(secret, blob)
		hints = connection.get_secret_hints()
		self.assertEqual(hints["client_secret"], "****WXYZ")
		self.assertEqual(hints["webhook_verifier_token"], "****QRST")
		self.assertTrue(hints["has_refresh_token"])
		self.assertEqual(connection.get_secret("client_secret"), CLIENT_SECRET)

	def test_p1_s10_unique_company_and_unique_realm(self):
		"""P1-S10: a second connection for the same company, or the same realm and environment, is refused."""
		company = (
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": "QMS Test Company",
					"abbr": "QMST",
					"default_currency": "CAD",
					"country": "Canada",
				}
			)
			.insert()
			.name
		)
		make_connection("9200000000000002", company=company)
		with self.assertRaises((frappe.DuplicateEntryError, frappe.UniqueValidationError)):
			make_connection("9200000000000003", company=company)
		with self.assertRaises((frappe.DuplicateEntryError, frappe.UniqueValidationError)):
			make_connection("9200000000000002")

	def test_p1_s10_same_realm_in_another_environment_is_allowed(self):
		"""P1-S10: the realm index is on realm and environment together."""
		make_connection("9200000000000004")
		other = make_connection("9200000000000004", environment="Production")
		self.assertEqual(other.environment, "Production")

	def test_p1_s10_empty_company_and_realm_do_not_collide(self):
		"""P1-S10: two connections with no company and no realm can exist."""
		first = frappe.get_doc(
			{"doctype": "QuickBooks Connection", "environment": "Sandbox", "company": ""}
		).insert()
		second = frappe.get_doc(
			{"doctype": "QuickBooks Connection", "environment": "Sandbox", "company": "", "realm_id": ""}
		).insert()
		self.assertNotEqual(first.name, second.name)
		self.assertIsNone(second.realm_id)

	def test_p1_s13_user_without_manager_role_cannot_call_a_write_method(self):
		"""P1-S13: a user without the QuickBooks Manager role cannot call a write method of the app."""
		connection = make_connection("9200000000000005")
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			reader_copy = frappe.get_doc("QuickBooks Connection", connection.name)
			self.assertTrue(reader_copy.has_permission("read"))
			with self.assertRaises(frappe.PermissionError):
				reader_copy.get_connect_url()
			with self.assertRaises(frappe.PermissionError):
				oauth.callback(code="x", state="y", realmId="z")
			# A valid state for the reader still fails on the write check of the callback.
			state = parse_qs(urlsplit(oauth.start_connect(reader_copy)).query)["state"][0]
			with self.assertRaises(frappe.PermissionError):
				oauth.callback(code="x", state=state, realmId="z")
		self.assertEqual(self.transport.count(), 0)

	def test_p1_s13_manager_role_can_call_the_write_method(self):
		"""P1-S13: a user with the QuickBooks Manager role can call the write method."""
		connection = make_connection("9200000000000006")
		ensure_user("qms-manager@example.com", ["QuickBooks Manager"])
		with set_user("qms-manager@example.com"):
			url = frappe.get_doc("QuickBooks Connection", connection.name).get_connect_url()
		self.assertIn("state=", url)

	def test_p1_s09_new_connection_returns_a_status_for_the_form_title(self):
		"""Screen defect (d): the first save returns "Not Connected", so the form title has no "null" badge."""
		doc = frappe.client.insert(
			{
				"doctype": "QuickBooks Connection",
				"environment": "Sandbox",
				"company": "",
				"client_id": "test-client-id",
				"client_secret": CLIENT_SECRET,
				"status": None,
			}
		)
		self.assertEqual(doc["status"], "Not Connected")
		meta_default = frappe.get_meta("QuickBooks Connection").get_field("status").default
		self.assertEqual(meta_default, "Not Connected")
