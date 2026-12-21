"""Phase 11: the setup in six steps and a summary (P11-S01 to P11-S18)."""

import json
import os
import re
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import frappe

from quickbooks_integration.api import oauth
from quickbooks_integration.migrate import jobs
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import migration, wizard
from quickbooks_integration.tests.test_wizard import US_COMPANY_NAME, WizardTestCase
from quickbooks_integration.tests.utils import TOKEN_PATH, add_synthetic

SETUP_JS = (
	"quickbooks_integration/page/quickbooks_setup/quickbooks_setup.js",
	"public/js/quickbooks_setup/steps_setup.js",
	"public/js/quickbooks_setup/steps_history.js",
	"public/js/quickbooks_setup/steps_mapping.js",
	"public/js/quickbooks_setup/steps_migrate.js",
	"public/js/quickbooks_setup/steps_summary.js",
	"public/js/quickbooks_setup/setup_components.js",
	# Check Your Data and the screen after the move (design of 20 Dec 2026).
	"public/js/quickbooks_setup/steps_check.js",
	"public/js/quickbooks_setup/steps_done.js",
)
# The words that the setup must not show (SPEC 12.1, the copy table).
FORBIDDEN = (
	r"\bcutover\b",
	r"\bmasters\b",
	r"\bR[1-6]\b",
	r"\bPASS\b",
	r"\bFAIL\b",
	r"\bpath\b",
	r"region module",
	r"temporary opening",
)


def js_source(relative: str) -> str:
	with open(os.path.join(frappe.get_app_path("quickbooks_integration"), relative)) as fh:
		return fh.read()


def ui_strings(source: str) -> list[str]:
	"""The texts in __("...") calls: the words that the user reads."""
	return re.findall(r'__\("((?:[^"\\]|\\.)*)"', source)


class Phase11TestCase(WizardTestCase):
	"""The helpers of the phase 11 tests."""

	def tearDown(self):
		for name in frappe.get_all("QuickBooks Connection", pluck="name"):
			frappe.cache.delete_value(jobs.lock_key(name))
			frappe.cache.delete_value(migration.READINESS_FLAG.format(name))
		super().tearDown()

	def profiled(self, **values):
		connection = self.us_connection(**values)
		wizard.read_profile(connection)
		connection.reload()
		return connection

	def with_company(self, **values):
		connection = self.profiled(**values)
		wizard.save_company(connection, "Existing Company", self.usd_company, None, None, "2025-12-31")
		connection.reload()
		return connection


