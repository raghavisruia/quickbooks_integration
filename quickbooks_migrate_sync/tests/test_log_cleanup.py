"""API log cleanup and settings validation. Supports P1-S08 (the log) and the daily cleanup job."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from quickbooks_migrate_sync.api.log import cleanup_old_logs
from quickbooks_migrate_sync.tasks import daily_log_cleanup


class TestLogCleanup(IntegrationTestCase):
	def make_log(self, days_old: int) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "QuickBooks API Log",
				"method": "GET",
				"endpoint": "test",
				"http_status": 200,
				"status": "Success",
			}
		).insert(ignore_permissions=True)
		doc.db_set("creation", add_days(now_datetime(), -days_old), update_modified=False)
		return doc.name

	def test_cleanup_deletes_only_rows_older_than_the_retention_days(self):
		"""The daily job deletes API Log rows older than the retention days and keeps the newer ones."""
		old = self.make_log(45)
		fresh = self.make_log(2)
		with self.change_settings("QuickBooks Settings", {"log_retention_days": 30}):
			deleted = cleanup_old_logs()
		self.assertGreaterEqual(deleted, 1)
		self.assertFalse(frappe.db.exists("QuickBooks API Log", old))
		self.assertTrue(frappe.db.exists("QuickBooks API Log", fresh))
		daily_log_cleanup()
		self.assertTrue(frappe.db.exists("QuickBooks API Log", fresh))

	def test_settings_refuse_zero_retention_and_zero_budget(self):
		"""QuickBooks Settings refuses a retention under one day and a budget under one call."""
		settings = frappe.get_doc("QuickBooks Settings")
		settings.log_retention_days = 0
		with self.assertRaises(frappe.ValidationError):
			settings.save()
		settings.reload()
		settings.default_call_budget = 0
		with self.assertRaises(frappe.ValidationError):
			settings.save()
