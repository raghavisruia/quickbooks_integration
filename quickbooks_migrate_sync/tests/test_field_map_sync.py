"""Phase 9 in two-way sync: the push of an attachment, and the Field Map (P9-S05 to P9-S08).

The recorded `extras` fixture holds the invoice QMS-X01 with the value of legacy custom
field 1, and the upload of a file to it (tests/extras_scenario.py).
"""

from unittest import mock

import frappe

from quickbooks_migrate_sync.engine import attachments, attachments_out, inbound
from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.mappers.outbound import build
from quickbooks_migrate_sync.mappers.outbound.refs import OutboundContext
from quickbooks_migrate_sync.tests.extras_scenario import CUSTOM_VALUE, OUTBOUND_FILE
from quickbooks_migrate_sync.tests.outbound_case import OutboundTestCase
from quickbooks_migrate_sync.tests.replay import load_fixture


def recorded(method: str, path_end: str, part: str = "response") -> dict:
	for interaction in load_fixture("US", "extras")["interactions"]:
		request = interaction["request"]
		if request["method"] == method and request["path"].endswith(path_end):
			return interaction[part]["body"]
	raise AssertionError(f"No recorded {method} {path_end}")


# The ID of QMS-X01 in the recording: each recording makes the invoice again (tests/extras_scenario.py).
X01 = recorded("POST", "/invoice")["Invoice"]["Id"]


