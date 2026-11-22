"""The fixes of phase 9 review round 1 (docs/phase-reports/phase-9.md, "Round 1")."""

from pathlib import Path
from unittest import mock

import frappe

from quickbooks_migrate_sync.api import attachments as api
from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
from quickbooks_migrate_sync.api.transport import Response
from quickbooks_migrate_sync.engine import attachments, attachments_out, record_map
from quickbooks_migrate_sync.migrate import budgets, recurring
from quickbooks_migrate_sync.tests.outbound_case import OutboundTestCase
from quickbooks_migrate_sync.tests.redaction import SECRET_MARKERS
from quickbooks_migrate_sync.tests.replay import FIXTURES_DIR


class TestPhase9Round1(OutboundTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_p9r1")
		self.addCleanup(frappe.db.rollback, save_point="qms_p9r1")

	def test_no_fixture_holds_a_signed_link(self):
		"""B1: no recorded fixture holds the signed query of an Intuit link (SPEC 1 rule 8)."""
		for path in Path(FIXTURES_DIR).rglob("*.json"):
			text = path.read_text()
			for marker in SECRET_MARKERS:
				self.assertNotIn(marker, text, f"{path.name} holds {marker}")

	def test_an_expired_link_gets_one_fresh_read(self):
		"""B2: a download link that expired (HTTP 403) gets one fresh read of the Attachable."""
		record = {"Id": "QMS-A1", "TempDownloadUri": "https://example.invalid/old"}
		fresh = {"Id": "QMS-A1", "TempDownloadUri": "https://example.invalid/new"}
		client = mock.MagicMock()
		client.get.return_value = {"Attachable": fresh}
		expired = QuickBooksAPIError(Response(status=403, text="expired"), "GET attachment")
		with mock.patch.object(api, "download", side_effect=[expired, b"QMS bytes"]) as download:
			self.assertEqual(attachments.download(self.connection, record, client), b"QMS bytes")
		client.get.assert_called_once_with("Attachable", "QMS-A1")
		self.assertEqual(download.call_args.args[0], fresh)

	def test_the_daily_pull_tries_the_failed_rows_again(self):
		"""I1: the pull reads each failed inbound Attachable again by its ID and queues each failed
		outbound file again; a row with MAX_TRIES tries stays."""
		record_map.store(self.connection.name, "Attachable", {"Id": "QMS-IN"}, "Failed", reason="x")
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "qms-f1.txt", "content": b"QMS", "is_private": 1}
		).insert(ignore_permissions=True)
		row = record_map.store(
			self.connection.name, "Attachable", {"Id": "file-QMS"}, "Failed", "File", file.name, "x"
		)
		row.db_set("origin", "ERPNext")
		old = record_map.store(self.connection.name, "Attachable", {"Id": "QMS-OLD"}, "Failed", reason="x")
		old.db_set("retry_count", attachments.MAX_TRIES)
		client = mock.MagicMock()
		client.get.return_value = {"Attachable": {"Id": "QMS-IN"}}
		with (
			mock.patch("quickbooks_migrate_sync.api.client.QuickBooksClient", return_value=client),
			mock.patch.object(api, "attachables_of", return_value=[]),
			mock.patch.object(attachments_out, "enqueue_push") as enqueue,
			mock.patch.object(attachments, "import_all", return_value={}) as import_all,
		):
			attachments.pull(self.connection.name)
		client.get.assert_called_once_with("Attachable", "QMS-IN")
		enqueue.assert_called_once_with(file.name, self.connection.name)
		self.assertEqual([r["Id"] for r in import_all.call_args.args[1]], ["QMS-IN"])

	def test_one_account_that_cannot_post_goes_to_review_alone(self):
		"""I3 and I5: an account whose Budget fails goes to review on its own, and the other
		account goes on. A second run skips the account in review, and an ignored (Excluded) budget
		stays as it is."""
		budget = {
			"Id": "QMS-B1",
			"Name": "QMS budget",
			"Active": True,
			"BudgetType": "ProfitAndLoss",
			"StartDate": "2026-01-01",
			"EndDate": "2026-12-31",
			"BudgetDetail": [
				{"BudgetDate": "2026-01-01", "Amount": 10, "AccountRef": {"value": "A"}},
				{"BudgetDate": "2026-01-01", "Amount": 20, "AccountRef": {"value": "B"}},
			],
		}
		ctx = frappe._dict(connection=self.connection, data={"extras": {"budgets": [budget]}}, counts={})

		def make(_ctx, _budget, account, *_rest):
			if account == "A":
				raise frappe.ValidationError("Spending is over the budget.")
			# A line with no amount makes no Budget, so the account stays open for a second run.
			return None

		with (
			mock.patch.object(budgets, "fiscal_years", return_value=("2026", "2026")),
			mock.patch.object(budgets, "make", side_effect=make) as made,
		):
			self.assertEqual(budgets.run(ctx), [])
			self.assertEqual(self.row("Budget", "QMS-B1:A:").status, "In Review")
			self.assertIsNone(self.row("Budget", "QMS-B1:B:"))
			self.assertEqual(ctx.counts["In Review"], 1)
			# The second run tries B only: A is in review.
			budgets.run(ctx)
			self.assertEqual([c.args[2] for c in made.call_args_list], ["A", "B", "B"])
			record_map.store(self.connection.name, "Budget", {"Id": "QMS-B1"}, "Excluded", reason="ignored")
			budgets.run(ctx)
			self.assertEqual(made.call_count, 3)

	def test_a_schedule_by_weekday_or_with_a_count_goes_to_review(self):
		"""I4: a schedule with DaysOfWeek, WeekOfMonth, DayOfWeek, or MaxOccurrences has no Auto
		Repeat form, so the template goes to review."""
		for key, value in (("DaysOfWeek", ["Monday"]), ("WeekOfMonth", "First"), ("MaxOccurrences", 6)):
			record = {
				"Id": "QMS-R1",
				"RecurringInfo": {"ScheduleInfo": {"IntervalType": "Monthly", "NumInterval": 1, key: value}},
			}
			with self.assertRaises(frappe.ValidationError):
				recurring.post_template(frappe._dict(connection=self.connection), "Bill", record)

	def test_an_ignored_template_stays_ignored(self):
		"""I5: a template whose row the user ignored (Excluded) does not post on a second run."""
		record = {"Id": "QMS-R2", "RecurringInfo": {"ScheduleInfo": {"IntervalType": "Monthly"}}}
		record_map.store(
			self.connection.name, "RecurringTransaction", {"Id": "Bill-QMS-R2"}, "Excluded", reason="x"
		)
		ctx = frappe._dict(connection=self.connection, data={"extras": {"recurring": [{"Bill": record}]}})
		with mock.patch.object(recurring, "post_template") as post:
			self.assertEqual(recurring.run(ctx), [])
		post.assert_not_called()
