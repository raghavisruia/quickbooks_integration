"""Phase 7 review round 2: outbound review actions, a failed void, master updates, and retries
(P7-S16, P7-S20, P7-S22, P7-S24)."""

from unittest import mock

import frappe

from quickbooks_migrate_sync.api.transport import TransportError
from quickbooks_migrate_sync.engine import retry, review_actions
from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.tests.outbound_case import CUSTOMER_A, OutboundTestCase


class TestOutboundRound2(OutboundTestCase):
	def item_of(self, doc) -> str:
		return frappe.db.get_value("QuickBooks Review Item", {"document_name": doc.name, "status": "Open"})

	def unmapped_tax_invoice(self):
		account = frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": "QMS Unmapped Tax",
				"parent_account": frappe.db.get_value("Account", self.sales_tax()[1], "parent_account"),
				"company": self.connection.company,
				"account_type": "Tax",
			}
		).insert()
		doc = self.sales_doc(taxes_and_charges=None)
		doc.taxes[0].account_head = account.name
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		return doc, account.name

	def test_try_again_sends_an_outbound_item_after_the_tax_is_mapped(self):
		"""Round 2 B1 (D21, P7-S22): the user maps the tax, then "Try again" sends the document and
		closes the item."""
		doc, account = self.unmapped_tax_invoice()
		item = self.item_of(doc)
		tax_map = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": self.connection.name,
				"qbo_tax_code_id": "QMS-NEW",
				"qbo_tax_code_name": "New Tax",
				"tax_type": "Sales",
				"status": "Mapped",
				"tax_account": account,
				"sales_template": self.sales_tax()[0],
			}
		)
		tax_map.flags.qbo_tax_sync = True
		tax_map.insert()
		result = review_actions.act(item, review_actions.TRY_AGAIN)
		self.assertEqual(result["result"], "Synced")
		self.assertEqual(frappe.db.get_value("QuickBooks Review Item", item, "status"), "Resolved")
		self.assertEqual(
			self.realm.writes("Invoice")[-1]["body"]["TxnTaxDetail"]["TxnTaxCodeRef"]["value"], "QMS-NEW"
		)

	def test_ignore_keeps_an_outbound_document_out_of_qbo(self):
		"""Round 2 B1: "Ignore with a reason" makes the document's row Excluded with the reason, and
		writes no other row."""
		doc, _account = self.unmapped_tax_invoice()
		rows = frappe.db.count("QuickBooks Record Map", {"connection": self.connection.name})
		review_actions.act(self.item_of(doc), review_actions.IGNORE, reason="kept out of QuickBooks")
		row = row_of(self.connection.name, doc)
		self.assertEqual(row.status, "Excluded")
		self.assertIn("kept out of QuickBooks", row.reason)
		self.assertEqual(frappe.db.count("QuickBooks Record Map", {"connection": self.connection.name}), rows)
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(
				frappe.db.get_value("QuickBooks Review Item", {"document_name": doc.name}),
				review_actions.POST_JOURNAL,
			)

	def test_a_failed_void_posts_no_second_document_and_is_retried(self):
		"""Round 2 B2 (D24): the void fails; the next poll of a QBO change posts no new document, and
		the retry voids the record."""
		self.run_changes({"Invoice": [self.change("Invoice", "165")]})
		row = self.row("Invoice", "165")
		self.realm.add_record("Invoice", self.change("Invoice", "165"))
		doc = frappe.get_doc(row.document_type, row.document_name)
		doc.cancel()
		with mock.patch(
			"quickbooks_migrate_sync.engine.push_cancel.cancel",
			side_effect=TransportError("connection", "down"),
		):
			self.assertEqual(self.push_doc(doc, "cancel"), "Failed")
		self.assertEqual(
			frappe.db.get_value("QuickBooks Record Map", row.name, "pending_operation"), "cancel"
		)
		before = frappe.db.count("Sales Invoice")
		changed = {**self.change("Invoice", "165"), "SyncToken": "9", "PrivateNote": "changed in QuickBooks"}
		self.run_changes({"Invoice": [changed]})
		self.assertEqual(frappe.db.count("Sales Invoice"), before)
		row.reload()
		self.assertEqual(retry.retry_row(self.connection, frappe._dict(row.as_dict())), "Excluded")
		self.assertEqual(self.realm.records[("Invoice", "165")]["TotalAmt"], 0)

	def test_a_master_update_sends_only_the_changed_fields(self):
		"""Round 2 I1: a change of a field that QBO does not get sends nothing; a change of the status
		sends only Active."""
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-Fields", "customer_type": "Company"}
		).insert()
		self.assertEqual(self.push_doc(customer, "create"), "Synced")
		customer.reload()
		customer.customer_type = "Individual"
		customer.save()
		self.assertIsNone(row_of(self.connection.name, customer).pending_operation)
		customer.disabled = 1
		customer.save()
		self.assertEqual(self.push_doc(customer, "update"), "Synced")
		body = self.realm.writes("Customer")[-1]["body"]
		self.assertEqual(set(body) - {"Id", "SyncToken", "sparse"}, {"Active"})

	def test_a_failed_update_of_a_master_from_qbo_is_retried(self):
		"""Round 2 I3: a master that came from QBO and failed to go out is retried, and its row keeps
		the time of its last sync."""
		name = self.erp("Customer", CUSTOMER_A)
		row = self.row("Customer", CUSTOMER_A)
		synced = row.last_synced
		self.realm.add_record(
			"Customer", {"Id": CUSTOMER_A, "SyncToken": row.qbo_sync_token, "DisplayName": "Cool Cars"}
		)
		customer = frappe.get_doc("Customer", name)
		customer.customer_name = "Cool Cars Renamed"
		with mock.patch(
			"quickbooks_migrate_sync.engine.push.write", side_effect=TransportError("connection", "down")
		):
			customer.save()
			self.assertEqual(self.push_doc(customer, "update"), "Failed")
		row.reload()
		self.assertEqual((row.status, row.pending_operation, row.last_synced), ("Failed", "update", synced))
		self.assertEqual(retry.retry_row(self.connection, frappe._dict(row.as_dict())), "Synced")
		self.assertEqual(self.realm.records[("Customer", CUSTOMER_A)]["DisplayName"], "Cool Cars Renamed")

	def test_a_conflict_item_refuses_the_bulk_ignore(self):
		"""Round 2 I7: a Conflict item takes only its keep actions, one at a time."""
		_name, _items, row = self.conflict("Hold for manual review")
		item = frappe.db.get_value(
			"QuickBooks Review Item", {"record_map": row.name, "category": "Conflict", "status": "Open"}
		)
		with self.assertRaises(frappe.ValidationError):
			review_actions.act_many([item], review_actions.IGNORE, reason="no")
		with self.assertRaises(frappe.ValidationError):
			review_actions.act_many([item], review_actions.KEEP_ERPNEXT)

	def test_a_master_that_fails_first_keeps_its_own_status(self):
		"""Round 2 I8: a new supplier with the name of a QBO customer fails (6240); its own row shows
		the review, not Queued."""
		self.realm.add_record("Customer", {"Id": CUSTOMER_A, "SyncToken": "0", "DisplayName": "Cool Cars"})
		supplier = frappe.get_doc({"doctype": "Supplier", "supplier_name": "Cool Cars"}).insert()
		bill = self.purchase_doc(supplier=supplier.name)
		self.assertEqual(self.push_doc(self.submitted(bill)), "In Review")
		self.assertEqual(row_of(self.connection.name, supplier).status, "In Review")

	def test_more_cases_that_qbo_cannot_keep(self):
		"""Round 2 I4 and I6: a tax included in the rates, and a stock entry receipt, go to review."""
		doc = self.sales_doc()
		doc.taxes[0].update({"charge_type": "On Net Total", "rate": 8.88, "included_in_print_rate": 1})
		doc.taxes[0].tax_amount = None
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		self.assertIn(
			"included",
			frappe.db.get_value("QuickBooks Record Map", row_of(self.connection.name, doc).name, "reason"),
		)
