"""Phase 10 starts with the follow-up items of phase 9 (docs/phase-reports/phase-9.md)."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.api.errors import QuickBooksAPIError
from quickbooks_integration.api.transport import Response, TransportError
from quickbooks_integration.engine import attachments
from quickbooks_integration.migrate.recurring import schedule_start


class TestPhase9Followup(IntegrationTestCase):
	def test_follow_up_1_a_yearly_schedule_keeps_its_month(self):
		"""Follow-up 1: a yearly schedule that names its month (MonthOfYear) runs in that month."""
		for month in ("March", "3"):
			start, fields = schedule_start(
				{"NextDate": "2026-11-09", "DayOfMonth": 15, "MonthOfYear": month}, "Yearly"
			)
			# The first document is 2027-03-15, so the start is one year before.
			self.assertEqual((str(start), fields), ("2026-03-15", {"repeat_on_day": 15}))
		start, _fields = schedule_start({"NextDate": "2026-11-09", "DayOfMonth": 20}, "Yearly")
		self.assertEqual(str(start), "2025-11-20")

	def test_follow_up_2_a_day_out_of_range_is_refused(self):
		"""Follow-up 2: a DayOfMonth outside 1 to 31 is refused with the value."""
		with self.assertRaises(frappe.ValidationError):
			schedule_start({"NextDate": "2026-11-09", "DayOfMonth": -1}, "Monthly")

	def test_follow_up_4_a_fault_of_every_row_stops_the_pull(self):
		"""Follow-up 4: a throttle or a network fault stops the pull and counts no try."""
		client = mock.MagicMock()
		for fault in (
			QuickBooksAPIError(Response(status=429, text="{}"), "GET"),
			TransportError("timeout", "slow"),
		):
			client.get.side_effect = fault
			with mock.patch.object(attachments.record_map, "find") as find, self.assertRaises(type(fault)):
				attachments.read_again(client, "QMS", "QMS-A")
			find.assert_not_called()


class TestPhase7FollowupTests(IntegrationTestCase):
	def test_phase7_follow_up_9_the_retry_goes_on_after_a_row_that_fails(self):
		"""Phase 7 follow-up 9 (closed in phase 10): the read of one row fails, its error stays on
		that row, and the retry of the next row still runs."""
		from quickbooks_integration.engine import retry

		rows = [
			frappe._dict(name="QMS-R1", qbo_entity="Invoice", qbo_id="1", retry_count=0),
			frappe._dict(name="QMS-R2", qbo_entity="Invoice", qbo_id="2", retry_count=0),
		]
		client = mock.MagicMock()
		client.get.side_effect = [TransportError("timeout", "slow"), {"Invoice": {"Id": "2"}}]
		with (
			mock.patch.object(retry.frappe, "get_all", return_value=rows),
			# A real Error Log loads its form with get_all, which gives the rows above.
			mock.patch.object(retry.frappe, "log_error") as log_error,
			mock.patch("quickbooks_integration.api.client.QuickBooksClient", return_value=client),
			mock.patch.object(retry.inbound, "process", return_value="Synced") as process,
			mock.patch.object(retry.MapperContext, "for_connection"),
		):
			self.assertEqual(retry.retry_connection(frappe._dict(name="QMS")), 2)
		self.assertEqual(client.get.call_count, 2)
		self.assertEqual(log_error.call_args.kwargs["reference_name"], "QMS-R1")
		self.assertEqual(process.call_args.args[2], {"Id": "2"})
