"""Phase 11: the finish of the setup, the company list, the copy, the states, and the roles
(P11-S13 to P11-S18). Move data is the last step: its Finish sets the mode that the Company step
chose (design of 4 Dec 2026)."""

import re
from unittest import mock

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import finish, wizard
from quickbooks_integration.setup.roles import QUICKBOOKS_MANAGER, has_app_permission
from quickbooks_integration.tests.test_phase11_setup import (
	FORBIDDEN,
	SETUP_JS,
	Phase11TestCase,
	js_source,
	ui_strings,
)
from quickbooks_integration.tests.utils import READER_USER, ensure_user


class TestPhase11GoLive(Phase11TestCase):
	def test_p11_s13_finish_sets_the_mode_that_the_company_step_chose(self):
		"""P11-S13: "Don't sync" sets Migrate; "QuickBooks → ERPNext" sets One-way Sync; "Both ways"
		sets Two-way Sync and the two-way date of D23. With books that do not match, Finish keeps
		sync off (D2) and still finishes the setup."""
		connection = self.us_connection()
		connection.db_set({"migration_complete": 1, "reconciled": 1, "mode": "Migrate"})
		connection.reload()
		for direction, mode in (("none", "Migrate"), ("qb", "One-way Sync"), ("both", "Two-way Sync")):
			finish.save_sync(connection, direction, "Every 15 minutes", {})
			connection.save()
			self.assertEqual(finish.finish_setup(connection, [])["mode"], mode, direction)
		self.assertEqual(connection.poll_interval_minutes, 15)
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", connection.name, "setup_complete"), 1)
		self.assertTrue(frappe.db.get_value("QuickBooks Connection", connection.name, "two_way_enabled_on"))
		connection.db_set({"reconciled": 0, "mode": "Migrate"})
		connection.reload()
		self.assertFalse(finish.finish_state(connection)["will_sync"])
		self.assertEqual(finish.finish_setup(connection, [])["mode"], "Migrate")

	def test_after_the_setup_the_sync_choice_sets_the_mode_at_once(self):
		"""After a finished setup, a change of the sync choice changes the mode with the same save:
		"Don't sync" stops the sync. A sync choice with books that do not match keeps sync off (D2)."""
		connection = self.us_connection()
		connection.db_set({"migration_complete": 1, "reconciled": 1, "setup_complete": 1, "mode": "Two-way Sync"})
		connection.reload()
		for direction, mode in (("none", "Migrate"), ("qb", "One-way Sync"), ("both", "Two-way Sync")):
			finish.save_sync(connection, direction, "Every 15 minutes", {})
			connection.save()
			self.assertEqual(frappe.db.get_value("QuickBooks Connection", connection.name, "mode"), mode, direction)
		connection.db_set("reconciled", 0)
		connection.reload()
		finish.save_sync(connection, "qb", "Every 15 minutes", {})
		connection.save()
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", connection.name, "mode"), "Migrate")

	def test_the_token_sets_the_speed(self):
		"""The screen has no choice of speed: with the webhook verifier token the sync is instant
		(a safety-net check every 6 hours), and without it ERPNext checks every 15 minutes. The
		Intuit app screen saves the token, and its save also sets the speed."""
		connection = self.us_connection()
		connection.webhook_verifier_token = None
		connection.save()
		connection.reload()
		finish.save_sync(connection, "qb", None, {})
		connection.save()
		self.assertEqual((connection.sync_speed, connection.poll_interval_minutes), ("Every 15 minutes", 15))
		finish.save_sync(connection, "qb", None, {}, "QMS-TEST-token")
		connection.save()
		# 15 minutes is the poll when the webhooks miss changes; while they work, the poll is a
		# safety net every 6 hours (engine/sync_health.py, 14 Dec 2026).
		self.assertEqual((connection.sync_speed, connection.poll_interval_minutes), ("Instantly", 15))
		# A later save with no new token keeps the stored token, and the speed stays instant.
		connection.reload()
		finish.save_sync(connection, "qb", None, {})
		connection.save()
		self.assertEqual(connection.sync_speed, "Instantly")
		self.assertTrue(connection.get_password("webhook_verifier_token", raise_exception=False))
		# The Intuit app screen: a token saved with the keys makes a 15-minute connection instant.
		other = self.us_connection()
		other.webhook_verifier_token = None
		other.save()
		finish.save_sync(other, "qb", None, {})
		other.save()
		self.assertEqual(other.sync_speed, "Every 15 minutes")
		wizard.save_connect(other.name, None, None, None, "QMS-TEST-token-2")
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", other.name, "sync_speed"), "Instantly")

	def test_set_up_production_copies_the_settings_and_not_the_keys(self):
		"""Set up production: a new Production connection with the sync choice and the rules of the
		test company; no keys, no company, no dates. The tax maps follow by code name."""
		source = self.us_connection()
		source.db_set({"sync_after_move": "Two-way Sync", "conflict_rule": "ERPNext wins"})
		source.reload()
		# The test realm runs as Production in these tests; the copy reads the environment only.
		source.environment = "Sandbox"
		name = finish.copy_to_production(source, "QMS Prod Co")["connection"]
		self.addCleanup(frappe.delete_doc, "QuickBooks Connection", name, force=True)
		copy = frappe.get_doc("QuickBooks Connection", name)
		self.assertEqual(
			(copy.environment, copy.sync_after_move, copy.conflict_rule, copy.copied_from, copy.new_company_name),
			("Production", "Two-way Sync", "ERPNext wins", source.name, "QMS Prod Co"),
		)
		self.assertFalse(copy.client_id or copy.company or copy.cutover_date or copy.realm_id)
		with self.assertRaises(frappe.ValidationError):
			finish.copy_to_production(copy, None)

	def test_p11_s15_a_finished_setup_opens_on_the_summary_and_edit_reaches_each_step(self):
		"""P11-S15: a finished setup has a card on the summary, and the page opens the summary on
		arrival. "Edit" opens Connect, and every step is reachable."""
		connection = self.us_connection()
		connection.db_set({"setup_complete": 1})
		state = wizard.setup_state(connection.name)
		self.assertTrue(state["any_complete"])
		card = next(c for c in state["companies"] if c["name"] == connection.name)
		self.assertTrue(card["setup_complete"])
		self.assertTrue(state["step_status"]["migrate"])
		source = js_source("quickbooks_integration/page/quickbooks_setup/quickbooks_setup.js")
		self.assertIn("this.arriving && this.has_overview() && !step && !this.cur", source)
		# "Settings" on a live company opens its screen "After the move", where the sync choice is.
		edit = source.split("	start_edit(name) {")[1].split("\n	}")[0]
		self.assertIn('this.cur = "sync";', edit)
		self.assertIn("if (this.state.setup_complete) return keys.length - 1;", source)

	def test_p11_s16_the_setup_text_has_none_of_the_forbidden_words(self):
		"""P11-S16: no text that the setup shows uses the words of the copy table."""
		found = []
		for relative in SETUP_JS:
			for text in ui_strings(js_source(relative)):
				found += [(relative, text) for word in FORBIDDEN if re.search(word, text, re.IGNORECASE)]
		from quickbooks_integration.setup.step_list import step_list

		# The messages of the methods that the page calls (round 1 of phase 11).
		for relative in (
			"setup/migration.py",
			"setup/finish.py",
			"migrate/steps.py",
			"migrate/opening_jobs.py",
			"migrate/jobs.py",
		):
			for text in re.findall(r'_\(\s*"((?:[^"\\]|\\.)*)"', js_source(relative)):
				found += [(relative, text) for word in FORBIDDEN if re.search(word, text, re.IGNORECASE)]

		for step in step_list():
			found += [
				("step_list", text)
				for text in step.values()
				for word in FORBIDDEN
				if re.search(word, text, re.IGNORECASE)
			]
		self.assertEqual(found, [])

	def test_p11_s17_each_step_has_a_loading_an_empty_and_an_error_state(self):
		"""P11-S17: the shell shows a skeleton while a step loads and an error state with "Try
		again". Each step file that reads its own data has its own skeleton, empty state, and error."""
		shell = js_source(SETUP_JS[0])
		self.assertIn("render_loading(", shell)
		self.assertIn("frappe.ui.skeleton(", shell)
		self.assertIn('title: __("The setup could not load")', shell)
		# The summary draws from the state that the shell loads: the shell shows its loading and
		# error states, and the summary has its own empty state.
		self.assertIn("frappe.ui.empty_state(", js_source(SETUP_JS[5]))
		# History reads no data of its own: it draws from the state that the shell loads.
		for relative in SETUP_JS[3:5]:
			source = js_source(relative)
			self.assertIn("frappe.ui.skeleton(", source, relative)
			self.assertIn("frappe.ui.empty_state(", source, relative)
			self.assertTrue(
				"error_alert(" in source or 'icon: "circle-alert"' in source or 'theme: "red"' in source,
				relative,
			)
		# The Connect step reads the profile in a job: a skeleton, and the error of the last call.
		connect = js_source(SETUP_JS[1])
		self.assertIn("frappe.ui.skeleton(", connect)
		self.assertIn('title(company || __("QuickBooks did not connect"));', connect)

	def test_p11_s18_the_apps_screen_shows_the_app_to_the_right_roles(self):
		"""P11-S18: has_app_permission is True for a QuickBooks Manager, an Accounts Manager, a
		System Manager, and the Administrator, and False for other users."""
		cases = {
			"qms-p11-qbm@example.com": ([QUICKBOOKS_MANAGER], True),
			"qms-p11-am@example.com": (["Accounts Manager"], True),
			"qms-p11-sm@example.com": (["System Manager"], True),
			"qms-p11-other@example.com": (["Website Manager"], False),
		}
		for user, (roles, expected) in cases.items():
			ensure_user(user, roles)
			with set_user(user):
				self.assertEqual(has_app_permission(), expected, user)
		with set_user("Administrator"):
			self.assertTrue(has_app_permission())

	def test_p11_s18_a_reader_cannot_run_a_new_step_method(self):
		"""P1-S13 for the Phase 11 methods: a reader reads the state and cannot run a step."""
		connection = self.us_connection()
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			self.assertIn("checklist", page.get_migrate_state(connection.name))
			# A reader who opens Move data gets the view, and no job is queued (round 1).
			with mock.patch.object(frappe, "enqueue") as enqueue:
				self.assertFalse(page.open_migrate(connection.name)["queued"])
			enqueue.assert_not_called()
			for call in (
				lambda: page.open_taxes(connection.name),
				lambda: page.start_migration(connection.name),
				lambda: page.finish_setup(connection.name),
				lambda: page.save_history(connection.name, None, "2026-01-01"),
				lambda: page.connect_url(connection.name, "Sandbox", "x", "y"),
			):
				with self.assertRaises(frappe.PermissionError):
					call()
