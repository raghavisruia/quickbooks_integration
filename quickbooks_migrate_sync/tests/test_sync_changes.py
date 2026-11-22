"""One-way sync, phase 6 review rounds 1 and 2: deletes that fail, held edits, voids under the hold
rule, opening records, payments of synced invoices, and deleted records on retry. The tests use the
recorded changes of tests/test_sync.py and change copies of them; the docstrings say how."""

import copy

import frappe

from quickbooks_migrate_sync.engine import inbound
from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.tests.test_sync import SyncTestCase


class TestSyncReview(SyncTestCase):
	"""Phase 6 review round 1: deletes that fail, held edits, and voids under the hold rule."""

	def posted_edit(self):
		edited = self.change("Invoice", "166")
		self.assertEqual(
			inbound.process(self.ctx, "Invoice", self.first_version(edited), sync=True), "Synced"
		)
		return edited, self.document("Invoice", "166").name

	def hold(self):
		self.connection.db_set("edit_rule", "Hold all edits for review")
		self.ctx = MapperContext.for_connection(frappe.get_doc("QuickBooks Connection", self.connection.name))

	def test_a_delete_that_fails_keeps_the_document_and_the_batch_goes_on(self):
		"""Round 1 B1: an error in the cancel of a delete fails that row only; it keeps its document."""
		from unittest import mock

		_edited, old = self.posted_edit()
		with mock.patch(
			# The delete lives in engine/inbound_delete.py since the split of phase 10.
			"quickbooks_migrate_sync.engine.inbound_delete.cancel_documents",
			side_effect=frappe.ValidationError("negative stock"),
		):
			self.assertEqual(inbound.delete(self.ctx, "Invoice", "166"), "Failed")
		row = self.row("Invoice", "166")
		self.assertEqual((row.status, row.document_name), ("Failed", old))
		self.assertIn("negative stock", row.reason)

	def test_ignore_of_a_held_edit_keeps_the_document_and_posts_no_second_one(self):
		"""Round 1 B2: "Ignore with a reason" on a held edit keeps the document Synced with the new
		version, so a later read of the same version posts nothing."""
		from quickbooks_migrate_sync.engine import review_actions

		edited, old = self.posted_edit()
		self.hold()
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "166", "status": "Open"}
		)
		review_actions.act(item.name, review_actions.IGNORE, reason="Keep the ERPNext version")
		self.assertEqual(
			(self.row("Invoice", "166").status, self.row("Invoice", "166").document_name), ("Synced", old)
		)
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "Skipped")
		self.assertEqual(
			frappe.db.count(
				"Sales Invoice", {"qbo_connection": self.connection.name, "qbo_id": "166", "docstatus": 1}
			),
			1,
		)

	def test_try_again_applies_a_held_edit(self):
		"""Round 1 I1: "Try again" applies a held edit: the document is cancelled and amended."""
		from quickbooks_migrate_sync.engine import review_actions

		edited, old = self.posted_edit()
		self.hold()
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "In Review")
		self.transport.add(
			"GET",
			f"v3/company/{self.connection.realm_id}/invoice/166",
			200,
			{"Invoice": edited},
			query={"minorversion": "75"},
		)
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "166", "status": "Open"}
		)
		review_actions.act(item.name, review_actions.TRY_AGAIN)
		self.assertEqual(self.document("Invoice", "166").amended_from, old)
		self.assertEqual(frappe.db.get_value("QuickBooks Review Item", item.name, "status"), "Resolved")

	def test_a_void_cancels_also_under_the_hold_rule(self):
		"""Round 1 nit 4 (D24): a void cancels the document also with "Hold all edits for review"."""
		edited, old = self.posted_edit()
		self.hold()
		voided = {**edited, "SyncToken": "9", "PrivateNote": "Voided - x", "TotalAmt": 0}
		self.assertEqual(inbound.process(self.ctx, "Invoice", voided, sync=True), "Excluded")
		self.assertEqual(frappe.db.get_value("Sales Invoice", old, "docstatus"), 2)


