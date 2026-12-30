"""History import: edits, review items that close, review amounts, refunds, and order (phase 5
review round 1). The tests change copies of the recorded records. Their docstrings say how."""

import copy

import frappe
from frappe.utils import flt

from quickbooks_integration.engine import inbound
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.tests.test_history import HistoryTestCase


class TestHistoryReview(HistoryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_history_review")
		self.addCleanup(frappe.db.rollback, save_point="qms_history_review")
		self.ctx = MapperContext.for_connection(self.connection)

	def copy_of(self, entity: str, marker: str, **values) -> dict:
		record = next(r for r in self.data["history"]["records"][entity] if r.get("PrivateNote") == marker)
		return {**copy.deepcopy(record), **values}

	def items(self, qbo_id: str, status: str = "Open"):
		return frappe.get_all(
			"QuickBooks Review Item",
			filters={"connection": self.connection.name, "qbo_id": qbo_id, "status": status},
			fields=["name", "category", "detail"],
		)

	def test_a_record_that_qbo_changed_after_the_import_is_not_posted_again(self):
		"""Round 1 B1: a posted record with a new SyncToken goes to review as "Edit Held". No second
		document posts, and the record map row keeps the first document."""
		record = self.copy_of("Invoice", "QMS-TEST-H02", SyncToken="9", PrivateNote="QMS-TEST-H02 edited")
		before = self.row("Invoice", record["Id"]).document_name
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "In Review")
		posted = {"qbo_connection": self.connection.name, "qbo_id": record["Id"], "docstatus": 1}
		self.assertEqual(frappe.db.count("Sales Invoice", posted), 1)
		self.assertEqual(self.row("Invoice", record["Id"]).document_name, before)
		self.assertEqual([i.category for i in self.items(record["Id"])], ["Edit Held"])

	def test_a_review_item_closes_when_its_record_posts_later(self):
		"""Round 1 I1: the tax code is unmapped, so the invoice goes to review. After the mapping, a
		later run posts it and closes the review item, so the checks stop subtracting it."""
		record = self.copy_of("Invoice", "QMS-TEST-H01", Id="QMS-LATER", DocNumber="QMS-LATER")
		code = record["TxnTaxDetail"]["TxnTaxCodeRef"]["value"]
		tax_map = frappe.db.get_value(
			"QuickBooks Tax Map", {"connection": self.connection.name, "qbo_tax_code_id": code}
		)
		frappe.db.set_value("QuickBooks Tax Map", tax_map, "status", "Needs Mapping")
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "In Review")
		frappe.db.set_value("QuickBooks Tax Map", tax_map, "status", "Mapped")
		self.assertEqual(inbound.process(self.ctx, "Invoice", {**record, "SyncToken": "77"}), "Synced")
		self.assertEqual(self.items("QMS-LATER"), [])
		self.assertEqual(len(self.items("QMS-LATER", "Resolved")), 1)

	def test_the_review_amounts_of_an_unmapped_tax_and_a_stock_line(self):
		"""Round 1 I2: an invoice in review for its tax keeps the tax account, and its stock line keeps
		the quantity and the value on the stock account."""
		record = self.copy_of("Invoice", "QMS-TEST-H01", Id="QMS-AMOUNTS", DocNumber="QMS-AMOUNTS")
		code = record["TxnTaxDetail"]["TxnTaxCodeRef"]["value"]
		frappe.db.set_value(
			"QuickBooks Tax Map",
			{"connection": self.connection.name, "qbo_tax_code_id": code},
			"status",
			"Needs Mapping",
		)
		inbound.process(self.ctx, "Invoice", record)
		detail = frappe.parse_json(self.items("QMS-AMOUNTS")[0].detail)
		tax = next(r for r in self.data["history"]["records"]["Invoice"] if r["Id"] == "145")["TxnTaxDetail"][
			"TotalTax"
		]
		self.assertIn(-flt(tax), [flt(v) for v in detail["accounts"].values()])
		self.assertEqual([(i["qbo_item"], i["qty"]) for i in detail["items"]], [("11", -2)])

	def test_a_card_refund_with_a_vendor_and_items_is_a_paid_return(self):
		"""Round 1 I5: a QBO "Credit" purchase with a vendor and item lines is a paid return: the
		supplier has no balance from it, and the card account gets the refund."""
		record = self.copy_of(
			"Purchase", "QMS-TEST-H12", Id="QMS-REFUND", DocNumber="QMS-REFUND", Credit=True
		)
		status = inbound.process(self.ctx, "Purchase", record)
		self.assertEqual(status, "Synced", self.row("Purchase", "QMS-REFUND").reason)
		doc = frappe.get_doc("Purchase Invoice", {"qbo_id": "QMS-REFUND"})
		self.assertEqual((doc.is_return, doc.is_paid, flt(doc.outstanding_amount)), (1, 1, 0))
		self.assertAlmostEqual(flt(doc.paid_amount), -10, places=2)

	def test_a_payment_before_its_invoice_fails_and_posts_on_a_later_run(self):
		"""Round 1 I7: a payment whose invoice is not posted yet fails (no review), and posts after the
		invoice posts."""
		invoice = self.copy_of("Invoice", "QMS-TEST-H02", Id="QMS-PAID", DocNumber="QMS-PAID")
		payment = self.copy_of("Payment", "QMS-TEST-H04", Id="QMS-PAY", TotalAmt=100)
		payment["Line"] = [{"Amount": 100, "LinkedTxn": [{"TxnId": "QMS-PAID", "TxnType": "Invoice"}]}]
		self.assertEqual(inbound.process(self.ctx, "Payment", payment), "Failed")
		self.assertEqual(self.items("QMS-PAY"), [])
		self.assertEqual(inbound.process(self.ctx, "Invoice", invoice), "Synced")
		self.assertEqual(inbound.process(self.ctx, "Payment", payment), "Synced")

	def test_the_import_warns_about_inventory_adjustments_older_than_cdc(self):
		"""Round 1 N5: with an opening date more than 29 days back, the history data has a warning
		with the dates that CDC cannot read."""
		from quickbooks_integration.migrate.history_data import cdc_warnings

		self.assertEqual(cdc_warnings("2026-10-31", "2026-11-21"), [])
		warning = cdc_warnings("2026-10-31", "2026-12-15")[0]
		self.assertIn("2026-11-01", warning)
		self.assertIn("2026-11-15", warning)

	def test_a_discount_line_needs_discount_accounting(self):
		"""Round 1 I3 (a changed copy): QBO posts a discount line to its discount account. With discount
		accounting off in Selling Settings, the invoice goes to review. With it on, the discount posts
		to the mapped QBO discount account."""
		record = self.copy_of("Invoice", "QMS-TEST-H02", Id="QMS-DISC", DocNumber="QMS-DISC", TotalAmt=90)
		qbo_id = "86"  # "Discounts given" in the recorded US accounts
		discount_account = self.row("Account", qbo_id).document_name
		record["Line"].append(
			{
				"Amount": 10,
				"DetailType": "DiscountLineDetail",
				"DiscountLineDetail": {"PercentBased": False, "DiscountAccountRef": {"value": qbo_id}},
			}
		)
		frappe.db.set_single_value("Selling Settings", "enable_discount_accounting", 0)
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "In Review")
		# The review amounts have the discount on its account (round 2 I1).
		detail = frappe.parse_json(self.items("QMS-DISC")[0].detail)
		self.assertEqual(flt(detail["accounts"][discount_account]), 10)
		frappe.db.set_single_value("Selling Settings", "enable_discount_accounting", 1)
		status = inbound.process(self.ctx, "Invoice", {**record, "SyncToken": "78"})
		self.assertEqual(status, "Synced", self.row("Invoice", "QMS-DISC").reason)
		doc = frappe.get_doc("Sales Invoice", {"qbo_connection": self.connection.name, "qbo_id": "QMS-DISC"})
		self.assertEqual((flt(doc.discount_amount), doc.additional_discount_account), (10, discount_account))

	def test_rate_accounts_come_from_the_tax_map_not_the_template_order(self):
		"""Round 1 I4: each rate keeps its own account on the Tax Map row, so a template with its rows in
		another order (a user's own template) still posts each rate to its account."""
		from quickbooks_integration.mappers.transactions.tax import rate_accounts

		tax_map = frappe._dict(
			qbo_rates=frappe.as_json(
				[
					{"id": "1", "name": "A", "side": "Sales", "account": "Acc A"},
					{"id": "2", "name": "B", "side": "Sales", "account": "Acc B"},
				]
			),
			sales_template=None,
		)
		self.assertEqual(rate_accounts(tax_map, "Sales"), {"1": "Acc A", "2": "Acc B"})
		stored = frappe.db.get_value(
			"QuickBooks Tax Map", {"connection": self.connection.name, "status": "Mapped"}, "qbo_rates"
		)
		self.assertTrue(all(r.get("account") for r in frappe.parse_json(stored) if r["side"] == "Sales"))

	def test_oi20_an_invoice_posts_its_tax_when_its_template_is_disabled(self):
		"""OI-20: with TaxJar on, the QuickBooks sales templates are disabled, and ERPNext refuses a
		document that names a disabled template. The invoice posts with its tax rows and no template."""
		from quickbooks_integration.mappers.transactions.tax import record_codes, tax_lines

		source = next(r for r in self.data["history"]["records"]["Invoice"] if tax_lines(r))
		template = frappe.db.get_value(
			"QuickBooks Tax Map",
			{"connection": self.connection.name, "qbo_tax_code_id": record_codes(source)[0]},
			"sales_template",
		)
		frappe.db.set_value("Sales Taxes and Charges Template", template, "disabled", 1)
		record = {**source, "Id": "QMS-OI20", "DocNumber": "QMS-OI20", "SyncToken": "90"}
		status = inbound.process(self.ctx, "Invoice", record)
		self.assertEqual(status, "Synced", self.row("Invoice", "QMS-OI20").reason)
		doc = frappe.get_doc("Sales Invoice", {"qbo_connection": self.connection.name, "qbo_id": "QMS-OI20"})
		self.assertFalse(doc.taxes_and_charges)
		self.assertEqual(
			flt(doc.total_taxes_and_charges), sum(flt(line["Amount"]) for line in tax_lines(record))
		)

	def test_a_voided_record_is_excluded_and_counted(self):
		"""Round 2 I4: the recorded voided invoice (QMS-H20) is Excluded with a reason, so no document
		posts and R1 still counts it."""
		record = next(
			r for r in self.data["history"]["records"]["Invoice"] if r.get("DocNumber") == "QMS-H20"
		)
		row = self.row("Invoice", record["Id"])
		self.assertEqual((row.status, row.reason), ("Excluded", "Voided in QuickBooks."))
		self.assertFalse(
			frappe.db.exists(
				"Sales Invoice", {"qbo_connection": self.connection.name, "qbo_id": record["Id"]}
			)
		)

	def test_a_payment_can_use_a_credit_that_was_open_on_the_opening_date(self):
		"""Round 2 B1: an opening credit memo is an opening Journal Entry. A later payment that uses it
		posts, leaves the credit part unallocated, and the customer's balance is right."""
		from erpnext.accounts.utils import get_balance_on

		from quickbooks_integration.migrate import opening_parties
		from quickbooks_integration.migrate.opening_base import OpeningContext

		customer = "3"
		party = self.row("Customer", customer).document_name
		opening = OpeningContext(
			self.connection,
			{
				**self.data,
				"receivable": [
					{
						"type": "Credit Memo",
						"type_id": "QMS-OC1",
						"party_id": customer,
						"open_balance": -30,
						"date": "2026-10-20",
					}
				],
				"payable": [],
			},
		)
		self.assertEqual(len(opening_parties.run(opening)), 1)
		invoice = self.copy_of("Invoice", "QMS-TEST-H02", Id="QMS-OC-INV", DocNumber="QMS-OC-INV")
		self.assertEqual(inbound.process(self.ctx, "Invoice", invoice), "Synced")
		before = get_balance_on(party_type="Customer", party=party, company=self.connection.company)
		payment = self.copy_of("Payment", "QMS-TEST-H04", Id="QMS-OC-PAY", TotalAmt=70)
		payment["Line"] = [
			{"Amount": 100, "LinkedTxn": [{"TxnId": "QMS-OC-INV", "TxnType": "Invoice"}]},
			{"Amount": 30, "LinkedTxn": [{"TxnId": "QMS-OC1", "TxnType": "CreditMemo"}]},
		]
		status = inbound.process(self.ctx, "Payment", payment)
		self.assertEqual(status, "Synced", self.row("Payment", "QMS-OC-PAY").reason)
		doc = frappe.get_doc("Payment Entry", self.row("Payment", "QMS-OC-PAY").document_name)
		self.assertEqual(
			[(r.reference_name, flt(r.allocated_amount)) for r in doc.references],
			[(self.row("Invoice", "QMS-OC-INV").document_name, 70)],
		)
		after = get_balance_on(party_type="Customer", party=party, company=self.connection.company)
		self.assertAlmostEqual(flt(before - after), 70, places=2)

	def test_a_vendor_goes_only_on_a_payable_line(self):
		"""Round 2 I2: the recorded card purchase with a vendor and an account line (142) posts the
		expense line with no party, so R3 does not count the expense as the vendor's balance."""
		record = next(r for r in self.data["history"]["records"]["Purchase"] if r["Id"] == "142")
		doc = frappe.get_doc("Journal Entry", self.row("Purchase", "142").document_name)
		self.assertEqual([r.party for r in doc.accounts if r.party], [])
		self.assertEqual(record["EntityRef"]["type"], "Vendor")

	def test_an_edit_held_counts_once(self):
		"""Round 2 N3: a second run of an edited record does not count a new review item."""
		record = self.copy_of("Invoice", "QMS-TEST-H02", SyncToken="9", PrivateNote="QMS-TEST-H02 edited")
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "In Review")
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "Skipped")

	def test_a_closed_period_goes_to_review(self):
		"""Round 2 N9 (SPEC 6.3): a record dated in a frozen ERPNext period goes to review."""
		frappe.db.set_value("Company", self.connection.company, "accounts_frozen_till_date", "2026-11-30")
		frappe.clear_document_cache("Company", self.connection.company)
		self.addCleanup(frappe.clear_document_cache, "Company", self.connection.company)
		record = self.copy_of("Invoice", "QMS-TEST-H02", Id="QMS-CLOSED", DocNumber="QMS-CLOSED")
		self.assertEqual(inbound.process(self.ctx, "Invoice", record), "In Review")
		self.assertEqual([i.category for i in self.items("QMS-CLOSED")], ["Closed Period"])
