"""Phase 7 review round 3: the operation that waits, master updates, and the retry job (P7-S19,
P7-S24, P7-S25)."""

from unittest import mock

import frappe

from quickbooks_integration.engine import retry
from quickbooks_integration.engine.outbound import row_of
from quickbooks_integration.tests.outbound_case import HOURS, OutboundTestCase


class TestOutboundRound3(OutboundTestCase):
	def new_customer(self, name: str):
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": name, "customer_type": "Company"}
		).insert()
		self.assertEqual(self.push_doc(customer, "create"), "Synced")
		return customer

	def test_quickbooks_wins_on_a_stale_token_lets_the_poll_map_the_qbo_version(self):
		"""Round 3 B1: the push meets a QBO change, the rule keeps the QBO version, nothing waits any
		more, and the next poll maps the QBO version."""
		customer = self.new_customer("QMS-TEST-Stale QBO")
		qbo_id = row_of(self.connection.name, customer).qbo_id
		renamed = self.realm.edit_in_qbo("Customer", qbo_id, DisplayName="QMS-TEST-Stale QBO Renamed")
		customer.reload()
		customer.customer_name = "QMS-TEST-Stale QBO ERPNext"
		customer.save()
		self.assertEqual(self.push_doc(customer, "update"), "Synced")
		row = row_of(self.connection.name, customer)
		self.assertIsNone(row.pending_operation)
		self.run_changes({"Customer": [renamed]})
		self.assertEqual(
			frappe.db.get_value("Customer", customer.name, "customer_name"), "QMS-TEST-Stale QBO Renamed"
		)

	def test_a_job_with_nothing_waiting_sends_nothing(self):
		"""Round 3 I1: a second job of a sent update finds nothing waiting and writes nothing."""
		customer = self.new_customer("QMS-TEST-Twice")
		customer.reload()
		customer.customer_name = "QMS-TEST-Twice Renamed"
		customer.save()
		self.assertEqual(self.push_doc(customer, "update"), "Synced")
		writes = len(self.realm.writes("Customer"))
		self.assertEqual(self.push_doc(customer, "update"), "Synced")
		self.assertEqual(len(self.realm.writes("Customer")), writes)

	def test_a_retry_error_stays_on_its_row(self):
		"""Round 3 I2: an error of one row in the retry job writes the reason on the row and does not
		stop the job."""
		doc = self.submitted(self.sales_doc())
		row = row_of(self.connection.name, doc)
		with mock.patch("quickbooks_integration.engine.push.push", side_effect=RuntimeError("boom")):
			self.assertEqual(retry.retry_push(row.name), "Failed")
		# A fault in the code reads as one sentence; the class and the text go to the Error Log.
		reason = frappe.db.get_value("QuickBooks Record Map", row.name, "reason")
		self.assertEqual(reason, "A fault in the app stopped this record, so check the Error Log.")

	def test_a_us_purchase_with_tax_in_the_rate_goes_to_review(self):
		"""Round 3 I4: a US purchase tax included in the rate would go two times."""
		account = self.sales_tax()[1]
		doc = self.purchase_doc()
		doc.append(
			"taxes",
			{
				"charge_type": "On Net Total",
				"account_head": account,
				"rate": 5,
				"included_in_print_rate": 1,
				"category": "Total",
				"add_deduct_tax": "Add",
				"description": "Tax",
			},
		)
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")

	def test_an_item_default_account_change_goes_to_qbo(self):
		"""Round 3 I5: a change in the item defaults queues the account fields of the item."""
		item = frappe.get_doc("Item", self.erp("Item", HOURS))
		row = next((r for r in item.get("item_defaults") or [] if r.company == self.connection.company), None)
		if row:
			row.expense_account = self.account("15")
		else:
			item.append(
				"item_defaults", {"company": self.connection.company, "expense_account": self.account("15")}
			)
		item.save()
		pending = frappe.parse_json(row_of(self.connection.name, item).pending_fields or "[]")
		self.assertIn("ExpenseAccountRef", pending)

	def test_a_later_save_keeps_a_full_update_that_waits(self):
		"""Round 3 I6: "ERPNext wins" waits as a full update; a later save does not narrow it."""
		_name, _items, row = self.conflict("ERPNext wins")
		customer = frappe.get_doc("Customer", row.document_name)
		customer.disabled = 1
		customer.save()
		row.reload()
		self.assertEqual((row.pending_operation, row.pending_fields), ("update", None))

	def test_an_excluded_master_stops_the_transaction(self):
		"""Round 3 I7 and phase 7 follow-up 4: a customer that the user kept out of QBO ("Ignore with a
		reason") stops an invoice that needs it; a customer that the system excluded (two-way sync
		was off) goes first, as a new master does."""
		kept_out = self.excluded_customer("QMS-TEST-Kept Out", ignored=True)
		doc = self.sales_doc(customer=kept_out.name)
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		self.assertFalse(self.realm.writes("Customer"))
		system = self.excluded_customer("QMS-TEST-System Out", ignored=False)
		other = self.sales_doc(customer=system.name)
		self.assertEqual(self.push_doc(self.submitted(other)), "Synced")
		self.assertEqual(row_of(self.connection.name, system).status, "Synced")

	def excluded_customer(self, name: str, ignored: bool):
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": name, "customer_type": "Company"}
		).insert()
		row = row_of(self.connection.name, customer)
		row.db_set({"status": "Excluded", "pending_operation": None})
		if ignored:
			frappe.get_doc(
				{
					"doctype": "QuickBooks Review Item",
					"connection": self.connection.name,
					"direction": "Outbound",
					"category": "Unsupported Structure",
					"status": "Ignored",
					"summary": "Kept out",
					"document_type": "Customer",
					"document_name": customer.name,
					"record_map": row.name,
				}
			).insert()
		return customer

	def test_the_waiting_fields_clear_when_two_way_sync_is_off(self):
		"""Phase 7 follow-up 9: with two-way sync off, the row is Excluded and nothing waits."""
		doc = self.submitted(self.sales_doc())
		self.connection.db_set("mode", "One-way Sync")
		self.assertEqual(self.push_doc(doc), "Excluded")
		self.assertIsNone(row_of(self.connection.name, doc).pending_operation)

	def test_a_retry_of_a_deleted_document_is_not_retried_again(self):
		"""Phase 7 follow-up 9: the document of a failed row was deleted; the row is not retried."""
		doc = self.sales_doc().insert()
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Record Map",
				"connection": self.connection.name,
				"qbo_entity": "Invoice",
				"document_type": "Sales Invoice",
				"document_name": doc.name,
				"origin": "ERPNext",
				"status": "Failed",
				"retryable": 1,
				"pending_operation": "create",
			}
		).insert()
		frappe.db.delete("Sales Invoice", {"name": doc.name})
		self.assertEqual(retry.retry_push(row.name), "Failed")
		self.assertEqual(frappe.db.get_value("QuickBooks Record Map", row.name, "retryable"), 0)

	def test_quickbooks_wins_maps_the_qbo_version_of_a_transaction(self):
		"""Phase 7 follow-up 1: an update of an invoice meets a QBO edit; the rule keeps the QBO
		version, and the push maps it at once (the poll may have skipped that change)."""
		doc = self.submitted(self.sales_doc())
		self.assertEqual(self.push_doc(doc), "Synced")
		row = row_of(self.connection.name, doc)
		self.realm.edit_in_qbo(
			"Invoice", row.qbo_id, PrivateNote="Edited in QuickBooks", CustomerMemo={"value": "edited"}
		)
		row.db_set({"pending_operation": "update", "pending_fields": None})
		status = self.push_doc(doc, "update")
		row.reload()
		self.assertEqual(status, "Synced", row.reason)
		self.assertIsNone(row.pending_operation)
		# The QBO version is not lost: the inbound flow amends the invoice, or holds the edit in
		# review (D18), as it does for any QBO edit.
		amended = frappe.db.get_value("Sales Invoice", doc.name, "docstatus") == 2
		item = frappe.db.get_value(
			"QuickBooks Review Item",
			{"qbo_entity": "Invoice", "qbo_id": row.qbo_id, "status": "Open", "direction": "Inbound"},
			"summary",
		)
		self.assertTrue(amended or item)