class TestSyncRound2(SyncTestCase):
	"""Phase 6 review round 2: opening records, payments of synced invoices, future-dated records,
	the lock, deleted records on retry, and the review actions on opening items."""

	def opening_invoice(self) -> dict:
		"""A recorded invoice that was open on the opening date (an opening invoice of the class)."""
		row = frappe.get_all(
			"QuickBooks Record Map",
			filters={
				"connection": self.connection.name,
				"qbo_entity": "Invoice",
				"reason": "Opening invoice.",
			},
			fields=["qbo_id"],
			limit=1,
		)[0]
		return copy.deepcopy(next(r for r in self.data["invoices"] if r["Id"] == row.qbo_id))

	def test_a_payment_of_an_opening_invoice_only_takes_the_new_version(self):
		"""Round 2 B1: a payment changes the token and the balance of an opening invoice. The sync keeps
		the opening invoice and takes the new version; it posts nothing."""
		record = self.opening_invoice()
		before = self.document("Invoice", record["Id"]).name
		paid = {**record, "SyncToken": str(int(record["SyncToken"]) + 1), "Balance": 0}
		paid["LinkedTxn"] = [{"TxnId": "QMS-PAY", "TxnType": "Payment"}]
		self.assertEqual(inbound.process(self.ctx, "Invoice", paid, sync=True), "Skipped")
		row = self.row("Invoice", record["Id"])
		self.assertEqual((row.document_name, row.qbo_sync_token), (before, paid["SyncToken"]))

	def test_a_change_of_an_opening_record_and_a_new_old_record_go_to_review(self):
		"""Round 2 B1: a real change of an opening invoice goes to review; a record dated before the
		opening date with no row is Excluded. Neither posts a document."""
		record = self.opening_invoice()
		changed = {**record, "SyncToken": "77", "PrivateNote": "changed in QBO"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", changed, sync=True), "In Review")
		old = {**record, "Id": "QMS-OLD", "DocNumber": "QMS-OLD"}
		# Round 3 I4: a new record before the opening date goes to review with its amounts.
		self.assertEqual(inbound.process(self.ctx, "Invoice", old, sync=True), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "QMS-OLD"}
		)
		self.assertTrue(frappe.parse_json(item.detail).get("accounts"))
		self.assertFalse(
			frappe.db.exists("Sales Invoice", {"qbo_connection": self.connection.name, "qbo_id": "QMS-OLD"})
		)

	def test_a_payment_of_a_synced_invoice_keeps_the_invoice_and_its_payment(self):
		"""Round 2 B2: QBO changes the invoice token when a payment links to it. The sync keeps the
		invoice (no cancel), so the payment stays allocated."""
		self.run_changes(self.changes)
		invoice = self.document("Invoice", "165")
		linked = {**self.change("Invoice", "165"), "SyncToken": "9", "Balance": 0}
		self.assertEqual(inbound.process(self.ctx, "Invoice", linked, sync=True), "Skipped")
		self.assertEqual(
			(
				self.document("Invoice", "165").name,
				frappe.db.get_value("Sales Invoice", invoice.name, "docstatus"),
			),
			(invoice.name, 1),
		)

	def test_a_real_edit_of_a_paid_invoice_goes_to_review(self):
		"""Round 2 B2: ERPNext unlinks the payments of a cancelled invoice, so an edit of a paid
		invoice goes to review instead of a cancel and amend."""
		self.run_changes(self.changes)
		edited = {**self.change("Invoice", "165"), "SyncToken": "9", "PrivateNote": "edited after payment"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "In Review")
		self.assertEqual(self.document("Invoice", "165").docstatus, 1)

	def test_a_retry_of_a_record_that_qbo_deleted_cancels_its_document(self):
		"""Round 2 issue 2: a failed row whose record QBO deleted later: the retry gets "not found",
		and the delete cancels the live document (D24)."""
		from quickbooks_migrate_sync.engine import retry

		self.run_changes(self.changes)
		row = self.row("Invoice", "184")
		name = row.document_name
		row.db_set({"status": "Failed", "retryable": 1})
		fault = {
			"Fault": {"Error": [{"Message": "Object Not Found", "code": "610"}], "type": "ValidationFault"}
		}
		self.transport.add(
			"GET",
			f"v3/company/{self.connection.realm_id}/invoice/184",
			400,
			fault,
			query={"minorversion": "75"},
		)
		self.assertEqual(
			retry.retry_row(self.connection, frappe._dict(name=row.name, qbo_entity="Invoice", qbo_id="184")),
			"Excluded",
		)
		self.assertEqual(frappe.db.get_value("Sales Invoice", name, "docstatus"), 2)
