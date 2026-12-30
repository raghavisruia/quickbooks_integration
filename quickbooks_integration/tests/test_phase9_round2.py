"""The fixes of phase 9 review round 2 (docs/phase-reports/phase-9.md, "Round 2")."""

from pathlib import Path
from unittest import mock

import frappe

from quickbooks_integration.api.errors import QuickBooksAPIError
from quickbooks_integration.api.transport import Response
from quickbooks_integration.engine import attachments, attachments_out, record_map
from quickbooks_integration.engine.registry import MapperEntry
from quickbooks_integration.migrate import extras, recurring
from quickbooks_integration.tests.outbound_case import OutboundTestCase

SCHEDULE = {"IntervalType": "Monthly", "NumInterval": 1, "NextDate": "2026-12-01"}


def submitting_mapper(ctx, record):
	"""A mapper that submits its document, as the Transfer mapper does."""
	return frappe._dict(doctype="Payment Entry", name="QMS-PE", docstatus=1)


class TestPhase9Round2(OutboundTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_p9r2")
		self.addCleanup(frappe.db.rollback, save_point="qms_p9r2")

	def test_a_template_whose_mapper_submits_goes_to_review(self):
		"""B1: a recurring Transfer (a mapper that submits) does not stay as a posted document with
		an Auto Repeat; the template goes to review, and the savepoint takes the document back."""
		entry = MapperEntry(
			entity="Transfer",
			doctype="Payment Entry",
			kind="transaction",
			module="quickbooks_integration.tests.test_phase9_round2.submitting_mapper",
		)
		record = {"Id": "QMS-T1", "RecurringInfo": {"ScheduleInfo": SCHEDULE}}
		with (
			mock.patch.object(recurring.registry, "get", return_value=entry),
			self.assertRaises(frappe.ValidationError),
		):
			recurring.post_template(frappe._dict(connection=self.connection), "Transfer", record)

	def test_an_inactive_template_is_excluded(self):
		"""Nit 2: QBO does not run an inactive template, so it gets an Excluded row and no draft."""
		record = {"Id": "QMS-R3", "RecurringInfo": {"Active": False, "ScheduleInfo": SCHEDULE}}
		ctx = frappe._dict(connection=self.connection, data={"extras": {"recurring": [{"Bill": record}]}})
		with mock.patch.object(recurring, "post_template") as post:
			recurring.run(ctx)
		post.assert_not_called()
		self.assertEqual(self.row("RecurringTransaction", "Bill-QMS-R3").status, "Excluded")

	def test_the_first_pull_mark_is_written_in_the_job(self):
		"""Issue 1: the last opening job writes the first pull mark in its own transaction."""
		from quickbooks_integration.migrate import opening_jobs
		from quickbooks_integration.migrate.opening import STEP_NAMES

		data = {"read_at": "2026-11-20 10:00:00", "opening_date": "2026-10-31"}
		frappe.cache.set_value(f"qbo_opening_data:{self.connection.name}", data)
		self.addCleanup(frappe.cache.delete_value, f"qbo_opening_data:{self.connection.name}")
		with mock.patch("quickbooks_integration.migrate.opening.run_step", return_value=(None, False)):
			opening_jobs.opening_job(self.connection.name, step=len(STEP_NAMES) - 1)
		self.assertEqual(
			frappe.db.get_default(attachments.PULL_KEY.format(self.connection.name)), "2026-11-20 10:00:00"
		)
		self.assertEqual(
			frappe.cache.get_value(f"qbo_opening_data:{self.connection.name}"),
			data,
			"the reconciliation reads the data that the migration read",
		)

	def test_a_deleted_attachable_does_not_stop_the_pull(self):
		"""Issue 2: a failed Attachable that QBO deleted gets an Excluded row; the pull goes on."""
		record_map.store(self.connection.name, "Attachable", {"Id": "QMS-GONE"}, "Failed", reason="x")
		client = mock.MagicMock()
		fault = {"Fault": {"Error": [{"code": "610", "Message": "Object Not Found"}]}}
		client.get.side_effect = QuickBooksAPIError(Response(status=400, text=frappe.as_json(fault)), "GET")
		self.assertIsNone(attachments.read_again(client, self.connection.name, "QMS-GONE"))
		self.assertEqual(self.row("Attachable", "QMS-GONE").status, "Excluded")

	def test_an_outbound_file_keeps_its_bytes(self):
		"""Issue 3: the push sends the raw bytes of a text file, also with a byte order mark."""
		content = b"\xef\xbb\xbfQMS;caf\xe9\n"
		doc = self.submitted(self.sales_doc())
		from quickbooks_integration.engine.outbound import row_of

		row_of(self.connection.name, doc).db_set(
			{"qbo_id": "619", "status": "Synced", "pending_operation": None}
		)
		with mock.patch.object(attachments_out, "enqueue_push"):
			file = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": "qms-bom.txt",
					"attached_to_doctype": doc.doctype,
					"attached_to_name": doc.name,
					"is_private": 1,
					"content": content,
				}
			).insert(ignore_permissions=True)
		self.assertEqual(Path(file.get_full_path()).read_bytes(), content)
		with mock.patch(
			"quickbooks_integration.api.attachments.upload", return_value={"Id": "QMS-UP"}
		) as upload:
			attachments_out.push_file(file.name, self.connection.name)
		self.assertEqual(upload.call_args.args[5], content)

	def test_the_extras_step_runs_in_slices(self):
		"""Issue 4: the step imports at most one slice of attachments, and says that more wait."""
		ctx = frappe._dict(connection=self.connection, data={"extras": {}})
		records = [{"Id": "QMS-S1"}, {"Id": "QMS-S2"}]
		with (
			mock.patch("quickbooks_integration.api.attachments.attachables_of", return_value=records),
			mock.patch("quickbooks_integration.api.client.QuickBooksClient"),
			mock.patch("quickbooks_integration.engine.attachments.import_all", return_value={}) as import_all,
		):
			extras.run(ctx, 1)
		self.assertEqual(import_all.call_args.args[1], [{"Id": "QMS-S1"}])
		self.assertTrue(ctx.more)

	def test_a_budget_item_links_to_no_posting(self):
		"""Nit 7: a review item of a budget or a template refuses the link action."""
		from quickbooks_integration.engine import review_actions
		from quickbooks_integration.engine.review import send_to_review

		name = send_to_review(self.connection.name, "Budget", "QMS-B9", "x", 0, {"scope": "budget"})
		item = frappe.get_doc("QuickBooks Review Item", name)
		journal = frappe.db.get_value("Journal Entry", {"docstatus": 1})
		with self.assertRaises(frappe.ValidationError):
			review_actions.link(item, "Journal Entry", journal or "QMS-JE")
