"""A deleted document of the app (OI-23): its row says so, and the move posts the record again."""

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.engine import record_map
from quickbooks_integration.migrate.opening_invoices import opening_done
from quickbooks_integration.tests.utils import make_connection

MAP = "QuickBooks Record Map"


class TestRecordDeleted(IntegrationTestCase):
	def setUp(self):
		frappe.db.savepoint("qms_deleted")
		self.addCleanup(frappe.db.rollback, save_point="qms_deleted")
		self.connection = make_connection("9800000000023001")

	def customer(self, name):
		return frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				"territory": frappe.db.get_value("Territory", {"is_group": 0}),
			}
		).insert(ignore_permissions=True)

	def row(self, qbo_id, doc, second=None, status="Synced"):
		return frappe.get_doc(
			{
				"doctype": MAP,
				"connection": self.connection.name,
				"qbo_entity": "Customer",
				"qbo_id": qbo_id,
				"status": status,
				"qbo_sync_token": "3",
				"document_type": doc.doctype,
				"document_name": doc.name,
				"second_document_type": second.doctype if second else None,
				"second_document_name": second.name if second else None,
			}
		).insert(ignore_permissions=True)

	def test_a_deleted_document_marks_its_row(self):
		customer = self.customer("QMS Deleted One")
		row = self.row("D1", customer)
		self.assertTrue(record_map.posted(row))
		frappe.delete_doc("Customer", customer.name, ignore_permissions=True)
		row.reload()
		self.assertEqual(
			(row.status, row.retryable, row.document_name, row.qbo_sync_token or ""), ("Failed", 0, None, "")
		)
		self.assertIn(customer.name, row.reason)
		self.assertFalse(record_map.posted(row))

	def test_a_deleted_second_document_loses_only_its_link(self):
		first, second = self.customer("QMS Deleted First"), self.customer("QMS Deleted Second")
		row = self.row("D2", first, second)
		frappe.delete_doc("Customer", second.name, ignore_permissions=True)
		row.reload()
		self.assertEqual(
			(row.status, row.document_name, row.second_document_name), ("Synced", first.name, None)
		)

	def test_the_opening_step_posts_a_synced_row_with_no_document(self):
		customer = self.customer("QMS Deleted Opening")
		row = self.row("D3", customer)
		self.assertTrue(opening_done(row))
		# The Apex case: the document went with no hook (a delete in SQL, or before this fix).
		frappe.db.delete("Customer", {"name": customer.name})
		self.assertFalse(opening_done(row))
		self.assertTrue(opening_done(frappe._dict(status="In Review")))
		self.assertFalse(opening_done(None))