class TestPhase11Setup(Phase11TestCase):
	def test_p11_s01_a_new_connection_opens_on_before_you_start_with_the_redirect_uri(self):
		"""P11-S01: with no connection, the first step is "Welcome" in the phase "Before You Start",
		and the state gives the redirect URI and the webhook endpoint URL; the Intuit app step shows
		each with a Copy button."""
		with mock.patch.object(frappe, "get_list", return_value=[]):
			state = wizard.setup_state(None)
		self.assertIsNone(state["connection"])
		self.assertEqual(state["steps"][0]["key"], "start")
		self.assertEqual(state["steps"][0]["label"], "Welcome")
		self.assertEqual(state["phases"]["start"], "Before You Start")
		self.assertIn("/api/method/quickbooks_integration", state["redirect_uri"])
		source = js_source("public/js/quickbooks_setup/steps_setup.js")
		self.assertTrue(
			state["webhook_url"].endswith("/api/method/quickbooks_integration.api.webhooks.receive")
		)
		self.assertIn("copy_to_clipboard(url)", source)
		self.assertIn("this.copy_row($hooks, this.state.webhook_url", source)
		self.assertIn('__("Copy")', source)

	def test_p11_s02_connect_saves_the_keys_and_returns_the_intuit_url(self):
		"""P11-S02: "Connect to QuickBooks" saves the keys and returns the Intuit URL. A changed
		secret is saved first, so Intuit uses it."""
		result = page.connect_url(None, "Sandbox", "QMS-TEST-client", "first-secret")
		connection = frappe.get_doc("QuickBooks Connection", result["connection"])
		self.assertEqual(connection.get_secret("client_secret"), "first-secret")
		query = parse_qs(urlsplit(result["url"]).query)
		self.assertEqual(query["client_id"], ["QMS-TEST-client"])
		page.connect_url(connection.name, "Sandbox", "QMS-TEST-client", "second-secret")
		connection.reload()
		self.assertEqual(connection.get_secret("client_secret"), "second-secret")

	def test_a_sign_in_in_a_new_tab_tells_the_first_tab_and_closes(self):
		"""With new_tab, the callback answers with a page that sends the connection on the sign-in
		channel and closes the tab, and that page links to the Connect step."""
		connection = self.us_connection()
		state = parse_qs(urlsplit(oauth.start_connect(connection, return_to="setup", new_tab=True)).query)[
			"state"
		][0]
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "code_exchange")
		with mock.patch.object(frappe, "enqueue"), mock.patch.object(frappe, "respond_as_web_page") as page:
			oauth.callback(code="auth-code", state=state, realmId=connection.realm_id or "9341458749322711")
		self.assertNotEqual(frappe.local.response.get("type"), "redirect")
		title, html = page.call_args.args
		self.assertEqual(title, "Signed in to QuickBooks")
		self.assertIn(f'BroadcastChannel("{oauth.SIGNIN_CHANNEL}")', html)
		self.assertIn(json.dumps(connection.name), html)
		self.assertIn("window.close()", html)
		self.assertEqual(
			page.call_args.kwargs["primary_action"],
			f"/desk/quickbooks/quickbooks-setup?connection={connection.name}&step=connect",
		)

	def test_the_sign_in_writes_no_virtual_field_on_the_connection_row(self):
		"""The call counter fields are virtual on the connection: a new site has no column for them,
		so the row copy that the callback writes leaves them out."""
		connection = self.us_connection()
		state = parse_qs(urlsplit(oauth.start_connect(connection, return_to="setup")).query)["state"][0]
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "code_exchange")
		meta = frappe.get_meta("QuickBooks Connection")
		virtual = {f.fieldname for f in meta.fields if f.is_virtual}
		self.assertIn("calls_month", virtual)
		written = []
		real_set_value = frappe.db.set_value

		def spy(doctype, name, field, *args, **kwargs):
			if doctype == "QuickBooks Connection" and isinstance(field, dict):
				written.extend(field)
			return real_set_value(doctype, name, field, *args, **kwargs)

		with mock.patch.object(frappe, "enqueue"), mock.patch.object(frappe.db, "set_value", spy):
			oauth.callback(code="auth-code", state=state, realmId=connection.realm_id or "9341458749322711")
		self.assertIn("access_token", written)
		self.assertFalse(virtual & set(written))

	def test_p11_s03_the_callback_queues_the_profile_read_and_opens_the_new_route(self):
		"""P11-S03: after OAuth, the callback queues the profile read as a short job and redirects to
		/desk/quickbooks/quickbooks-setup. The job reads the profile, so the Connect step shows the
		company name, the country, and the currency."""
		connection = self.us_connection()
		connection.db_set({"realm_id": None, "qbo_company_name": None})
		state = parse_qs(urlsplit(oauth.start_connect(connection, return_to="setup")).query)["state"][0]
		add_synthetic(self.transport, "POST", TOKEN_PATH, "oauth", "code_exchange")
		with mock.patch.object(frappe, "enqueue") as enqueue:
			oauth.callback(code="auth-code", state=state, realmId=connection.realm_id or "9341458749322711")
		self.assertEqual(
			frappe.local.response["location"],
			f"/desk/quickbooks/quickbooks-setup?connection={connection.name}&step=connect",
		)
		queued = [c for c in enqueue.call_args_list if c.args[0].endswith("wizard.profile_job")]
		self.assertEqual(len(queued), 1)
		self.assertEqual(queued[0].kwargs["queue"], "short")
		wizard.profile_job(connection.name)
		doc = wizard.setup_state(connection.name)["connection"]
		self.assertEqual(doc["status"], "Connected")
		self.assertEqual(
			(doc["qbo_company_name"], doc["country_name"], doc["home_currency"]),
			(US_COMPANY_NAME, "United States", "USD"),
		)

	def test_p11_s04_the_webhook_token_is_on_the_intuit_app_screen(self):
		"""P11-S04: the token field is on the Intuit app screen with the keys, and no screen offers a
		choice of speed (owner decision of 14 Dec 2026); the old Connect save with live updates off
		still clears the stored token."""
		source = js_source("public/js/quickbooks_setup/steps_setup.js")
		app = source[source.index("	render_app() {") : source.index("	render_connect() {")]
		self.assertIn('fieldname: "webhook_verifier_token"', app)
		self.assertIn("webhook_verifier_token: token.get_value()", app)
		self.assertNotIn('value: "Instantly"', source)
		connection = self.us_connection()
		wizard.save_connect(connection.name, None, None, None, "QMS-TEST-token", 1)
		self.assertEqual(
			frappe.get_doc("QuickBooks Connection", connection.name).get_secret("webhook_verifier_token"),
			"QMS-TEST-token",
		)
		wizard.save_connect(connection.name, None, None, None, None, 0)
		self.assertFalse(
			frappe.get_doc("QuickBooks Connection", connection.name).get_secret("webhook_verifier_token")
		)

	def test_p11_s05_the_company_step_saves_the_company_and_the_dates_in_one_call(self):
		"""P11-S05: one save sets the company and the start date. With "Bring older transactions"
		off, the history start date is cleared."""
		connection = self.profiled()
		page.save_company(
			connection.name, "Existing Company", self.usd_company, None, None, "2025-12-31", "2025-01-01"
		)
		connection.reload()
		self.assertEqual(
			(connection.company, str(connection.cutover_date), str(connection.history_start_date)),
			(self.usd_company, "2025-12-31", "2025-01-01"),
		)
		page.save_company(
			connection.name, "Existing Company", self.usd_company, None, None, "2025-12-31", None
		)
		connection.reload()
		self.assertIsNone(connection.history_start_date)
		self.assertTrue(wizard.step_status(connection)["company"])

	def test_p11_s06_opening_the_taxes_step_queues_the_tax_load_once(self):
		"""P11-S06: the first open of the Taxes step queues the tax code load; a second open while
		it runs does not queue it again."""
		connection = self.with_company()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			self.assertTrue(wizard.open_taxes(connection)["queued"])
			self.assertFalse(wizard.open_taxes(connection)["queued"])
		self.assertEqual(sum(1 for c in enqueue.call_args_list if c.args[0].endswith("jobs.tax_job")), 1)

	def test_p11_s07_the_taxes_step_names_a_code_that_is_still_to_map(self):
		"""P11-S07: the step does not continue while a code is "To map"; the message names it."""
		connection = self.with_company()
		wizard.load_tax_codes(connection)
		rows = wizard.tax_map_rows(connection.name)
		open_row = rows[0]
		account = frappe.get_all(
			"Account", filters={"company": self.usd_company, "is_group": 0}, pluck="name", limit=1
		)[0]
		with self.assertRaises(frappe.ValidationError) as caught:
			wizard.save_taxes(
				connection,
				{"temporary_opening_account": account},
				[{"name": r["name"], "status": "Ignored"} for r in rows[1:]],
			)
		self.assertIn(open_row["qbo_tax_code_name"], str(caught.exception))
		# The design of 20 Dec 2026: a code with no template is an item of the Review tab, and
		# Continue waits until nothing is pending (steps_mapping.js, steps_tax_review.js).
		source = js_source("public/js/quickbooks_setup/steps_mapping.js")
		self.assertIn('__("Resolve the items to review first.")', source)
		self.assertIn(
			'__("Codes With No Template")', js_source("public/js/quickbooks_setup/steps_tax_review.js")
		)

	def test_p11_s08_the_move_data_step_queues_the_check_once_and_shows_only_actions_as_rows(self):
		"""P11-S08: the first open queues the readiness check; a second open does not. Only the items
		of severity "action" are rows; the other items are notes in a count with a hover card."""
		connection = self.with_company()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			self.assertTrue(page.open_migrate(connection.name)["queued"])
			second = page.open_migrate(connection.name)
		self.assertFalse(second["queued"])
		self.assertTrue(second["readiness_running"])
		self.assertEqual(sum(1 for c in enqueue.call_args_list if c.args[0].endswith("readiness_job")), 1)
		report = [
			{"key": "a", "severity": "action", "title": "Same name"},
			{"key": "b", "severity": "warning", "title": "Tax IDs"},
			{"key": "c", "severity": "info", "title": "Payroll"},
		]
		view = migration.readiness_view(report)
		self.assertEqual([i["key"] for i in view["actions"]], ["a"])
		self.assertEqual([i["key"] for i in view["notes"]], ["b", "c"])
		# Design of 20 Dec 2026: the notes are under the information icon of Check Your Data.
		source = js_source("public/js/quickbooks_setup/steps_check.js")
		self.assertIn("frappe.ui.hover_card($notes", source)

	def test_p11_s09_start_migration_needs_the_match_decision_on_an_existing_company(self):
		"""P11-S09: on an existing company, the start is refused until the pairs are reviewed."""
		connection = self.with_company()
		connection.db_set("readiness_report", json.dumps([{"key": "x", "severity": "info", "title": "x"}]))
		with self.assertRaises(frappe.ValidationError) as caught:
			migration.start_migration(connection)
		self.assertIn("review the pairs", str(caught.exception))

	def test_p11_s10_the_chain_queues_the_opening_after_a_pass_and_resumes_where_it_stopped(self):
		"""P11-S10: a PASS of R1 in the chain queues the opening with the same lock; a FAIL stops the
		chain. "Resume" starts from the step that stopped."""
		connection = self.us_connection()
		jobs.take_lock(connection.name, "chain-1", "running")
		with mock.patch("quickbooks_integration.migrate.opening_jobs.frappe.enqueue") as enqueue:
			jobs.after_masters(connection, {"result": "PASS"}, None, "chain-1", True)
		self.assertTrue(
			enqueue.call_args.kwargs["job_id"].startswith(f"qbo-opening::{connection.name}::chain-1")
		)
		self.assertEqual(frappe.cache.get_value(jobs.lock_key(connection.name)), "chain-1")
		with mock.patch("quickbooks_integration.migrate.opening_jobs.frappe.enqueue") as enqueue:
			jobs.after_masters(connection, {"result": "FAIL"}, None, "chain-1", True)
		enqueue.assert_not_called()
		connection.db_set("readiness_report", json.dumps([{"key": "x", "severity": "info", "title": "x"}]))
		with (
			mock.patch(
				"quickbooks_integration.migrate.steps.queue_masters", return_value={"queued": True}
			) as masters,
			mock.patch(
				"quickbooks_integration.migrate.opening_jobs.queue_opening", return_value={"queued": True}
			) as opening,
			mock.patch(
				"quickbooks_integration.migrate.opening_jobs.queue_reconciliation",
				return_value={"queued": True},
			),
		):
			self.assertEqual(migration.start_migration(connection)["from"], "masters")
			masters.assert_called_once_with(connection, then_opening=True)
			jobs.store_result(connection.name, "R1", {"check": "R1", "result": "PASS", "rows": []})
			self.assertEqual(migration.start_migration(connection)["from"], "opening")
			opening.assert_called_once()
			connection.db_set("migration_complete", 1)
			self.assertEqual(migration.start_migration(connection)["from"], "reconcile")

	def test_p11_s11_the_checklist_shows_four_rows_with_their_states(self):
		"""P11-S11: the checklist has four rows; each is waiting, running, done, failed, or skipped,
		and the step says that the user can leave the page."""
		connection = self.us_connection()
		view = page.get_migrate_state(connection.name)
		self.assertEqual(
			[r["key"] for r in view["checklist"]], ["masters", "opening", "history", "reconcile"]
		)
		self.assertEqual(
			[r["status"] for r in view["checklist"]], ["waiting", "waiting", "skipped", "waiting"]
		)
		jobs.take_lock(connection.name, "chain-2", "running")
		view = page.get_migrate_state(connection.name)
		self.assertEqual(view["checklist"][0]["status"], "running")
		frappe.cache.delete_value(jobs.lock_key(connection.name))
		failed = {"entity": "Customer", "qbo": 30, "erpnext": 29, "ok": False}
		jobs.store_result(connection.name, "R1", {"check": "R1", "result": "FAIL", "rows": [failed]})
		view = page.get_migrate_state(connection.name)
		self.assertEqual(view["checklist"][0]["status"], "failed")
		# The reason shows, so the step offers Resume (round 1 of phase 11).
		# Phase 13 (final UX pass): plain words and the next step.
		self.assertEqual(
			view["failure"],
			"29 of 30 customer records are in ERPNext. Fix the failed records on the QuickBooks Sync page, then click Resume.",
		)
		self.assertIn(
			'__("You can leave this page. The migration continues.")',
			js_source("public/js/quickbooks_setup/steps_migrate.js"),
		)

	def test_p11_s12_the_result_is_books_match_with_each_check_in_plain_words(self):
		"""P11-S12: at the end, the result says "Books match" or not, each check in plain words,
		with the count of the records in review."""
		connection = self.us_connection()
		connection.db_set({"migration_complete": 1, "cutover_date": "2025-12-31"})
		outcome = {
			"result": "PASS",
			"checks": [
				{"check": "R1", "result": "PASS", "rows": []},
				{"check": "R2 today", "result": "FAIL", "rows": [{"ok": False}, {"ok": True}]},
			],
		}
		jobs.store_result(connection.name, "reconcile", outcome)
		# The check ran on another day than today (round 5 of phase 11).
		run = frappe.qb.DocType("QuickBooks Sync Run")
		frappe.qb.update(run).set(run.creation, "2026-11-02 09:00:00").where(
			(run.connection == connection.name) & (run.step == "reconcile")
		).run()
		connection.reload()
		result = migration.books_result(connection)
		self.assertTrue(result["match"])
		# The day the check ran, not the day the page opens (round 3 of phase 11).
		self.assertEqual(result["checked_on"], "2026-11-02")
		self.assertEqual(result["checks"][0]["label"], "Each list has the same number of records")
		self.assertEqual(
			result["checks"][1],
			{
				"label": "Each account has the same balance today",
				"check": "Each account has the same balance",
				"when": "today",
				"ok": False,
				"differences": 1,
			},
		)
		self.assertEqual(page.get_migrate_state(connection.name)["review_count"], 0)
		# Design of 20 Dec 2026: the screen after the move says it in numbered rows.
		source = js_source("public/js/quickbooks_setup/steps_done.js")
		self.assertIn('__("The books match")', source)
		self.assertIn('__("Open Exceptions")', source)
