"""The fixes of phase 9 review round 3 (docs/phase-reports/phase-9.md, "Round 3")."""

from unittest import mock

import frappe
from frappe.utils import getdate

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.migrate.recurring import schedule_start
from quickbooks_migrate_sync.tests.outbound_case import CHECKING, OFFICE, OutboundTestCase


class TestPhase9Round3(OutboundTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_p9r3")
		self.addCleanup(frappe.db.rollback, save_point="qms_p9r3")

	def journal_template(self):
		"""A Journal Entry draft of 25 with a disabled Auto Repeat of this connection."""
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": "2026-11-20",
				"accounts": [
					{"account": self.account(OFFICE), "debit_in_account_currency": 25},
					{"account": self.account(CHECKING), "credit_in_account_currency": 25},
				],
			}
		).insert(ignore_permissions=True)
		repeat = frappe.get_doc(
			{
				"doctype": "Auto Repeat",
				"reference_doctype": "Journal Entry",
				"reference_document": entry.name,
				"frequency": "Monthly",
				"start_date": "2026-11-20",
				"disabled": 1,
			}
		).insert(ignore_permissions=True)
		record_map.store(
			self.connection.name,
			"RecurringTransaction",
			{"Id": "JournalEntry-QMS-J1"},
			"Synced",
			"Auto Repeat",
			repeat.name,
		)
		return repeat

	def test_the_final_move_lists_a_journal_entry_template(self):
		"""B1: a recurring journal is a Journal Entry draft, which has no grand_total. The Final
		Move list shows it with its total debit."""
		from quickbooks_migrate_sync.setup.final_move import final_state

		repeat = self.journal_template()
		rows = {r.name: r for r in final_state(self.connection)["auto_repeats"]}
		self.assertEqual(rows[repeat.name].total, 25)

	def test_a_month_end_schedule_keeps_its_day(self):
		"""Rounds 3 and 4: a schedule by months runs on the QBO DayOfMonth (else the day of the next
		date); a day past the end of a short month is its last day; the first document is the
		first such day on or after the QBO next date."""
		for schedule, first, second in (
			({"NextDate": "2027-03-31"}, "2027-03-31", "2027-04-30"),
			({"NextDate": "2026-11-30"}, "2026-11-30", "2026-12-30"),
			({"NextDate": "2027-01-30"}, "2027-01-30", "2027-02-28"),
			({"NextDate": "2026-11-09", "DayOfMonth": 1}, "2026-12-01", "2027-01-01"),
			({"NextDate": "2026-11-09", "DayOfMonth": 20}, "2026-11-20", "2026-12-20"),
		):
			start, fields = schedule_start(schedule, "Monthly")
			repeat = frappe.get_doc(
				{"doctype": "Auto Repeat", "frequency": "Monthly", "start_date": start, **fields}
			)
			date = repeat.get_next_schedule_date(start, for_full_schedule=True)
			self.assertEqual(str(getdate(date)), first, schedule)
			self.assertEqual(
				str(getdate(repeat.get_next_schedule_date(date, for_full_schedule=True))), second
			)

	def test_an_auth_fault_stops_the_pull_and_counts_no_try(self):
		"""Round 4 I2: an auth fault in the read again of a failed Attachable stops the pull and
		uses no try of the row."""
		from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
		from quickbooks_migrate_sync.api.transport import Response
		from quickbooks_migrate_sync.engine import attachments

		record_map.store(self.connection.name, "Attachable", {"Id": "QMS-AUTH"}, "Failed", reason="x")
		client = mock.MagicMock()
		client.get.side_effect = QuickBooksAPIError(Response(status=401, text="{}"), "GET")
		with self.assertRaises(QuickBooksAPIError):
			attachments.read_again(client, self.connection.name, "QMS-AUTH")
		self.assertEqual(self.row("Attachable", "QMS-AUTH").retry_count, 0)

	def test_a_file_that_is_a_link_is_excluded(self):
		"""Round 3 N5: a File that links to another site has no bytes; its row is Excluded."""
		from quickbooks_migrate_sync.engine import attachments_out
		from quickbooks_migrate_sync.engine.outbound import row_of

		doc = self.submitted(self.sales_doc())
		row_of(self.connection.name, doc).db_set(
			{"qbo_id": "619", "status": "Synced", "pending_operation": None}
		)
		with mock.patch.object(attachments_out, "enqueue_push"):
			file = frappe.get_doc(
				{
					"doctype": "File",
					"file_url": "https://example.invalid/qms.pdf",
					"file_name": "qms.pdf",
					"attached_to_doctype": doc.doctype,
					"attached_to_name": doc.name,
				}
			).insert(ignore_permissions=True)
		self.assertEqual(attachments_out.push_file(file.name, self.connection.name), "Excluded")

	def test_the_final_move_list_shows_a_type_that_the_user_cannot_read(self):
		"""Round 4 I1: with no read on a document type, the list still shows its rows, with no
		title or total."""
		from quickbooks_migrate_sync.setup import final_move

		repeat = self.journal_template()
		with mock.patch.object(final_move.frappe, "has_permission", return_value=False):
			rows = {r.name: r for r in final_move.final_state(self.connection)["auto_repeats"]}
		self.assertEqual(
			(rows[repeat.name].total, rows[repeat.name].title), (None, repeat.reference_document)
		)
