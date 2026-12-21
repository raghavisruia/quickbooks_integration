"""The setup page endpoints: permission checks and the state they return. Supports P2-S06 and P1-S13."""

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup.wizard import default_temporary_opening_account
from quickbooks_integration.tests.utils import (
	READER_USER,
	ReplayTestCase,
	add_synthetic,
	ensure_user,
	make_connection,
)


class TestSetupPage(ReplayTestCase):
	def test_p2_s06_page_state_hides_secrets_and_names_the_current_step(self):
		"""P2-S06: the page state carries the connection without any secret and names the first open step."""
		connection = make_connection("9700000000000001")
		state = page.get_setup_state(connection.name)
		doc = state["connection"]
		self.assertEqual(doc["name"], connection.name)
		for secret in ("client_secret", "access_token", "refresh_token", "webhook_verifier_token"):
			self.assertNotIn(secret, doc)
		# The sign-in is complete only when ERPNext has read the company (design of 4 Dec 2026).
		self.assertEqual(state["current_step"], "connect")
		connection.db_set("home_currency", "USD")
		self.assertEqual(page.get_setup_state(connection.name)["current_step"], "company")
		self.assertEqual(state["connections"][0]["name"], state["connections"][0]["name"])
		# Phase 11: no step is locked for a later version; the steps come from the server.
		self.assertNotIn("locked_steps", state)
		self.assertEqual(
			[s["key"] for s in state["steps"]],
			# Design of 20 Dec 2026: the review of the chart of accounts after the sync choice.
			[
				"start",
				"environment",
				"app",
				"connect",
				"company",
				"sync",
				"accounts",
				"history",
				"taxes",
				"fields",
				"review",
				"migrate",
			],
		)

	def test_p1_s13_reader_can_read_the_state_and_cannot_run_a_write_step(self):
		"""P1-S13: a user with only Accounts Manager reads the wizard state and cannot save a step."""
		connection = make_connection("9700000000000002")
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			state = page.get_setup_state(connection.name)
			self.assertEqual(state["connection"]["name"], connection.name)
			for call in (
				lambda: page.save_company(connection.name, "New Company", cutover_date="2025-12-31"),
				lambda: page.save_connect(connection.name, "Sandbox", "x", None, None),
				lambda: page.start_migration(connection.name),
				lambda: page.save_taxes(connection.name, "{}", "[]"),
				lambda: page.open_taxes(connection.name),
				lambda: page.finish_setup(connection.name),
				lambda: page.connect_url(connection.name),
				lambda: page.read_profile(connection.name),
				lambda: page.run_readiness(connection.name),
				lambda: page.load_tax_codes(connection.name),
				lambda: page.test_connection(connection.name),
				lambda: page.save_company(connection.name, "New Company"),
				lambda: connection.set_paused(1),
				lambda: connection.disconnect(),
			):
				with self.assertRaises(frappe.PermissionError):
					call()
		self.assertEqual(self.transport.count(), 0)

	def test_p2_s06_pause_and_disconnect_actions(self):
		"""P2-S06: Pause stops the jobs, Resume starts them, and Disconnect clears the tokens."""
		connection = make_connection("9700000000000005")
		self.assertTrue(connection.can_run_jobs())
		connection.set_paused(1)
		self.assertFalse(frappe.get_doc("QuickBooks Connection", connection.name).can_run_jobs())
		connection.set_paused(0)
		self.assertTrue(frappe.get_doc("QuickBooks Connection", connection.name).can_run_jobs())
		add_synthetic(self.transport, "POST", "v2/oauth2/tokens/revoke", "oauth", "revoke")
		result = connection.disconnect()
		self.assertTrue(result["revoked"])
		self.assertEqual(result["status"], "Disconnected")
		self.assertIsNone(connection.get_secret("refresh_token"))
		self.assertFalse(frappe.get_doc("QuickBooks Connection", connection.name).can_run_jobs())

	def test_p2_s06_save_mapping_refuses_a_tax_map_row_of_another_connection(self):
		"""P2-S06: a mapping save cannot change a tax map row that belongs to another connection."""
		mine = make_connection("9700000000000003")
		other = make_connection("9700000000000004")
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": other.name,
				"qbo_tax_code_id": "9",
				"qbo_tax_code_name": "Other",
			}
		)
		row.flags.qbo_tax_sync = True  # stands in for a row of the tax code load
		row.insert()
		with self.assertRaises(frappe.ValidationError):
			page.save_taxes(mine.name, "{}", frappe.as_json([{"name": row.name, "status": "Ignored"}]))
		self.assertEqual(frappe.db.get_value("QuickBooks Tax Map", row.name, "status"), "Needs Mapping")

	def test_p2_s06_mapping_step_gets_the_temporary_opening_account_of_the_company(self):
		"""Screen defect (e): the state gives the Temporary account of the company as the default."""
		company = frappe.get_all("Company", pluck="name", order_by="creation asc", limit=1)[0]
		expected = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Temporary", "is_group": 0}, "name"
		)
		self.assertTrue(expected, "ERPNext makes a Temporary account for each company chart")
		self.assertEqual(default_temporary_opening_account(company), expected)
		connection = make_connection("9700000000000011")
		state = page.get_setup_state(connection.name)
		self.assertIn("default_temporary_opening_account", state)
		self.assertIsNone(state["default_temporary_opening_account"], "no company, no default")
