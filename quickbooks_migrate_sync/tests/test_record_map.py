"""Record map uniqueness. Supports P1-S10 (unique indexes carry the uniqueness rules)."""

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_migrate_sync.tests.utils import make_connection

DUPLICATE = (frappe.DuplicateEntryError, frappe.UniqueValidationError)


class TestRecordMap(IntegrationTestCase):
	def customer(self, name: str) -> str:
		return frappe.get_doc({"doctype": "Customer", "customer_name": name}).insert().name

	def row(self, connection, **values):
		doc = {
			"doctype": "QuickBooks Record Map",
			"connection": connection.name,
			"qbo_entity": "Customer",
			**values,
		}
		return frappe.get_doc(doc).insert()

	def test_p1_s10_two_outbound_rows_without_qbo_id_do_not_collide(self):
		"""P1-S10: an empty QuickBooks ID is NULL, so two queued ERPNext rows can exist for one entity."""
		connection = make_connection("9400000000000001")
		a, b = self.customer("QMS-TEST-Customer-A"), self.customer("QMS-TEST-Customer-B")
		first = self.row(connection, qbo_id="", document_type="Customer", document_name=a, origin="ERPNext")
		second = self.row(connection, qbo_id="", document_type="Customer", document_name=b, origin="ERPNext")
		self.assertIsNone(first.qbo_id)
		self.assertNotEqual(first.name, second.name)
		with self.assertRaises(DUPLICATE):
			self.row(connection, qbo_id="", document_type="Customer", document_name=a, origin="ERPNext")

	def test_p1_s10_same_qbo_id_twice_is_refused(self):
		"""P1-S10: one QuickBooks record maps to one row for a connection."""
		connection = make_connection("9400000000000002")
		self.row(connection, qbo_id="55")
		with self.assertRaises(DUPLICATE):
			self.row(connection, qbo_id="55")
		with self.assertRaises(frappe.ValidationError):
			self.row(connection, qbo_id="")
