"""Phase 11: the states of the Move data step when the chain stops, resumes, or moves on (P11-S10,
P11-S11; rounds 1 and 2 of the phase 11 review)."""

from unittest import mock

import frappe
from frappe.utils import add_to_date, now_datetime

from quickbooks_integration.migrate import jobs
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import migration
from quickbooks_integration.tests.test_phase11_setup import Phase11TestCase

REPORT = '[{"key": "x", "severity": "info", "title": "x"}]'


def sync_run(connection: str, step: str, status: str, error: str | None = None, created: int = 0):
	frappe.get_doc(
		{
			"doctype": "QuickBooks Sync Run",
			"connection": connection,
			"run_type": "Migration Step",
			"step": step,
			"status": status,
			"error": error,
			"records_created": created,
			"started_at": now_datetime(),
		}
	).insert(ignore_permissions=True)


def statuses(view: dict) -> dict:
	return {row["key"]: row["status"] for row in view["checklist"]}


class TestPhase11Migrate(Phase11TestCase):
	def test_p11_s10_resume_after_an_r1_fail_starts_the_masters_again(self):
		"""P11-S10: a stored R1 FAIL stops the chain with its reason; Resume starts the masters."""
		connection = self.us_connection()
		connection.db_set("readiness_report", REPORT)
		failed = {"entity": "Item", "qbo": 12, "erpnext": 11, "ok": False}
		jobs.store_result(connection.name, "R1", {"check": "R1", "result": "FAIL", "rows": [failed]})
		sync_run(connection.name, "masters:Item", "Completed")
		view = page.get_migrate_state(connection.name)
		self.assertEqual(
			view["failure"],
			"11 of 12 item records are in ERPNext. Fix the failed records on the QuickBooks Sync page, then click Resume.",
		)
		self.assertEqual(statuses(view)["masters"], "failed")
		with mock.patch(
			"quickbooks_integration.migrate.steps.queue_masters", return_value={"queued": True}
		) as masters:
			self.assertEqual(migration.start_migration(connection)["from"], "masters")
		masters.assert_called_once_with(connection, then_opening=True)

	def test_p11_s10_a_fail_of_r1_at_the_end_of_the_chain_frees_the_lock(self):
		"""P11-S10: after an R1 FAIL the chain does not queue the opening, and the lock is freed after
		the commit, so Resume can take it."""
		connection = self.us_connection()
		jobs.take_lock(connection.name, "chain-3", "running")
		with (
			mock.patch("quickbooks_integration.migrate.opening_jobs.frappe.enqueue") as enqueue,
			mock.patch.object(jobs, "release_after_commit") as release,
		):
			jobs.after_masters(connection, {"result": "FAIL"}, None, "chain-3", True)
		enqueue.assert_not_called()
		release.assert_called_once_with(connection.name, None)

	def test_p11_s11_a_failed_masters_job_shows_its_reason_and_resume(self):
		"""Round 2 blocker 2: a failed customers, suppliers, and items job gives its error as the
		reason, so the step offers Resume."""
		connection = self.us_connection()
		sync_run(connection.name, "masters:Customer", "Failed", "QuickBooks did not answer.")
		view = page.get_migrate_state(connection.name)
		self.assertEqual(statuses(view)["masters"], "failed")
		self.assertIn("QuickBooks did not answer.", view["failure"])

	def test_p11_s11_the_tax_load_does_not_count_as_a_started_migration(self):
		"""The Map taxes step makes masters runs for accounts and tax codes. A new setup then shows
		Start migration, not "The migration stopped" (video run of 22 Nov 2026)."""
		connection = self.us_connection()
		for entity in ("Account", "TaxAgency", "TaxRate", "TaxCode"):
			sync_run(connection.name, f"masters:{entity}", "Completed")
		self.assertFalse(migration.started(connection.name))
		self.assertIsNone(page.get_migrate_state(connection.name).get("failure"))
		jobs.store_result(connection.name, migration.CHAIN_START, {})
		self.assertTrue(migration.started(connection.name))

	def test_p11_s10_a_full_cache_clear_keeps_the_lock_of_a_running_chain(self):
		"""A full frappe.clear_cache() in a job (ERPNext calls it when the migration makes an Accounting
		Dimension) kept no lock, so the chain stopped at its next hand-off with no error (video run of
		22 Nov 2026). The hook persistent_cache_keys keeps the lock and the shared job data."""
		from quickbooks_integration.engine.sync_lock import release_sync_lock, take_sync_lock
		from quickbooks_integration.migrate.opening_jobs import refresh_lock

		connection = self.us_connection()
		jobs.take_lock(connection.name, "chain-p11-clear", "busy")
		frappe.cache.set_value(f"qbo_opening_data:{connection.name}", {"read_at": "x"})
		token = take_sync_lock(connection.name)
		try:
			frappe.clear_cache()
			self.assertEqual(
				frappe.cache.get_value(jobs.lock_key(connection.name), use_local_cache=False),
				"chain-p11-clear",
			)
			self.assertTrue(refresh_lock(connection.name, "chain-p11-clear"))
			self.assertEqual(
				frappe.cache.get_value(f"qbo_opening_data:{connection.name}", use_local_cache=False),
				{"read_at": "x"},
			)
			self.assertIsNone(take_sync_lock(connection.name), "the sync lock survives the clear")
		finally:
			frappe.cache.delete_value([jobs.lock_key(connection.name), f"qbo_opening_data:{connection.name}"])
			release_sync_lock(connection.name, token)

	def test_p11_s11_an_old_failure_does_not_show_while_the_chain_runs_again(self):
		"""Round 2 issue 3: during a resumed run, the old failure does not show, and the part that
		runs is "running", not "failed"."""
		connection = self.us_connection()
		jobs.store_result(connection.name, "R1", {"check": "R1", "result": "PASS", "rows": []})
		sync_run(connection.name, "masters:Customer", "Completed")
		sync_run(connection.name, "opening:ledger", "Failed", "The ledger stopped.")
		self.assertTrue(page.get_migrate_state(connection.name)["failure"])
		jobs.take_lock(connection.name, "chain-4", "running")
		view = page.get_migrate_state(connection.name)
		self.assertIsNone(view["failure"])
		self.assertEqual(
			statuses(view),
			{"masters": "done", "opening": "running", "history": "skipped", "reconcile": "waiting"},
		)

	def test_p11_s11_older_transactions_run_after_the_opening_balances_are_done(self):
		"""Round 2 issue 4: when each opening balance step ended, "Opening balances" is done and
		"Older transactions" is the running row."""
		from quickbooks_integration.migrate.opening import STEP_NAMES

		connection = self.us_connection()
		connection.db_set("history_start_date", "2025-01-01")
		jobs.store_result(connection.name, "R1", {"check": "R1", "result": "PASS", "rows": []})
		for step in STEP_NAMES[: STEP_NAMES.index("history")]:
			sync_run(connection.name, f"opening:{step}", "Completed", created=2)
		sync_run(connection.name, "opening:history", "Running", created=1)
		jobs.take_lock(connection.name, "chain-5", "running")
		view = page.get_migrate_state(connection.name)
		self.assertEqual(
			statuses(view),
			{"masters": "done", "opening": "done", "history": "running", "reconcile": "waiting"},
		)
		opening = next(r for r in view["checklist"] if r["key"] == "opening")
		self.assertEqual(opening["records"], 2 * STEP_NAMES.index("history"))

	def test_p11_s11_a_chain_with_no_job_and_no_end_offers_resume(self):
		"""Round 2 issue 5: a worker that died leaves open runs and no failure. With no job, the
		step gives a reason, so Resume shows."""
		connection = self.us_connection()
		sync_run(connection.name, "masters:Customer", "Running")
		view = page.get_migrate_state(connection.name)
		self.assertEqual(view["failure"], "The migration stopped before it ended.")
		self.assertEqual(statuses(view)["masters"], "failed")

	def test_p11_s08_two_opens_at_once_queue_one_check(self):
		"""Round 2 nit 9: the readiness flag is taken in one step, so a second queue does nothing."""
		connection = self.us_connection()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			self.assertTrue(migration.queue_readiness(connection)["queued"])
			self.assertFalse(migration.queue_readiness(connection)["queued"])
		self.assertEqual(enqueue.call_count, 1)

	def chain_start(self, connection):
		"""Start a chain with the queue functions stubbed."""
		with (
			mock.patch("quickbooks_integration.migrate.steps.queue_masters", return_value={"queued": True}),
			mock.patch(
				"quickbooks_integration.migrate.opening_jobs.queue_opening", return_value={"queued": True}
			),
		):
			migration.start_migration(connection)

	def age_runs(self, connection_name: str):
		"""Move the runs of the connection one minute back, so later writes are newer."""
		run = frappe.qb.DocType("QuickBooks Sync Run")
		earlier = add_to_date(now_datetime(), minutes=-1)
		frappe.qb.update(run).set(run.creation, earlier).set(run.modified, earlier).where(
			run.connection == connection_name
		).run()

	def test_p11_s10_a_failure_from_before_the_resume_does_not_come_back(self):
		"""Round 3 issue 2: after Resume, a failure from before the new chain does not show again;
		a failure after it does. A chain that stops with no new failure gives the plain reason."""
		connection = self.us_connection()
		connection.db_set("readiness_report", REPORT)
		sync_run(connection.name, "masters:Customer", "Completed")
		sync_run(connection.name, "opening:ledger", "Failed", "The ledger stopped.")
		self.assertEqual(page.get_migrate_state(connection.name)["failure"], "The ledger stopped.")
		self.age_runs(connection.name)
		self.chain_start(connection)
		self.assertEqual(
			page.get_migrate_state(connection.name)["failure"], "The migration stopped before it ended."
		)
		sync_run(connection.name, "opening:bills", "Failed", "The bills stopped.")
		self.assertEqual(page.get_migrate_state(connection.name)["failure"], "The bills stopped.")

	def test_p11_s10_a_reused_run_that_fails_after_the_resume_gives_its_reason(self):
		"""Round 4 issue 1: a resumed chain reuses an open run of a dead worker; when it fails, its
		reason shows, though its creation is older than the start of the chain."""
		connection = self.us_connection()
		connection.db_set("readiness_report", REPORT)
		sync_run(connection.name, "masters:Customer", "Running")
		self.age_runs(connection.name)
		self.chain_start(connection)
		# The real failure path: fail_runs marks the open run Failed (round 5 of phase 11).
		with mock.patch.object(frappe, "log_error"):
			jobs.fail_runs(
				connection.name, "masters", frappe.ValidationError("QuickBooks refused the token.")
			)
		self.assertEqual(page.get_migrate_state(connection.name)["failure"], "QuickBooks refused the token.")

	def test_p11_s11_a_masters_job_that_fails_before_its_first_run_gives_its_reason(self):
		"""Round 4 blocker: a read that fails before the first entity stores the step "masters"; the
		step counts as started and shows the error."""
		connection = self.us_connection()
		sync_run(connection.name, "masters", "Failed", "QuickBooks did not answer.")
		view = page.get_migrate_state(connection.name)
		self.assertTrue(view["started"])
		self.assertEqual(view["failure"], "QuickBooks did not answer.")

	def test_p11_s11_a_completed_run_of_an_older_chain_does_not_mark_the_row_done(self):
		"""Round 4 issue 2: the newest run of each step decides; an older Completed ledger run does not
		make "Opening balances" done when the newer ledger run failed."""
		connection = self.us_connection()
		jobs.store_result(connection.name, "R1", {"check": "R1", "result": "PASS", "rows": []})
		sync_run(connection.name, "masters:Customer", "Completed")
		for step in ("ledger", "invoices", "bills", "parties", "stock", "extras"):
			sync_run(connection.name, f"opening:{step}", "Completed")
		self.age_runs(connection.name)
		sync_run(connection.name, "opening:ledger", "Failed", "The ledger stopped.")
		self.assertEqual(statuses(page.get_migrate_state(connection.name))["opening"], "failed")

	def test_p11_s11_a_failed_extras_step_gives_its_reason(self):
		"""Round 3 issue 3: the last step (budgets, recurring templates, attachments) gives its own
		error, also to the wizard state, and the tax load does not count as a running migration."""
		connection = self.us_connection()
		sync_run(connection.name, "masters:Customer", "Completed")
		sync_run(connection.name, "opening:extras", "Failed", "The budget did not save.")
		self.assertEqual(jobs.last_failure(connection.name), "The budget did not save.")
		jobs.take_lock(connection.name, "tax", "running")
		view = page.get_migrate_state(connection.name)
		self.assertFalse(view["job_running"])
		self.assertTrue(view["tax_loading"])
		self.assertEqual(view["failure"], "The budget did not save.")

	def test_p11_s08_a_failed_request_frees_the_readiness_flag(self):
		"""Round 3 issue 4: the flag is freed when the request that took it rolls back."""
		connection = self.us_connection()
		with mock.patch.object(frappe, "enqueue"):
			self.assertTrue(page.open_migrate(connection.name)["queued"])
		self.assertTrue(migration.readiness_queued(connection.name))
		frappe.db.after_rollback.run()
		self.assertFalse(migration.readiness_queued(connection.name))

	def test_p11_s11_a_fault_in_the_code_reads_as_a_plain_sentence(self):
		"""Final UX pass of phase 13: a Python fault shows no class name or code text; an app message
		keeps its sentence; a failure before the last finished check of the books does not show."""
		self.assertEqual(
			migration.plain_error("ValidationError: Select a start date."), "Select a start date."
		)
		self.assertNotIn("NameError", migration.plain_error("NameError: name 'x' is not defined"))
		connection = self.us_connection()
		sync_run(connection.name, "opening:ledger", "Failed", "NameError: name 'x' is not defined")
		self.age_runs(connection.name)
		jobs.store_result(connection.name, "reconcile", {"result": "PASS", "checks": []})
		connection.db_set("migration_complete", 1)
		self.assertIsNone(page.get_migrate_state(connection.name)["failure"])

	def test_p11_s11_a_message_error_keeps_its_sentence(self):
		"""Rounds 2 and 3 of phase 13: fail_runs stores the sentence of a message error (also of a
		subclass, for example a missing fiscal year) and marks a fault in the code; the page shows a
		plain sentence for a fault, and never an OS path or a class name."""
		from erpnext.accounts.utils import FiscalYearError

		from quickbooks_integration.api.client import QuickBooksAuthError
		from quickbooks_integration.api.transport import TransportError
		from quickbooks_integration.setup import wizard

		connection = self.us_connection()
		fault = "A job stopped because of a fault in the app. The Error Log has the details."
		cases = [
			(FiscalYearError("No fiscal year covers 2019-01-01."), "No fiscal year covers 2019-01-01."),
			(
				frappe.ValidationError("Account: X can only change through stock."),
				"Account: X can only change through stock.",
			),
			(KeyError("x"), fault),
			(PermissionError(13, "Permission denied", "/home/frappe/x"), fault),
			(frappe.DoesNotExistError(), fault),
			(
				QuickBooksAuthError("QuickBooks refused the credentials."),
				"QuickBooks refused the credentials.",
			),
			(frappe.PermissionError("You cannot change this company."), "You cannot change this company."),
		]
		for error, shown in cases:
			with mock.patch.object(frappe, "log_error"):
				jobs.fail_runs(connection.name, "opening", error)
			self.assertEqual(page.get_migrate_state(connection.name)["failure"], shown, repr(error))
		# A job does not run a call again: the text asks the user to try again (round 4).
		network = TransportError("timeout", "HTTPSConnectionPool(host=x): Read timed out.")
		self.assertEqual(jobs.error_text(network), "QuickBooks did not complete the request. Try again.")
		self.assertEqual(
			migration.plain_error("QuickBooksReportBasisError: Set the report basis to Accrual."),
			"Set the report basis to Accrual.",
		)
		# The Map taxes step shows a fault of the tax load in plain words too.
		with mock.patch.object(frappe, "log_error"):
			jobs.fail_runs(connection.name, "tax", KeyError("x"))
		self.assertEqual(wizard.setup_state(connection.name)["tax_failure"], fault)
		self.assertEqual(migration.plain_error("ValidationError: Select a date."), "Select a date.")
		self.assertEqual(migration.plain_error("PermissionError: "), fault)
		self.assertEqual(
			migration.plain_error("Error: Value missing for Item."), "Error: Value missing for Item."
		)
		self.assertEqual(migration.plain_error("NameError: name 'x' is not defined"), fault)