class TestFieldMapSync(OutboundTestCase):
	def setUp(self):
		super().setUp()
		for interaction in load_fixture("US", "extras")["interactions"]:
			self.realm.add_interaction(interaction)
		frappe.db.savepoint("qms_p9")
		self.addCleanup(frappe.db.rollback, save_point="qms_p9")

	def synced_invoice(self):
		"""A submitted ERPNext invoice whose record map row points at the recorded QMS-X01."""
		doc = self.submitted(self.sales_doc())
		row = row_of(self.connection.name, doc)
		row.db_set({"qbo_id": X01, "status": "Synced", "pending_operation": None})
		return doc

	def attach(self, doc, content: bytes = OUTBOUND_FILE[2]):
		return frappe.get_doc(
			{
				"doctype": "File",
				"file_name": OUTBOUND_FILE[0],
				"attached_to_doctype": doc.doctype,
				"attached_to_name": doc.name,
				"is_private": 1,
				"content": content,
			}
		).insert(ignore_permissions=True)

	def test_p9_s05_a_file_on_a_synced_document_goes_to_qbo_and_the_switch_stops_it(self):
		"""P9-S05 (D30): in two-way sync a File on a synced invoice queues its push, and the push
		uploads it to the QBO invoice. The switch, one-way mode, and the size limit each stop it.
		The uploaded file does not come back as a second File."""
		doc = self.synced_invoice()
		with mock.patch.object(attachments_out, "enqueue_push") as enqueue:
			file = self.attach(doc)
		enqueue.assert_called_once_with(file.name, self.connection.name)
		self.assertEqual(attachments_out.push_file(file.name, self.connection.name), "Synced")
		upload = next(r for r in self.realm.requests if r.path.endswith("/upload"))
		self.assertIn(f'"value": "{X01}"'.encode(), upload.body)
		self.assertIn(OUTBOUND_FILE[2], upload.body)
		made = recorded("POST", "/upload")["AttachableResponse"][0]["Attachable"]
		row = self.row("Attachable", made["Id"])
		self.assertEqual((row.document_type, row.document_name, row.origin), ("File", file.name, "ERPNext"))
		# The echo: the poll of the attachments finds the row and makes no File.
		self.assertEqual(attachments.import_attachable(self.connection, made), "Synced")
		self.assertEqual(frappe.db.count("File", {"attached_to_name": doc.name}), 1)
		for values in ({"attachments_enabled": 0}, {"mode": "One-way Sync"}):
			self.connection.db_set(values)
			frappe.clear_document_cache("QuickBooks Connection", self.connection.name)
			with mock.patch.object(attachments_out, "enqueue_push") as enqueue:
				pending = self.attach(doc)
			enqueue.assert_not_called()
			# A job queued before the change checks again and sends nothing (round 1 of phase 9).
			self.assertEqual(attachments_out.push_file(pending.name, self.connection.name), "Excluded")
			self.assertFalse(frappe.db.exists("QuickBooks Record Map", {"document_name": pending.name}))
			self.connection.db_set({"attachments_enabled": 1, "mode": "Two-way Sync"})
			frappe.clear_document_cache("QuickBooks Connection", self.connection.name)
		self.connection.db_set("attachment_size_limit_mb", 0)
		big = self.attach(doc, b"QMS-TEST over the limit.\n")
		self.assertEqual(attachments_out.push_file(big.name, self.connection.name), "Excluded")

	def test_p9_s05_a_file_attached_before_the_first_push_goes_after_it(self):
		"""P9-S05 (round 1 of phase 9): a file attached to the document before its first push is
		queued when the push makes the QBO record."""
		doc = self.sales_doc()
		doc.insert()
		file = self.attach(doc)
		doc.submit()
		with mock.patch.object(attachments_out, "enqueue_push") as enqueue:
			self.assertEqual(self.push_doc(doc), "Synced")
		enqueue.assert_called_once_with(file.name, self.connection.name)

	def test_p9_s06_a_legacy_custom_field_comes_in_and_goes_out(self):
		"""P9-S06 (D38): a Field Map row for legacy custom field 1 (both directions) sets the
		mapped ERPNext field from the recorded QMS-X01, and the push sends the field as QBO keeps it."""
		self.field_map("CustomField[DefinitionId=1]", "po_no", "Both", source="Legacy Custom Field")
		record = recorded("GET", f"/invoice/{X01}")["Invoice"]
		doc = self.pull(record)
		self.assertEqual(doc.po_no, CUSTOM_VALUE)
		new = self.sales_doc(po_no=CUSTOM_VALUE)
		new.insert()
		payload = build(OutboundContext.for_doc(self.connection, new), "Invoice", new)
		sent = recorded("POST", "/invoice", "request")
		self.assertEqual(payload["CustomField"], sent["CustomField"])
		self.assertEqual(record["CustomField"], sent["CustomField"])

	def test_p9_s07_a_standard_field_row_changes_its_own_direction_only(self):
		"""P9-S07: an inbound row (PrivateNote to po_no) and an outbound row (remarks to
		CustomerMemo) each change the mapping of their own direction; the other direction keeps
		the default."""
		self.field_map("PrivateNote", "po_no", "Inbound")
		self.field_map("CustomerMemo.value", "remarks", "Outbound")
		record = {**recorded("GET", f"/invoice/{X01}")["Invoice"], "CustomerMemo": {"value": "QMS memo"}}
		doc = self.pull(record)
		self.assertEqual(doc.po_no, record["PrivateNote"])
		self.assertNotEqual(doc.remarks, "QMS memo")
		new = self.sales_doc(remarks="QMS note", po_no="QMS-PO")
		new.insert()
		payload = build(OutboundContext.for_doc(self.connection, new), "Invoice", new)
		self.assertEqual(payload["CustomerMemo"], {"value": "QMS note"})
		# The default outbound mapping of PrivateNote stays: po_no does not go out.
		self.assertEqual(payload["PrivateNote"], "QMS note")
		self.assertNotIn("QMS-PO", frappe.as_json(payload))

	def test_p9_s08_a_custom_field_with_no_field_map_row_shows_once(self):
		"""P9-S08: an ERPNext custom field of Sales Invoice with no Field Map row is on the Review
		page summary as "not synced" once, though many synced invoices have it. A Field Map row
		takes it off the list."""
		from quickbooks_migrate_sync.quickbooks_migrate_sync.page.quickbooks_review.quickbooks_review import (
			get_review,
		)

		frappe.get_doc(
			{
				"doctype": "Custom Field",
				"name": "Sales Invoice-qms_test_region",
				"dt": "Sales Invoice",
				"fieldname": "qms_test_region",
				"label": "QMS Region",
				"fieldtype": "Data",
			}
		).db_insert()
		self.assertGreater(
			frappe.db.count(
				"QuickBooks Record Map",
				{"connection": self.connection.name, "document_type": "Sales Invoice"},
			),
			1,
		)
		listed = [
			f
			for f in get_review(self.connection.name)["unsynced_fields"]
			if f["fieldname"] == "qms_test_region"
		]
		self.assertEqual(
			listed,
			[
				{
					"document_type": "Sales Invoice",
					"fieldname": "qms_test_region",
					"label": "QMS Region",
					"status": "not synced",
				}
			],
		)
		frappe.get_doc(
			{
				"doctype": "QuickBooks Field Map",
				"connection": self.connection.name,
				"qbo_entity": "Invoice",
				"source": "Standard Field",
				"qbo_field_path": "ShipAddr.Line2",
				"field_type": "Text",
				"document_type": "Sales Invoice",
				"fieldname": "qms_test_region",
				"direction": "Outbound",
				"enabled": 1,
			}
		).db_insert()
		names = [f["fieldname"] for f in get_review(self.connection.name)["unsynced_fields"]]
		self.assertNotIn("qms_test_region", names)

	# ------------------------------------------------------------ helpers

	def field_map(self, path: str, fieldname: str, direction: str, source: str = "Standard Field"):
		return frappe.get_doc(
			{
				"doctype": "QuickBooks Field Map",
				"connection": self.connection.name,
				"qbo_entity": "Invoice",
				"source": source,
				"qbo_field_path": path,
				"field_type": "Text",
				"document_type": "Sales Invoice",
				"fieldname": fieldname,
				"direction": direction,
				"enabled": 1,
			}
		).insert(ignore_permissions=True)

	def pull(self, record: dict):
		ctx = MapperContext.for_connection(self.connection)
		status = inbound.process(ctx, "Invoice", record, sync=True)
		row = self.row("Invoice", record["Id"])
		self.assertEqual(status, "Synced", row.reason if row else None)
		return frappe.get_doc(row.document_type, row.document_name)
