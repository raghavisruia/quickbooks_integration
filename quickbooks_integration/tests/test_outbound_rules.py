"""Phase 7: the rules of the outbound flow (P7-S15 to P7-S18, P7-S20 to P7-S26, P7-S29)."""

import copy
import json

import frappe
from frappe.utils import add_to_date, now_datetime, today

from quickbooks_integration.engine import poll, push
from quickbooks_integration.engine.outbound import row_of
from quickbooks_integration.tests.outbound_case import CUSTOMER_A, OutboundTestCase


class TestOutboundRules(OutboundTestCase):
	def review_item(self, doc):
		return frappe.db.get_value(
			"QuickBooks Review Item",
			{"document_type": doc.doctype, "document_name": doc.name, "status": "Open"},
			["category", "summary", "qbo_total", "erpnext_total", "direction"],
			as_dict=True,
		)

	def test_p7_s15_a_draft_is_not_sent_and_an_older_document_is_excluded(self):
		"""P7-S15 (D22, D23): a draft gets no row and no push. A document made before two-way sync
		was enabled is Excluded with the reason, on its row and on its form."""
		draft = self.sales_doc().insert()
		self.assertIsNone(row_of(self.connection.name, draft))
		old = self.sales_doc().insert()
		frappe.db.set_value("Sales Invoice", old.name, "creation", add_to_date(now_datetime(), days=-1))
		old.reload()
		old.submit()
		row = row_of(self.connection.name, old)
		self.assertEqual((row.status, row.origin), ("Excluded", "ERPNext"))
		self.assertIn("before two-way sync", row.reason)
		self.assertEqual(frappe.db.get_value("Sales Invoice", old.name, "qbo_sync_status"), "Excluded")
		self.assertFalse(self.realm.writes("Invoice"))

	def test_p7_s16_new_masters_go_to_qbo_and_a_name_collision_goes_to_review(self):
		"""P7-S16: a new customer, supplier, and item go to QBO. A supplier with the name of a QBO
		customer gets error 6240 (recorded) and becomes a review item."""
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-Customer", "customer_type": "Company"}
		).insert()
		supplier = frappe.get_doc({"doctype": "Supplier", "supplier_name": "QMS-TEST-Vendor"}).insert()
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "QMS-TEST-Item",
				"item_group": "All Item Groups",
				"is_stock_item": 0,
				"is_purchase_item": 0,
				"stock_uom": "Nos",
			}
		).insert()
		for doc, entity in ((customer, "Customer"), (supplier, "Vendor"), (item, "Item")):
			self.assertEqual(self.push_doc(doc, "create"), "Synced", row_of(self.connection.name, doc).reason)
			self.assertEqual(row_of(self.connection.name, doc).qbo_entity, entity)
		self.assertEqual(self.qbo_record(customer)["DisplayName"], "QMS-TEST-Customer")
		self.assertEqual(self.qbo_record(item)["Type"], "Service")
		self.realm.add_record("Customer", {"Id": CUSTOMER_A, "SyncToken": "0", "DisplayName": "Cool Cars"})
		twin = frappe.get_doc({"doctype": "Supplier", "supplier_name": "Cool Cars"}).insert()
		self.assertEqual(self.push_doc(twin, "create"), "In Review")
		item = self.review_item(twin)
		self.assertEqual((item.category, item.direction), ("Unsupported Structure", "Outbound"))
		self.assertIn("name", item.summary)

	def test_p7_s17_the_apps_own_write_does_not_come_back(self):
		"""P7-S17 (echo filter): the CDC copy of the app's own write has the token that the write
		returned, so the poll skips it and makes no document."""
		doc = self.submitted(self.sales_doc())
		self.assertEqual(self.push_doc(doc), "Synced")
		echo = copy.deepcopy(self.qbo_record(doc))
		before = frappe.db.count("Sales Invoice")
		run = self.run_changes({"Invoice": [echo]})
		self.assertEqual(frappe.db.count("Sales Invoice"), before)
		self.assertEqual(run.records_skipped, 1)
		self.assertEqual(row_of(self.connection.name, doc).status, "Synced")

	def test_p7_s18_an_inbound_document_is_not_sent_back(self):
		"""P7-S18 (loop prevention): a document that the inbound flow saves in two-way mode keeps its
		QBO row; the outbound hook does not queue it."""
		self.run_changes({"Invoice": [self.change("Invoice", "165")]})
		row = self.row("Invoice", "165")
		self.assertEqual((row.status, row.origin), ("Synced", "QuickBooks"))
		self.assertIsNone(row.last_written_version)
		self.assertFalse(self.realm.writes("Invoice"))
		# A master that the inbound flow saves would go out without the loop prevention: the hook
		# queues each master update (round 2 of phase 7).
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-Loop", "customer_type": "Company"}
		).insert()
		self.assertEqual(self.push_doc(customer, "create"), "Synced")
		qbo_id = row_of(self.connection.name, customer).qbo_id
		writes = len(self.realm.writes("Customer"))
		renamed = self.realm.edit_in_qbo("Customer", qbo_id, DisplayName="QMS-TEST-Loop Renamed")
		self.run_changes({"Customer": [renamed]})
		row = row_of(self.connection.name, customer)
		self.assertEqual(
			frappe.db.get_value("Customer", customer.name, "customer_name"), "QMS-TEST-Loop Renamed"
		)
		self.assertEqual((row.status, row.pending_operation), ("Synced", None))
		self.assertEqual(len(self.realm.writes("Customer")), writes)

	def test_p7_s20_a_cancel_voids_the_qbo_record_or_deletes_it(self):
		"""P7-S20 (D24): a cancel voids an Invoice (recorded: operation=void) and deletes a Bill,
		which has no void (recorded: operation=delete)."""
		invoice = self.submitted(self.sales_doc())
		bill = self.submitted(self.purchase_doc())
		for doc in (invoice, bill):
			self.assertEqual(self.push_doc(doc), "Synced")
		qbo_invoice, bill_row = self.qbo_record(invoice), row_of(self.connection.name, bill)
		invoice.cancel()
		bill.cancel()
		self.assertEqual(self.push_doc(invoice, "cancel"), "Excluded")
		self.assertEqual(self.push_doc(bill, "cancel"), "Excluded")
		self.assertEqual(qbo_invoice["TotalAmt"], 0)
		self.assertTrue(qbo_invoice["PrivateNote"].startswith("Voided - "))
		self.assertNotIn(("Bill", bill_row.qbo_id), self.realm.records)
		params = [w["params"].get("operation") for w in self.realm.writes()]
		self.assertEqual(params[-2:], ["void", "delete"])
		self.assertIn("void", row_of(self.connection.name, invoice).reason)

	def test_p7_s21_the_override_and_a_total_that_still_differs(self):
		"""P7-S21 (D20, D35): the QBO invoice carries the ERPNext tax as TotalTax. When QBO still
		returns another total, the document goes to review with category Total Mismatch."""
		doc = self.submitted(self.sales_doc())
		self.realm.total_change["Invoice"] = 0.01
		self.assertEqual(self.push_doc(doc), "In Review")
		body = self.realm.writes("Invoice")[-1]["body"]
		self.assertEqual(body["TxnTaxDetail"]["TotalTax"], 8.88)
		item = self.review_item(doc)
		self.assertEqual(
			(item.category, item.qbo_total, item.erpnext_total), ("Total Mismatch", 108.89, 108.88)
		)
		self.assertTrue(row_of(self.connection.name, doc).qbo_id)

	def test_p7_s22_a_tax_with_no_qbo_mapping_stays_in_review(self):
		"""P7-S22 (D21): a tax on an account with no QBO tax code holds the document in review; no
		write goes to QBO."""
		account = frappe.db.get_value(
			"Account",
			{
				"company": self.connection.company,
				"account_type": "Tax",
				"is_group": 0,
				"name": ("not in", self.mapped_tax_accounts()),
			},
		)
		self.assertTrue(account, "the test company needs a tax account with no QBO tax code")
		doc = self.sales_doc(taxes_and_charges=None)
		doc.taxes[0].account_head = account
		self.assertEqual(self.push_doc(self.submitted(doc)), "In Review")
		self.assertEqual(self.review_item(doc).category, "Tax Not Mapped")
		self.assertFalse(self.realm.writes("Invoice"))

	def mapped_tax_accounts(self) -> list[str]:
		accounts = [""]
		for template in frappe.get_all(
			"QuickBooks Tax Map", filters={"connection": self.connection.name}, pluck="sales_template"
		):
			accounts += frappe.get_all(
				"Sales Taxes and Charges", filters={"parent": template}, pluck="account_head"
			)
		accounts += frappe.get_all(
			"QuickBooks Tax Map", filters={"connection": self.connection.name}, pluck="tax_account"
		)
		return [a for a in accounts if a is not None]

	def test_p7_s24_a_failed_push_does_not_stop_the_submit(self):
		"""P7-S24: an outbound failure leaves the submit done. The document shows Failed with one
		sentence and is retryable, and the form badge offers a retry."""
		from quickbooks_integration.api.document_sync import get_document_sync

		self.realm.paths.pop("invoice")
		self.realm.add(
			"POST",
			f"v3/company/{self.connection.realm_id}/invoice",
			503,
			"Service Unavailable",
			query={"minorversion": "75"},
		)
		doc = self.submitted(self.sales_doc())
		self.assertEqual(self.push_doc(doc), "Failed")
		self.assertEqual(frappe.db.get_value("Sales Invoice", doc.name, "docstatus"), 1)
		row = row_of(self.connection.name, doc)
		self.assertEqual(row.retryable, 1)
		self.assertTrue(row.reason.endswith("."))
		state = get_document_sync("Sales Invoice", doc.name)
		self.assertEqual(state["status"], "Failed")
		self.assertTrue(state.get("can_retry"))
		with self.subTest("a hook error"):
			from unittest import mock

			with mock.patch(
				"quickbooks_integration.engine.outbound.handle", side_effect=RuntimeError("boom")
			):
				other = self.submitted(self.sales_doc())
			self.assertEqual(other.docstatus, 1)
			# Round 1 of phase 7: the failure shows on the row and the form, and the retry job runs it.
			row = row_of(self.connection.name, other)
			self.assertEqual((row.status, row.retryable), ("Failed", 1))
			self.assertIn("could not prepare the document", row.reason)
			self.assertEqual(frappe.db.get_value("Sales Invoice", other.name, "qbo_sync_status"), "Failed")

	def test_p7_s25_a_stale_token_causes_one_read_and_one_new_attempt(self):
		"""P7-S25: QBO changed the customer after the last write (a balance only, not material), so
		the update gets the recorded stale fault 5010, reads the record once, and writes once more."""
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-Stale", "customer_type": "Company"}
		).insert()
		self.assertEqual(self.push_doc(customer, "create"), "Synced")
		qbo_id = row_of(self.connection.name, customer).qbo_id
		self.realm.edit_in_qbo("Customer", qbo_id, Balance=12.5)
		customer.customer_name = "QMS-TEST-Stale Two"
		customer.save()
		start = len(self.realm.requests)
		self.assertEqual(self.push_doc(customer, "update"), "Synced")
		calls = [(r.method, r.path.rsplit("/", 1)[-1]) for r in self.realm.requests[start:]]
		self.assertEqual(calls, [("POST", "customer"), ("GET", qbo_id), ("POST", "customer")])
		self.assertEqual(self.realm.records[("Customer", qbo_id)]["DisplayName"], "QMS-TEST-Stale Two")

	def test_p7_s26_the_same_push_run_two_times_creates_one_record(self):
		"""P7-S26: the first run wrote but did not commit; the second run sends the same request id,
		and QBO answers with the same record (recorded), so one QBO record exists."""
		doc = self.submitted(self.sales_doc())
		frappe.db.savepoint("qms_lost_run")
		self.push_doc(doc)
		first = row_of(self.connection.name, doc).qbo_id
		frappe.db.rollback(save_point="qms_lost_run")
		self.assertFalse(row_of(self.connection.name, doc).qbo_id)
		self.push_doc(doc)
		self.assertEqual(row_of(self.connection.name, doc).qbo_id, first)
		ids = {w["params"].get("requestid") for w in self.realm.writes("Invoice")}
		self.assertEqual(len(ids), 1)
		self.assertEqual(len([k for k in self.realm.records if k[0] == "Invoice"]), 1)

	def test_p7_s27_the_app_works_with_no_taxjar(self):
		"""P7-S27: on this site TaxJar is not installed; the app loads, and the TaxJar steps do nothing."""
		from quickbooks_integration.integrations import taxjar

		self.assertFalse(taxjar.installed())
		doc = self.sales_doc()
		doc.flags.qbo_inbound = True
		with taxjar.inbound(doc):
			pass
		self.assertEqual(doc.taxes[0].tax_amount, 8.88)

	def test_p7_s29_a_write_before_the_book_close_date_goes_to_review(self):
		"""P7-S29: a document dated on or before the QBO book close date becomes a Closed Period
		review item, and no write goes to QBO."""
		features = {**json.loads(self.connection.enabled_features or "{}"), "book_close_date": today()}
		self.connection.db_set("enabled_features", json.dumps(features))
		doc = self.submitted(self.sales_doc())
		self.assertEqual(self.push_doc(doc), "In Review")
		self.assertEqual(self.review_item(doc).category, "Closed Period")
		self.assertFalse(self.realm.writes("Invoice"))
