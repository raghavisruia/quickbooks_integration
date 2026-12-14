"""API log cleanup and the log settings of each connection. Supports P1-S08 (the log) and the daily cleanup job."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from quickbooks_integration.api.log import cleanup_old_logs, log_enabled
from quickbooks_integration.tasks import daily_log_cleanup
from quickbooks_integration.tests.utils import make_connection


class TestLogCleanup(IntegrationTestCase):
	def make_log(self, days_old: int, connection: str | None = None) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "QuickBooks API Log",
				"connection": connection,
				"method": "GET",
				"endpoint": "test",
				"http_status": 200,
				"status": "Success",
			}
		).insert(ignore_permissions=True)
		doc.db_set("creation", add_days(now_datetime(), -days_old), update_modified=False)
		return doc.name

	def test_cleanup_deletes_only_rows_older_than_the_retention_days(self):
		"""The daily job deletes API Log rows older than the retention days and keeps the newer ones.
		A row with no connection uses the default of 30 days."""
		old = self.make_log(45)
		fresh = self.make_log(2)
		deleted = cleanup_old_logs()
		self.assertGreaterEqual(deleted, 1)
		self.assertFalse(frappe.db.exists("QuickBooks API Log", old))
		self.assertTrue(frappe.db.exists("QuickBooks API Log", fresh))
		daily_log_cleanup()
		self.assertTrue(frappe.db.exists("QuickBooks API Log", fresh))

	def test_each_connection_keeps_its_rows_for_its_own_retention_days(self):
		"""The retention days are a field of each connection: 5 days deletes a row of 10 days, and
		60 days keeps a row of 45 days."""
		short = make_connection("9800000000001401")
		long = make_connection("9800000000001402")
		frappe.db.set_value("QuickBooks Connection", short.name, "log_retention_days", 5)
		frappe.db.set_value("QuickBooks Connection", long.name, "log_retention_days", 60)
		gone = self.make_log(10, short.name)
		kept = self.make_log(45, long.name)
		cleanup_old_logs()
		self.assertFalse(frappe.db.exists("QuickBooks API Log", gone))
		self.assertTrue(frappe.db.exists("QuickBooks API Log", kept))

	def test_the_log_switch_is_per_connection(self):
		"""A connection with the API log off writes no row for a call that works."""
		connection = make_connection("9800000000001403")
		self.assertTrue(log_enabled(connection.name))
		frappe.db.set_value("QuickBooks Connection", connection.name, "enable_api_log", 0)
		frappe.clear_document_cache("QuickBooks Connection", connection.name)
		self.assertFalse(log_enabled(connection.name))
		self.assertTrue(log_enabled(None))

	def test_a_connection_refuses_zero_retention_and_zero_budget(self):
		"""A connection with 0 retention days or a budget of 0 gets the defaults."""
		connection = make_connection("9800000000001404")
		connection.log_retention_days = 0
		connection.monthly_call_budget = 0
		connection.save()
		self.assertEqual((connection.log_retention_days, connection.monthly_call_budget), (30, 400000))
		self.assertFalse(frappe.db.exists("DocType", "QuickBooks Settings"))
