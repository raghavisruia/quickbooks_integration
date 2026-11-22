"""The Migrate step of the wizard: P3-S08 (match results), P3-S11 (stored R1), P1-S13 (permissions)."""

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.migrate import jobs, steps
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.tests.utils import READER_USER, ReplayTestCase, ensure_user, make_connection


class TestMigrateStep(ReplayTestCase):
	def test_p3_s08_accept_needs_a_stored_match_result(self):
		"""P3-S08: the page accepts only pairs of a stored match result."""
		connection = make_connection("9800000000000051", company_path="Existing Company")
		with self.assertRaises(frappe.ValidationError):
			steps.accept_matches(connection, [{"entity": "Customer", "qbo_id": "1"}])
		jobs.store_result(connection.name, "match", {"pairs": []})
		state = steps.migrate_state(connection)
		self.assertTrue(state["needs_match"])
		self.assertEqual(state["pairs"], [])
		with self.assertRaises(frappe.ValidationError):
			steps.accept_matches(connection, [{"entity": "Customer", "qbo_id": "1"}])

	def test_p3_s11_the_step_shows_the_last_stored_r1_result(self):
		"""P3-S11: the masters job stores check R1, and the step shows the latest result."""
		connection = make_connection("9800000000000052")
		self.assertIsNone(steps.migrate_state(connection)["r1"])
		jobs.store_result(connection.name, "R1", {"check": "R1", "result": "PASS", "rows": []})
		self.assertEqual(steps.migrate_state(connection)["r1"]["result"], "PASS")
		self.assertFalse(steps.migrate_state(connection)["needs_match"])

	def test_p3_s09_masters_need_the_earlier_steps(self):
		"""P3-S09: the masters step refuses to start before the Company and Readiness steps."""
		connection = make_connection("9800000000000053")
		with self.assertRaises(frappe.ValidationError):
			steps.queue_masters(connection)

	def test_p1_s13_reader_can_read_the_migrate_state_and_cannot_start_it(self):
		"""P1-S13: a reader sees the Migrate step and cannot start a job."""
		connection = make_connection("9800000000000054")
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			# Phase 11: the Move data step gives a checklist, and one method starts the chain.
			self.assertIn("checklist", page.get_migrate_state(connection.name))
			for call in (
				lambda: page.start_migration(connection.name),
				lambda: page.run_readiness(connection.name),
				lambda: page.find_matches(connection.name),
				lambda: page.accept_matches(connection.name, "[]"),
			):
				with self.assertRaises(frappe.PermissionError):
					call()

	def test_p3_s02_a_quickbooks_manager_can_run_the_masters(self):
		"""P3-S02: the job writes masters as a system action, so a QuickBooks Manager without the
		Selling or Stock roles can run it. The endpoint checks the write permission first."""
		from quickbooks_integration.engine.mapper import MapperContext
		from quickbooks_integration.engine.registry import registry
		from quickbooks_integration.migrate.masters import run_entity

		connection = make_connection("9800000000000055")
		ensure_user("qms-only-manager@example.com", ["QuickBooks Manager"])
		record = {
			"Id": "QMS-PERM",
			"SyncToken": "0",
			"DisplayName": "QMS-TEST Manager Made",
			"CurrencyRef": {"value": "USD"},
		}
		with set_user("qms-only-manager@example.com"):
			run = run_entity(MapperContext.for_connection(connection), registry.get("Customer"), [record])
		self.assertEqual((run.records_created, run.records_failed), (1, 0))

	def test_p3_s10_the_step_says_when_the_masters_job_runs(self):
		"""P3-S10 (Migrate step defect): the state says whether a masters job is queued or running,
		so the page shows that the job runs and keeps reading its progress."""
		connection = make_connection("9800000000000056")
		self.assertIs(steps.migrate_state(connection)["job_running"], False)
		self.assertIs(jobs.masters_job_running(connection.name), False)
