"""The defects of the live two-way test of 17 Dec 2026: a cancel over a newer QuickBooks version, a
false edit after a rename, and a number that QuickBooks already has."""

import copy

import frappe

from quickbooks_integration.engine import inbound, review_actions
from quickbooks_integration.engine.outbound import row_of
from quickbooks_integration.engine.record_map import hash_of, material_hash, same_version
from quickbooks_integration.tests.outbound_case import OutboundTestCase


class TestCancelOfANewerVersion(OutboundTestCase):
	def cancelled(self, rule: str, **change):
		self.connection.db_set("conflict_rule", rule)
		doc = self.submitted(self.sales_doc(tax=0))
		self.assertEqual(self.push_doc(doc), "Synced")
		row = row_of(self.connection.name, doc)
		if change:
			self.realm.edit_in_qbo("Invoice", row.qbo_id, **change)
		doc.cancel()
		self.push_doc(doc, "cancel")
		# The row of the QBO record: a kept QBO version has a new ERPNext document.
		return doc, self.row("Invoice", row.qbo_id), self.realm.records[("Invoice", row.qbo_id)]

	def bigger(self) -> dict:
		line = {
			"Id": "1",
			"Amount": 200.0,
			"DetailType": "SalesItemLineDetail",
			"SalesItemLineDetail": {
				"ItemRef": {"value": "2", "name": "Hours"},
				"Qty": 4,
				"UnitPrice": 50,
				"TaxCodeRef": {"value": "NON"},
			},
		}
		return {"Line": [line], "TotalAmt": 200.0}

	def test_quickbooks_wins_keeps_the_change(self):
		doc, row, record = self.cancelled("QuickBooks wins", **self.bigger())
		self.assertEqual(record["TotalAmt"], 200)
		self.assertEqual(row.status, "Synced", row.reason)
		live = frappe.get_doc("Sales Invoice", row.document_name)
		self.assertNotEqual(live.name, doc.name)
		self.assertEqual((live.docstatus, live.grand_total), (1, 200))
		self.assertTrue(
			frappe.db.exists("QuickBooks Review Item", {"record_map": row.name, "category": "Conflict"})
		)

	def test_erpnext_wins_voids_it(self):
		_doc, row, record = self.cancelled("ERPNext wins", **self.bigger())
		self.assertEqual((record["TotalAmt"], row.status), (0, "Synced"))

	def test_a_held_conflict_waits_and_keep_erpnext_voids_it(self):
		doc, row, record = self.cancelled("Hold for manual review", **self.bigger())
		self.assertEqual((record["TotalAmt"], row.status), (200, "Conflict"))
		item = frappe.db.get_value(
			"QuickBooks Review Item", {"record_map": row.name, "category": "Conflict", "status": "Open"}
		)
		review_actions.act(item, review_actions.KEEP_ERPNEXT)
		self.assertEqual(self.push_doc(doc, "cancel"), "Synced")
		self.assertEqual(self.realm.records[("Invoice", row.qbo_id)]["TotalAmt"], 0)

	def test_a_payment_link_is_no_conflict(self):
		_doc, row, record = self.cancelled("QuickBooks wins", Balance=10, FreeFormAddress=False)
		self.assertEqual((record["TotalAmt"], row.status), (0, "Synced"))


class TestFalseEdit(OutboundTestCase):
	def test_a_rename_and_an_empty_field_are_no_edit(self):
		doc = self.submitted(self.sales_doc(tax=0))
		self.assertEqual(self.push_doc(doc), "Synced")
		record = copy.deepcopy(self.qbo_record(doc))
		record.update({"SyncToken": "7", "FreeFormAddress": False, "Balance": 1})
		record["CustomerRef"] = {**record["CustomerRef"], "name": "Cool Cars Renamed"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", record, sync=True), "Skipped")
		doc.reload()
		self.assertEqual(doc.docstatus, 1)

	def test_another_customer_or_amount_is_an_edit(self):
		record = {"CustomerRef": {"value": "3", "name": "A"}, "TotalAmt": 5}
		self.assertEqual(material_hash(record), material_hash({**record, "CustomerRef": {"value": "3"}}))
		self.assertNotEqual(material_hash(record), material_hash({**record, "CustomerRef": {"value": "4"}}))
		self.assertNotEqual(material_hash(record), material_hash({**record, "TotalAmt": 0}))

	def test_a_row_with_the_older_hash_still_matches(self):
		record = {"CustomerRef": {"value": "3", "name": "A"}, "TotalAmt": 5}
		self.assertTrue(same_version(hash_of(dict(sorted(record.items()))), record))
		self.assertTrue(
			same_version(hash_of(dict(sorted(record.items()))), {**record, "FreeFormAddress": False})
		)
		self.assertFalse(same_version(None, record))


class TestUsedNumber(OutboundTestCase):
	def test_a_used_number_gets_a_suffix(self):
		doc = self.submitted(self.sales_doc(tax=0))
		self.realm.used_numbers = {doc.name[:21]}
		self.assertEqual(self.push_doc(doc), "Synced", row_of(self.connection.name, doc).reason)
		record = self.qbo_record(doc)
		self.assertTrue(record["DocNumber"].endswith("-2"), record["DocNumber"])
		self.assertLessEqual(len(record["DocNumber"]), 21)
		self.assertIn(doc.name, record["PrivateNote"])
		self.assertEqual(
			frappe.db.get_value("Sales Invoice", doc.name, "qbo_doc_number"), record["DocNumber"]
		)
