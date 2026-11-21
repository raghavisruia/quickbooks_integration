"""The review page actions (P6-S15) and the Accounts Manager limit (P6-S18), on the recorded history.

The recorded invoice QMS-H19 (a negative quantity line) is in review after the history import.
The "Try again" test makes a review item from a copy of a recorded invoice with its tax code
unmapped, then maps the code. The docstrings say so.
"""

import copy

import frappe
from frappe.tests.classes.context_managers import set_user
from frappe.utils import flt

from quickbooks_migrate_sync.engine import inbound, review_actions, review_retry
from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.tests.test_history import HistoryTestCase
from quickbooks_migrate_sync.tests.utils import READER_USER, ensure_user


class TestReviewActions(HistoryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_review_actions")
		self.addCleanup(frappe.db.rollback, save_point="qms_review_actions")

	def item(self, qbo_id: str):
		return frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": qbo_id, "status": "Open"}
		)

	def negative_invoice(self) -> str:
		return next(
			r["Id"] for r in self.data["history"]["records"]["Invoice"] if r.get("DocNumber") == "QMS-H19"
		)

	def assert_recorded(self, name: str, action: str, status: str = "Resolved"):
		item = frappe.get_doc("QuickBooks Review Item", name)
		self.assertEqual(
			(item.status, item.action_taken, item.resolved_by), (status, action, frappe.session.user)
		)
		self.assertTrue(item.resolved_on)

	def test_p6_s15_post_as_journal_entry(self):
		"""P6-S15: the item's amounts post as a Journal Entry; the receivable line keeps the customer."""
		qbo_id = self.negative_invoice()
		item = self.item(qbo_id)
		result = review_actions.act(item.name, review_actions.POST_JOURNAL)
		entry = frappe.get_doc("Journal Entry", result["document"])
		party = next(r for r in entry.accounts if r.party)
		self.assertEqual((entry.docstatus, flt(party.debit_in_account_currency)), (1, 80))
		self.assertEqual(str(entry.posting_date), "2026-11-18")
		self.assertEqual(
			(self.row("Invoice", qbo_id).status, self.row("Invoice", qbo_id).document_name),
			("Synced", entry.name),
		)
		self.assert_recorded(item.name, review_actions.POST_JOURNAL)

	def test_p6_s15_link_to_an_existing_document(self):
		"""P6-S15: the record maps to a document that the user made by hand. A document that another
		record holds is refused with a message."""
		qbo_id = self.negative_invoice()
		item = self.item(qbo_id)
		held = self.row("Invoice", "146").document_name
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(item.name, review_actions.LINK, doctype="Sales Invoice", docname=held)
		company = self.connection.company
		receivable = self.row("Account", "84").document_name
		income = self.row("Account", "1").document_name
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": "2026-11-18",
				"accounts": [
					{
						"account": receivable,
						"party_type": "Customer",
						"party": self.row("Customer", "6").document_name,
						"debit_in_account_currency": 80,
					},
					{"account": income, "credit_in_account_currency": 80},
				],
			}
		).insert()
		entry.submit()
		review_actions.act(item.name, review_actions.LINK, doctype="Journal Entry", docname=entry.name)
		self.assertEqual(self.row("Invoice", qbo_id).document_name, entry.name)
		self.assert_recorded(item.name, review_actions.LINK)

	def test_p6_s15_ignore_with_a_reason(self):
		"""P6-S15: a reason is required; the item is Ignored and the record Excluded with the reason."""
		item = self.item(self.negative_invoice())
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(item.name, review_actions.IGNORE, reason=" ")
		review_actions.act(item.name, review_actions.IGNORE, reason="Entered by hand")
		self.assertEqual(
			(
				self.row("Invoice", self.negative_invoice()).status,
				self.row("Invoice", self.negative_invoice()).reason,
			),
			("Excluded", "Entered by hand"),
		)
		self.assert_recorded(item.name, review_actions.IGNORE, "Ignored")

	def test_p6_s15_try_again(self):
		"""P6-S15 (a changed copy): an invoice in review for its unmapped tax code posts on "Try again"
		after the user maps the code."""
		record = copy.deepcopy(
			next(r for r in self.data["history"]["records"]["Invoice"] if r.get("DocNumber") == "QMS-H01")
		)
		record.update({"Id": "QMS-TRY", "DocNumber": "QMS-TRY"})
		code = record["TxnTaxDetail"]["TxnTaxCodeRef"]["value"]
		tax_map = frappe.db.get_value(
			"QuickBooks Tax Map", {"connection": self.connection.name, "qbo_tax_code_id": code}
		)
		frappe.db.set_value("QuickBooks Tax Map", tax_map, "status", "Needs Mapping")
		self.assertEqual(
			inbound.process(MapperContext.for_connection(self.connection), "Invoice", record), "In Review"
		)
		frappe.db.set_value("QuickBooks Tax Map", tax_map, "status", "Mapped")
		self.transport.add(
			"GET",
			f"v3/company/{self.connection.realm_id}/invoice/QMS-TRY",
			200,
			{"Invoice": record},
			query={"minorversion": "75"},
		)
		item = self.item("QMS-TRY")
		review_actions.act(item.name, review_actions.TRY_AGAIN)
		self.assertEqual(self.row("Invoice", "QMS-TRY").status, "Synced")
		self.assert_recorded(item.name, review_actions.TRY_AGAIN)

	def test_p6_s18_an_accounts_manager_reads_but_cannot_act(self):
		"""P6-S18: an Accounts Manager reads the review items and cannot run an action, also in bulk."""
		ensure_user(READER_USER, ["Accounts Manager"])
		item = self.item(self.negative_invoice())
		with set_user(READER_USER):
			self.assertTrue(frappe.get_list("QuickBooks Review Item", filters={"name": item.name}))
			with self.assertRaises(frappe.PermissionError):
				review_actions.act(item.name, review_actions.IGNORE, reason="no")
			with self.assertRaises(frappe.PermissionError):
				review_actions.act_many([item.name], review_actions.IGNORE, reason="no")
		self.assertEqual(frappe.db.get_value("QuickBooks Review Item", item.name, "status"), "Open")

	def test_link_refuses_a_draft_or_a_document_of_the_wrong_type(self):
		"""Round 2 issue 3: "Link to an existing document" accepts only a submitted document of the
		company, with a doctype that fits the entity."""
		item = self.item(self.negative_invoice())
		draft = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": "2026-11-18",
				"accounts": [
					{"account": self.row("Account", "15").document_name, "debit_in_account_currency": 5},
					{"account": self.row("Account", "35").document_name, "credit_in_account_currency": 5},
				],
			}
		).insert()
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(item.name, review_actions.LINK, doctype="Journal Entry", docname=draft.name)
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(
				item.name,
				review_actions.LINK,
				doctype="Customer",
				docname=self.row("Customer", "6").document_name,
			)

	def test_post_as_journal_entry_posts_an_opening_item(self):
		"""Round 2 issue 4: an opening item (its party amount and account) posts against the temporary
		opening account, on the opening date, as an opening entry."""
		from quickbooks_migrate_sync.engine.review import send_to_review

		account = self.row("Account", "84").document_name
		party = self.row("Customer", "6").document_name
		detail = {"party_type": "Customer", "party": party, "account": account, "amount": 25}
		name = send_to_review(
			self.connection.name, "Invoice", "QMS-OPEN-ITEM", "Opening invoice could not post", 25, detail
		)
		result = review_actions.act(name, review_actions.POST_JOURNAL)
		entry = frappe.get_doc("Journal Entry", result["document"])
		self.assertEqual(
			(entry.is_opening, str(entry.posting_date)), ("Yes", str(self.connection.opening_date))
		)
		temp = next(r for r in entry.accounts if r.account == self.connection.temporary_opening_account)
		self.assertEqual(flt(temp.credit_in_account_currency), 25)

	def test_a_bulk_action_runs_as_a_job(self):
		"""Round 2 issue 5: a bulk action checks each row, then queues the work as a job."""
		item = self.item(self.negative_invoice())
		self.assertEqual(
			review_actions.act_many([item.name], review_actions.IGNORE, reason="bulk"), {"queued": 1}
		)
		self.assertEqual(
			review_retry.run_many([item.name], review_actions.IGNORE, reason="bulk")[0]["status"], "Ignored"
		)
