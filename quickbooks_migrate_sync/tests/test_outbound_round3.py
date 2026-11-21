"""Phase 7 review round 3: the operation that waits, master updates, and the retry job (P7-S19,
P7-S24, P7-S25)."""

from unittest import mock

import frappe

from quickbooks_migrate_sync.engine import retry
from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.tests.outbound_case import HOURS, OutboundTestCase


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
		with mock.patch("quickbooks_migrate_sync.engine.push.push", side_effect=RuntimeError("boom")):
			self.assertEqual(retry.retry_push(row.name), "Failed")
		self.assertIn("boom", frappe.db.get_value("QuickBooks Record Map", row.name, "reason"))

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
		"""Round 3 I7: a customer that the user kept out of QBO is not sent when an invoice needs it."""
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-Kept Out", "customer_type": "Company"}
		).insert()
		row = row_of(self.connection.name, customer)
		row.db_set({"status": "Excluded", "pending_operation": None})
		doc = self.sales_doc(customer=customer.name)
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		self.assertFalse(self.realm.writes("Customer"))
