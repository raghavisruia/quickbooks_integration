"""Phase 7 review round 1: the fixes of the outbound flow (P7-S15, P7-S19, P7-S20, P7-S24)."""

import frappe

from quickbooks_migrate_sync.engine import push, review_actions
from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.mappers.outbound.refs import OutboundContext
from quickbooks_migrate_sync.tests.outbound_case import CHECKING, OutboundTestCase


class TestOutboundRound1(OutboundTestCase):
	def review(self, doc) -> str | None:
		return frappe.db.get_value(
			"QuickBooks Review Item", {"document_name": doc.name, "status": "Open"}, "summary"
		)

	def test_a_push_on_a_paused_connection_is_failed_and_retryable(self):
		"""Round 1 B1: a paused connection keeps the document visible as Failed and retryable, so the
		retry job sends it after the resume."""
		doc = self.submitted(self.sales_doc())
		self.connection.db_set("paused", 1)
		self.assertEqual(self.push_doc(doc), "Failed")
		row = row_of(self.connection.name, doc)
		self.assertEqual(row.retryable, 1)
		self.assertIn("paused", row.reason)
		self.assertFalse(self.realm.writes("Invoice"))

	def test_a_split_or_part_payment_goes_to_review(self):
		"""Round 1 B2: a POS invoice paid into two accounts, and a part-paid purchase invoice, go to
		review: QBO keeps one deposit account and a paid total."""
		second = frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": "QMS Card", "type": "Bank"})
		second.append("accounts", {"company": self.connection.company, "default_account": self.account("36")})
		second.insert(ignore_permissions=True)
		doc = self.sales_doc(is_pos=1)
		doc.append("payments", {"mode_of_payment": "Cash", "account": self.account(CHECKING), "amount": 50})
		doc.append(
			"payments", {"mode_of_payment": "QMS Card", "account": self.account("36"), "amount": 58.88}
		)
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		self.assertIn("more than one account", self.review(doc))
		purchase = self.purchase_doc(
			is_paid=1, cash_bank_account=self.account(CHECKING), mode_of_payment="Cash", paid_amount=10
		)
		self.assertEqual(self.push_doc(self.submitted(purchase)), "In Review")
		self.assertIn("not paid in full", self.review(purchase))

	def test_a_charge_row_is_not_sent_as_tax(self):
		"""Round 1 B3: a row on an account that is not a tax account (a shipping charge) goes to
		review; QBO would post it to sales tax payable."""
		freight = frappe.db.get_value(
			"Account",
			{"company": self.connection.company, "root_type": "Income", "is_group": 0, "account_type": ""},
		)
		doc = self.sales_doc()
		doc.append(
			"taxes",
			{"charge_type": "Actual", "account_head": freight, "tax_amount": 5, "description": "Shipping"},
		)
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		self.assertIn("not a tax", self.review(doc))

	def test_an_item_update_sends_no_stock_fields(self):
		"""Round 1 B4 and I8: an update of an item or an account sends no type, quantity, or start date."""
		from quickbooks_migrate_sync.mappers.outbound import masters

		item = frappe.get_doc("Item", self.erp("Item", "11"))
		ctx = OutboundContext.for_doc(self.connection, item, update=True)
		payload = masters.item(ctx, item)
		self.assertFalse({"QtyOnHand", "InvStartDate", "Type", "TrackQtyOnHand"} & set(payload))
		account = frappe.get_doc("Account", self.account(CHECKING))
		self.assertNotIn(
			"AccountType",
			masters.account(OutboundContext.for_doc(self.connection, account, update=True), account),
		)

	def test_a_master_sent_first_keeps_its_row_when_the_document_goes_to_review(self):
		"""Round 1 I3: the push sends a new customer first; the invoice then goes to review (a charge
		row), and the customer keeps its row with its QBO ID."""
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-First", "customer_type": "Company"}
		).insert()
		freight = frappe.db.get_value(
			"Account",
			{"company": self.connection.company, "root_type": "Income", "is_group": 0, "account_type": ""},
		)
		doc = self.sales_doc(customer=customer.name)
		doc.append(
			"taxes",
			{"charge_type": "Actual", "account_head": freight, "tax_amount": 5, "description": "Shipping"},
		)
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		row = row_of(self.connection.name, customer)
		self.assertEqual((row.status, bool(row.qbo_id)), ("Synced", True))

	def test_a_create_job_after_the_cancel_sends_no_record(self):
		"""Round 1 I2: when the cancel ran first, the create job of the cancelled document sends no
		new QBO record."""
		doc = self.submitted(self.sales_doc())
		doc.cancel()
		self.assertEqual(self.push_doc(doc, "create"), "Excluded")
		self.assertFalse(self.realm.writes("Invoice"))

	def test_a_cancel_of_a_document_from_qbo_voids_it(self):
		"""Round 1 I7 (D24): in two-way mode, a user cancel of a document that came from QBO voids
		the QBO record."""
		self.run_changes({"Invoice": [self.change("Invoice", "165")]})
		row = self.row("Invoice", "165")
		self.realm.add_record("Invoice", self.change("Invoice", "165"))
		doc = frappe.get_doc(row.document_type, row.document_name)
		doc.cancel()
		self.assertEqual(push.push(row.name, "cancel"), "Excluded")
		self.assertEqual(self.realm.records[("Invoice", "165")]["TotalAmt"], 0)

	def test_a_payment_with_a_deduction_goes_to_review(self):
		"""Round 1 I9: QBO keeps no deduction on a payment."""
		invoice = self.submitted(self.sales_doc())
		self.assertEqual(self.push_doc(invoice), "Synced")
		payment = self.payment_for("Sales Invoice", invoice.name)
		payment.paid_to = self.account(CHECKING)
		payment.paid_amount = payment.received_amount = 100
		payment.references[0].allocated_amount = 108.88
		payment.append(
			"deductions",
			{
				"account": self.account("15"),
				"cost_center": payment.references[0].get("cost_center")
				or frappe.get_cached_value("Company", self.connection.company, "cost_center"),
				"amount": 8.88,
			},
		)
		self.assertEqual(self.push_doc(self.submitted(payment)), "In Review")
		self.assertIn("deduction", self.review(payment))


