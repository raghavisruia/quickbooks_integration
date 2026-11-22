"""The follow-up items of the phase 10 report, corrected at the start of phase 11."""

from unittest import mock

import frappe

from quickbooks_integration.tests.utils import ReplayTestCase, make_connection

STAMP = "2026-11-20T10:00:00-08:00"


def cdc_answer(rows: list[dict]) -> dict:
	return {"CDCResponse": [{"QueryResponse": [{"Invoice": rows}]}], "time": STAMP}


def draft(doc):
	"""Insert a draft with no ERPNext checks: the test needs only its stored accounts."""
	doc.flags.update({"ignore_validate": True, "ignore_mandatory": True, "ignore_links": True})
	doc.insert()
	return doc


class TestPhase11FollowUp(ReplayTestCase):
	def test_phase10_follow_up_1_2_the_deletes_after_a_cut_answer_are_paged_and_win(self):
		"""Phase 10 follow-up 1 and 2: after a cut CDC answer, the delete read goes on page by page.
		A delete of a new ID with a later time comes back with the status Deleted."""
		from quickbooks_integration.api import cdc

		full = cdc_answer([{"Id": str(n), "MetaData": {"LastUpdatedTime": STAMP}} for n in range(1000)])
		page_time = "2026-11-20T10:05:00-08:00"
		# The first delete page is full: 999 updates and one delete, all at a later time.
		first_page = cdc_answer(
			[{"Id": str(2000 + n), "MetaData": {"LastUpdatedTime": page_time}} for n in range(999)]
			+ [{"Id": "1500", "status": "Deleted", "MetaData": {"LastUpdatedTime": page_time}}]
		)
		later = "2026-11-20T10:09:00-08:00"
		second_page = cdc_answer(
			[
				{"Id": "1501", "status": "Deleted", "MetaData": {"LastUpdatedTime": later}},
				# The full answer holds ID 7 too; the later delete wins.
				{"Id": "7", "status": "Deleted", "MetaData": {"LastUpdatedTime": later}},
			]
		)
		client = mock.MagicMock()
		client.cdc.side_effect = [full, full, first_page, second_page]
		with mock.patch.object(cdc, "query_where", return_value=[]):
			changes, _time = cdc.read_changes(client, ["Invoice"], "2026-11-19T00:00:00-08:00")
		rows = {r["Id"]: r for r in changes["Invoice"]}
		for deleted in ("1500", "1501", "7"):
			self.assertEqual(rows[deleted].get("status"), "Deleted", deleted)
		# The second page starts at the newest time of the first page.
		self.assertEqual(client.cdc.call_args_list[-1].args[1], page_time)
		# Only the deletes of the later pages are kept: the query covers the updates.
		self.assertNotIn("2000", rows)

	def test_phase10_follow_up_3_the_journal_account_comes_from_the_line_of_the_payment_party(self):
		"""Phase 10 follow-up 3: a payment that pays a journal takes the account of the journal line
		of its own party, not of the first party line."""
		from quickbooks_integration.mappers.transactions.payments import invoice_account

		company = frappe.get_all("Company", pluck="name", order_by="creation asc", limit=1)[0]
		debtors = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Receivable", "is_group": 0}, "name"
		)
		parent = frappe.db.get_value("Account", debtors, "parent_account")
		second = frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": "QMS-TEST Second Debtors",
				"company": company,
				"parent_account": parent,
				"account_type": "Receivable",
			}
		).insert()
		customers = frappe.get_all("Customer", pluck="name", order_by="creation asc", limit=2)
		self.assertEqual(len(customers), 2, "the site has two customers")
		first_party, payer = customers
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": "2026-11-20",
				"accounts": [
					{
						"account": debtors,
						"party_type": "Customer",
						"party": first_party,
						"debit_in_account_currency": 10,
					},
					{
						"account": second.name,
						"party_type": "Customer",
						"party": payer,
						"debit_in_account_currency": 5,
					},
					{
						"account": debtors,
						"credit_in_account_currency": 15,
						"party_type": "Customer",
						"party": first_party,
					},
				],
			}
		)
		draft(entry)
		invoice = draft(
			frappe.get_doc(
				{
					"doctype": "Sales Invoice",
					"company": company,
					"customer": payer,
					"debit_to": second.name,
					"posting_date": "2026-11-20",
				}
			)
		)
		refs = [("Sales Invoice", invoice.name, 5), ("Journal Entry", entry.name, 5)]
		# Before the fix, the first party line (the other customer, on the first account) made two
		# accounts, and the payment went to review.
		self.assertEqual(invoice_account(refs, "Customer", payer), second.name)

	def test_phase10_follow_up_4_the_push_guard_keeps_a_conflict_row(self):
		"""Phase 10 follow-up 4: a row in Conflict with a waiting change is not pushed; it waits for
		the user's decision, and no QBO call goes out."""
		from quickbooks_integration.engine.push import push_locked

		connection = make_connection("9800000000001101")
		connection.db_set({"migration_complete": 1, "reconciled": 1, "mode": "Two-way Sync"})
		customer = frappe.get_all("Customer", pluck="name", limit=1)[0]
		row = frappe.get_doc(
			{
				"doctype": "QuickBooks Record Map",
				"connection": connection.name,
				"qbo_entity": "Customer",
				"qbo_id": "77",
				"document_type": "Customer",
				"document_name": customer,
				"origin": "ERPNext",
				"status": "Conflict",
				"pending_operation": "update",
			}
		).insert()
		self.assertEqual(push_locked(row.name, "update", True), "Conflict")
		row.reload()
		self.assertEqual(row.status, "Conflict")
		self.assertEqual(row.pending_operation, "update")
		self.assertEqual(self.transport.count(), 0)
