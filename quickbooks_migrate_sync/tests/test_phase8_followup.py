"""Phase 9 starts with the follow-up items of phase 8 (docs/phase-reports/phase-8.md)."""

from types import SimpleNamespace
from unittest import mock

import frappe

from quickbooks_migrate_sync.mappers.outbound import lines
from quickbooks_migrate_sync.tests.outbound_case import OutboundTestCase

TAX, SHIP = "QMS VAT", "QMS Shipping"


def row(account, amount, idx):
	return frappe._dict(account_head=account, tax_amount=amount, idx=idx, included_in_print_rate=0)


class TestPhase8Followup(OutboundTestCase):
	def override(self, us: bool, taxes: list) -> list:
		"""The tax rows that reach the tax map read."""
		seen = []

		def tax_map_of(_ctx, _doc, _side, rows):
			seen.extend(rows)
			raise lines.OutboundReview(lines.TAX_NOT_MAPPED, "stop")

		ctx = SimpleNamespace(us=us, connection=frappe._dict(name="QMS"))
		doc = frappe._dict(taxes=taxes, taxes_and_charges=None)
		with (
			mock.patch.object(lines, "is_tax_account", side_effect=lambda account: account == TAX),
			mock.patch.object(lines, "tax_map_of", side_effect=tax_map_of),
			self.assertRaises(lines.OutboundReview),
		):
			lines.tax_override(ctx, doc, "Sales")
		return seen

	def test_follow_up_1_and_2_a_charge_row_of_0_is_no_tax_row(self):
		"""Follow-up 1 and 2: a charge row of 0 on an account that is not a tax account does not
		reach the tax map read, in the US and elsewhere; a tax row of 0 stays outside the US."""
		taxes = [row(TAX, 10, 1), row(SHIP, 0, 2)]
		self.assertEqual([r.idx for r in self.override(True, taxes)], [1])
		self.assertEqual([r.idx for r in self.override(False, taxes)], [1])
		self.assertEqual([r.idx for r in self.override(False, [row(TAX, 0, 1), row(SHIP, 0, 2)])], [1])

	def test_follow_up_3_a_rate_with_no_account_takes_its_template_row(self):
		"""Follow-up 3: a rate with no stored account (as in Generic) takes the account of its
		template row, so the push finds the rate. The real tax map of the code California, with the
		accounts removed from its rates."""
		from quickbooks_migrate_sync.mappers.outbound.region_tax import rate_of
		from quickbooks_migrate_sync.tests.outbound_case import CALIFORNIA

		template, account = self.sales_tax()
		tax_map = frappe.db.get_value(
			"QuickBooks Tax Map",
			{"connection": self.connection.name, "qbo_tax_code_id": CALIFORNIA},
			["qbo_rates", "sales_template"],
			as_dict=True,
		)
		rates = [r for r in frappe.parse_json(tax_map.qbo_rates) if r.get("side") == "Sales"]
		tax_map.qbo_rates = frappe.as_json([{k: v for k, v in r.items() if k != "account"} for r in rates])
		taxes = [frappe._dict(account_head=account, idx=1)]
		found = rate_of(tax_map, taxes, "Sales", "sales_template", frappe._dict(taxes_and_charges=template))
		self.assertEqual([r["id"] for r in found], [r["id"] for r in rates])
		self.assertEqual(found[0]["account"], account)

	def test_follow_up_4_an_open_item_of_another_gap_closes(self):
		"""Follow-up 4: the gap goes back to an amount that the user closed: the open item of the
		other amount closes."""
		from quickbooks_migrate_sync.migrate import opening_differences
		from quickbooks_migrate_sync.migrate.opening_base import OpeningContext

		ctx = OpeningContext(self.connection, {"trial_balance": {}, "opening_date": "2026-10-31"})
		filters = {"qbo_id": "ledger-difference-QMS-F4", "status": "Open"}
		opening_differences.report(ctx, "QMS-F4", "QMS Account", 12.5, 0, "Gap.")
		frappe.db.set_value(
			"QuickBooks Review Item",
			frappe.db.get_value("QuickBooks Review Item", filters),
			"status",
			"Ignored",
		)
		opening_differences.report(ctx, "QMS-F4", "QMS Account", 20, 0, "Gap.")
		self.assertTrue(frappe.db.exists("QuickBooks Review Item", filters))
		opening_differences.report(ctx, "QMS-F4", "QMS Account", 12.5, 0, "Gap.")
		self.assertFalse(frappe.db.exists("QuickBooks Review Item", filters))

	def test_follow_up_5_the_retry_through_the_hook_checks_is_counted(self):
		"""Follow-up 5: a retry of a row with no waiting operation runs the hook checks
		(`retry_push` to `handle`), and the push job that they queue carries `counted`."""
		from quickbooks_migrate_sync.engine import outbound, retry
		from quickbooks_migrate_sync.engine.outbound import row_of

		doc = self.submitted(self.sales_doc())
		row = row_of(self.connection.name, doc)
		row.db_set({"status": "Failed", "pending_operation": None, "retryable": 1})
		with mock.patch.object(outbound, "queue_job") as queue_job:
			retry.retry_push(row.name)
		self.assertTrue(queue_job.call_args.kwargs["counted"])
