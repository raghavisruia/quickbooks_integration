"""The reconciliation after a migration checks the data that the migration read. It does not read
QuickBooks a second time (browser test of 30 Dec 2026: 26 reads for 13 adjustments)."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.migrate import opening_jobs

CONNECTION = "QBC-RECONCILE-DATA"


class TestReconcileData(IntegrationTestCase):
	def test_the_reconcile_job_uses_the_migration_data(self):
		key = opening_jobs.opening_data_key(CONNECTION)
		data = {"read_at": "2026-12-30 01:00:00", "opening_date": "2026-01-01"}
		frappe.cache.set_value(key, data)
		self.addCleanup(frappe.cache.delete_value, key)
		with mock.patch("quickbooks_integration.reconcile.run.run") as reconcile:
			opening_jobs.reconcile_job(CONNECTION)
		self.assertEqual(reconcile.call_args.kwargs["data"], data)
		self.assertIsNone(frappe.cache.get_value(key), "the job deletes the data after the check")