class TestHeldConflict(OutboundTestCase):
	"""Round 1 B5 and I5: a held conflict waits for the user's decision, and "ERPNext wins" keeps its
	version until the push sends it."""

	def held(self):
		_name, _items, row = self.conflict("Hold for manual review")
		item = frappe.get_value(
			"QuickBooks Review Item", {"record_map": row.name, "category": "Conflict", "status": "Open"}
		)
		return row, item

	def test_an_erpnext_save_does_not_break_the_hold(self):
		row, _item = self.held()
		customer = frappe.get_doc("Customer", row.document_name)
		customer.customer_name = "QMS-TEST-Conflict Again"
		customer.save()
		self.assertEqual(frappe.db.get_value("QuickBooks Record Map", row.name, "status"), "Conflict")

	def test_keep_erpnext_sends_the_erpnext_version(self):
		row, item = self.held()
		review_actions.act(item, review_actions.KEEP_ERPNEXT)
		self.assertEqual(frappe.db.get_value("QuickBooks Review Item", item, "status"), "Resolved")
		self.assertEqual(self.push_doc(frappe.get_doc("Customer", row.document_name), "update"), "Synced")
		self.assertEqual(
			self.realm.records[("Customer", row.qbo_id)]["DisplayName"], "QMS-TEST-Conflict ERPNext"
		)

	def test_keep_quickbooks_maps_the_qbo_version(self):
		row, item = self.held()
		review_actions.act(item, review_actions.KEEP_QBO)
		self.assertEqual(
			frappe.db.get_value("Customer", row.document_name, "customer_name"),
			"QMS-TEST-Conflict QuickBooks",
		)
		self.assertEqual(frappe.db.get_value("QuickBooks Record Map", row.name, "status"), "Synced")
		# Phase 7 follow-up 9 (closed in phase 10): the change that waited does not go out later.
		self.assertEqual(
			frappe.db.get_value("QuickBooks Record Map", row.name, ["pending_operation", "pending_fields"]),
			(None, None),
		)

	def test_erpnext_wins_survives_a_poll_before_the_push(self):
		_name, _items, row = self.conflict("ERPNext wins")
		record = self.realm.records[("Customer", row.qbo_id)]
		self.run_changes({"Customer": [dict(record)]})
		self.assertEqual(
			frappe.db.get_value("Customer", row.document_name, "customer_name"), "QMS-TEST-Conflict ERPNext"
		)
