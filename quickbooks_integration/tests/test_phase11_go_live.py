"""Phase 11: the Go live step, the summary, the copy, the states, and the roles (P11-S13 to P11-S18)."""

import re
from unittest import mock

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import go_live, wizard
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
	def test_p11_s13_go_live_sets_the_mode_through_the_controller_rules(self):
		"""P11-S13: sync off sets Migrate; "QuickBooks → ERPNext" sets One-way Sync; "Both ways"
		sets Two-way Sync and the two-way date of D23."""
		connection = self.us_connection()
		connection.db_set({"migration_complete": 1, "reconciled": 1, "mode": "Migrate"})
		connection.reload()
		self.assertEqual(go_live.save_go_live(connection, 0, None, {}, [])["mode"], "Migrate")
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", connection.name, "setup_complete"), 1)
		self.assertEqual(
			go_live.save_go_live(connection, 1, "inbound", {"poll_interval_minutes": 10}, [])["mode"],
			"One-way Sync",
		)
		self.assertEqual(connection.poll_interval_minutes, 10)
		self.assertEqual(go_live.save_go_live(connection, 1, "both", {}, [])["mode"], "Two-way Sync")
		self.assertTrue(frappe.db.get_value("QuickBooks Connection", connection.name, "two_way_enabled_on"))
		connection.db_set("reconciled", 0)
		connection.reload()
		with self.assertRaises(frappe.ValidationError):
			go_live.save_go_live(connection, 1, "inbound", {}, [])

	def test_p11_s15_a_finished_setup_opens_on_the_summary_and_edit_reaches_each_step(self):
		"""P11-S15: a finished setup has a card on the summary, and the page opens the summary on
		arrival. "Edit" opens Connect, and every step is reachable."""
		connection = self.us_connection()
		connection.db_set({"setup_complete": 1})
		state = wizard.setup_state(connection.name)
		self.assertTrue(state["any_complete"])
		card = next(c for c in state["companies"] if c["name"] == connection.name)
		self.assertTrue(card["setup_complete"])
		self.assertTrue(state["step_status"]["go_live"])
		source = js_source("quickbooks_integration/page/quickbooks_setup/quickbooks_setup.js")
		self.assertIn("this.arriving && this.has_overview() && !step && !this.cur", source)
		self.assertIn('this.cur = "connect";', source)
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
			"setup/go_live.py",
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
		self.assertIn("render_loading()", shell)
		self.assertIn("frappe.ui.skeleton(", shell)
		self.assertIn('title: __("The setup could not load")', shell)
		# The summary draws from the state that the shell loads: the shell shows its loading and
		# error states, and the summary has its own empty state.
		self.assertIn("frappe.ui.empty_state(", js_source(SETUP_JS[5]))
		for relative in SETUP_JS[2:5]:
			source = js_source(relative)
			self.assertIn("frappe.ui.skeleton(", source, relative)
			self.assertIn("frappe.ui.empty_state(", source, relative)
			self.assertTrue(
				"error_alert(" in source or 'icon: "alert-circle"' in source or 'theme: "red"' in source,
				relative,
			)
		# The Connect step reads the profile in a job: a skeleton, and the error of the last call.
		connect = js_source(SETUP_JS[1])
		self.assertIn("frappe.ui.skeleton(", connect)
		self.assertIn('this.error_alert($status, __("QuickBooks did not connect")', connect)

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
				lambda: page.save_go_live(connection.name, 0),
				lambda: page.connect_url(connection.name, "Sandbox", "x", "y"),
			):
				with self.assertRaises(frappe.PermissionError):
					call()
