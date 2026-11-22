"""Phase 8 review round 1: the retry count on a lock miss, a ledger entry that fails, and the journal
action of a difference item."""

from unittest import mock

import frappe

from quickbooks_migrate_sync.engine import push, review_actions
from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.tests.outbound_case import OutboundTestCase


class TestPhase8Round1(OutboundTestCase):
	def test_a_lock_miss_is_no_retry(self):
		"""Round 1 I1: a retry that cannot take the sync lock does not use up a retry; another push
		does not change the count."""
		doc = self.submitted(self.sales_doc())
		row = row_of(self.connection.name, doc)
		# The retry job counted one try and says so (round 3: `counted`).
		row.db_set({"retry_count": 1, "status": "Failed"})
		with mock.patch("quickbooks_migrate_sync.engine.monitor.wait_for_lock", return_value=None):
			self.assertEqual(push.push(row.name, "create", connection_name=self.connection.name), "Failed")
			row.reload()
			self.assertEqual(row.retry_count, 1)
			push.push(row.name, "create", connection_name=self.connection.name, counted=True)
		row.reload()
		self.assertEqual((row.retry_count, row.retryable), (0, 1))

	def test_a_ledger_entry_that_fails_goes_to_review(self):
		"""Round 1 I2: an error of one ledger entry sends it to review with its date; the import goes on."""
		from quickbooks_migrate_sync.migrate import history_ledger
		from quickbooks_migrate_sync.migrate.opening_base import OpeningContext

		entry = {
			"account": "35",
			"date": "2026-11-04",
			"type": "Sales Tax Payment",
			"txn_id": "QMS-1",
			"memo": "",
			"amount": -10,
		}
		ctx = OpeningContext(
			self.connection,
			{"history": {"ledger_entries": [entry]}, "trial_balance": {}, "opening_date": "2026-10-31"},
		)
		with (
			mock.patch.object(history_ledger, "item_start", side_effect=RuntimeError("boom")),
			mock.patch.object(history_ledger, "ITEM_STARTS", ("Sales Tax Payment",)),
		):
			self.assertEqual(history_ledger.run(ctx), 1)
		detail = frappe.parse_json(
			frappe.db.get_value(
				"QuickBooks Review Item",
				{"connection": self.connection.name, "qbo_entity": "LedgerEntry"},
				"detail",
			)
		)
		self.assertEqual(detail["date"], "2026-11-04")

	def test_a_difference_item_refuses_the_journal_action(self):
		"""Round 1 I3: "Post as Journal Entry" refuses a difference inside QBO, with the reason."""
		item = frappe.get_doc(
			{
				"doctype": "QuickBooks Review Item",
				"connection": self.connection.name,
				"direction": "Inbound",
				"category": "Total Mismatch",
				"status": "Open",
				"summary": "Difference",
				"qbo_entity": "Account",
				"qbo_id": "ledger-difference-QMS",
				"detail": frappe.as_json({"accounts": {"A": 1}, "ledger_difference": 1}),
			}
		).insert()
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(item.name, review_actions.POST_JOURNAL)

	def test_round2_the_rate_fit_uses_the_net_amounts_and_can_refuse(self):
		"""Round 2 I1: the rate fit sums the net amount of each row; with no fitting rate it stops."""
		from types import SimpleNamespace

		from quickbooks_migrate_sync.migrate.opening_invoices import fit_rate

		doc = SimpleNamespace(
			conversion_rate=0.5,
			plc_conversion_rate=0.5,
			items=[SimpleNamespace(net_amount=100.0, amount=120.0)],
		)
		fit_rate(doc, 50.0)
		self.assertEqual(doc.conversion_rate, 0.5)
		with self.assertRaises(frappe.ValidationError):
			fit_rate(doc, 70.0)

	def test_round2_a_us_company_set_to_generic_keeps_the_us_facts(self):
		"""Round 2 I3: the facts of QBO itself come from the country, also under the Generic module."""
		from quickbooks_migrate_sync.mappers.outbound.refs import OutboundContext
		from quickbooks_migrate_sync.regions.base import limited

		connection = frappe._dict(name=self.connection.name, country="US", region_module="Generic")
		self.assertFalse(limited(connection, "InventoryAdjustment"))
		self.assertTrue(OutboundContext.for_doc(connection, frappe._dict()).us)
		self.assertTrue(limited(frappe._dict(country="GB", region_module="Generic"), "InventoryAdjustment"))

	def test_round2_a_closed_gap_item_stays_closed(self):
		"""Round 2 I5: after the user closed the item of a gap, a second run with the same gap opens
		no new item."""
		from quickbooks_migrate_sync.migrate import opening_differences
		from quickbooks_migrate_sync.migrate.opening_base import OpeningContext

		ctx = OpeningContext(self.connection, {"trial_balance": {}, "opening_date": "2026-10-31"})
		opening_differences.report(ctx, "QMS-ACC", "QMS Account", 12.5, 0, "Gap.")
		name = frappe.db.get_value(
			"QuickBooks Review Item", {"qbo_id": "ledger-difference-QMS-ACC", "status": "Open"}
		)
		frappe.db.set_value("QuickBooks Review Item", name, "status", "Ignored")
		opening_differences.report(ctx, "QMS-ACC", "QMS Account", 12.5, 0, "Gap.")
		self.assertFalse(
			frappe.db.exists(
				"QuickBooks Review Item", {"qbo_id": "ledger-difference-QMS-ACC", "status": "Open"}
			)
		)

	def test_round3_a_gap_that_the_app_closed_opens_again(self):
		"""Round 3 I3: an item that the app closed (no gap on a later run) does not hold back the
		same gap on a third run."""
		from quickbooks_migrate_sync.migrate import opening_differences
		from quickbooks_migrate_sync.migrate.opening_base import OpeningContext

		ctx = OpeningContext(self.connection, {"trial_balance": {}, "opening_date": "2026-10-31"})
		filters = {"qbo_id": "ledger-difference-QMS-ACC2", "status": "Open"}
		opening_differences.report(ctx, "QMS-ACC2", "QMS Account", 12.5, 0, "Gap.")
		opening_differences.report(ctx, "QMS-ACC2", "QMS Account", 0, 0, "Gap.")
		self.assertFalse(frappe.db.exists("QuickBooks Review Item", filters))
		opening_differences.report(ctx, "QMS-ACC2", "QMS Account", 12.5, 0, "Gap.")
		self.assertTrue(frappe.db.exists("QuickBooks Review Item", filters))

	def test_round3_rates_match_by_position_when_the_accounts_agree(self):
		"""Round 3 I1: two rates on one account match by their place in the template."""
		from quickbooks_migrate_sync.mappers.outbound.region_tax import rate_of

		rates = [
			{"id": "R1", "side": "Sales", "account": "VAT"},
			{"id": "R2", "side": "Sales", "account": "VAT"},
		]
		tax_map = frappe._dict(qbo_rates=frappe.as_json(rates), sales_template="T")
		taxes = [frappe._dict(account_head="VAT", idx=1), frappe._dict(account_head="VAT", idx=2)]
		doc = frappe._dict(taxes_and_charges="T")
		self.assertEqual(
			[r["id"] for r in rate_of(tax_map, taxes, "Sales", "sales_template", doc)], ["R1", "R2"]
		)

	def test_round3_the_start_of_another_item_does_not_block_an_item_start(self):
		"""Round 3 I4: two item starts on one stock account do not block each other; another
		ledger-only entry on that account does."""
		from types import SimpleNamespace

		from quickbooks_migrate_sync.migrate.history_ledger import other_stock_entries

		def entry(kind, memo):
			return {"account": "S", "type": kind, "memo": memo, "amount": 10}

		own = [entry("Inventory Starting Value", "Opening inventory for A")]
		other = entry("Inventory Starting Value", "Opening inventory for B")
		ctx = SimpleNamespace(mapped=lambda _entity, _id: "QMS Stock")
		with mock.patch(
			"quickbooks_migrate_sync.mappers.masters.account.ledger_for", side_effect=lambda account: account
		):
			history = {"ledger_entries": [*own, other]}
			self.assertFalse(other_stock_entries(ctx, own, "QMS Stock", history))
			history["ledger_entries"].append(entry("Tax Adjustment", ""))
			self.assertTrue(other_stock_entries(ctx, own, "QMS Stock", history))
