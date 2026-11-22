"""The fixes of the phase 10 review, round 2 (docs/phase-reports/phase-10.md, "Round 2")."""

from types import SimpleNamespace
from unittest import mock

import frappe

from quickbooks_migrate_sync.mappers.transactions.base import ReviewNeeded
from quickbooks_migrate_sync.tests.utils import ReplayTestCase, make_connection


class TestPhase10Round2(ReplayTestCase):
	def reconciled(self, realm: str):
		connection = make_connection(realm)
		connection.db_set({"migration_complete": 1, "reconciled": 1, "mode": "Migrate"})
		return frappe.get_doc("QuickBooks Connection", connection.name)

	def test_b1_the_form_turns_on_two_way_sync_and_keeps_the_sync_state(self):
		"""Round 2 B1: a plain save of a reconciled connection turns on Two-way Sync and sets the
		two-way date; a save of a form that was open during a poll keeps the stored cursor."""
		from quickbooks_migrate_sync.reconcile.run import set_connection_values

		connection = self.reconciled("9800000000000311")
		connection.mode = "Two-way Sync"
		connection.save()
		self.assertTrue(connection.two_way_enabled_on)
		stale = frappe.get_doc("QuickBooks Connection", connection.name)
		set_connection_values(connection.name, {"cdc_cursor": "2026-11-20 10:00:00"})
		stale.cdc_cursor = "2026-01-01 00:00:00"
		stale.poll_interval_minutes = 10
		stale.save()
		self.assertEqual(
			str(frappe.db.get_value("QuickBooks Connection", connection.name, "cdc_cursor")),
			"2026-11-20 10:00:00",
		)

	def test_i6_the_daily_token_refresh_queues_an_idle_connection(self):
		"""Round 2 I6: the daily job queues a refresh of a connected connection with no refresh in
		the last day, and none of one that refreshed now."""
		from quickbooks_migrate_sync import tasks

		idle = make_connection("9800000000000312", expired=True)
		fresh = make_connection("9800000000000313")
		with (
			mock.patch.object(tasks.frappe, "enqueue") as enqueue,
			mock.patch.object(tasks.frappe, "get_all", return_value=[idle.name, fresh.name]),
			mock.patch(
				"quickbooks_migrate_sync.api.token_store.TokenStore.read",
				side_effect=[
					{"status": "Connected", "access_token_expires_at": "2026-01-01 00:00:00"},
					{"status": "Connected", "access_token_expires_at": frappe.utils.now_datetime()},
				],
			),
		):
			tasks.daily_token_refresh()
		self.assertEqual([c.kwargs["connection_name"] for c in enqueue.call_args_list], [idle.name])

	def test_i6_a_migration_is_refused_during_a_sync(self):
		"""Round 2 I6: the masters and opening steps refuse to start in a sync mode."""
		from quickbooks_migrate_sync.migrate.steps import refuse_during_sync

		with self.assertRaises(frappe.ValidationError):
			refuse_during_sync(frappe._dict(mode="One-way Sync"))
		refuse_during_sync(frappe._dict(mode="Migrate"))

	def test_i6_the_new_review_cases(self):
		"""Round 2 I6: a journal with tax lines and a shipping line go to review; a payment of
		invoices on two accounts goes to review; a new party in a second currency goes to review."""
		from quickbooks_migrate_sync.mappers.outbound import masters
		from quickbooks_migrate_sync.mappers.outbound.refs import OutboundReview
		from quickbooks_migrate_sync.mappers.transactions import base, journals, payments

		with self.assertRaises(ReviewNeeded):
			journals.journal_entry(None, {"TxnTaxDetail": {"TotalTax": 5}, "Line": []})
		line = {
			"DetailType": "SalesItemLineDetail",
			"SalesItemLineDetail": {"ItemRef": {"value": "SHIPPING_ITEM_ID"}, "Qty": 1},
		}
		ctx = frappe._dict(lookup=lambda *_args: None)
		with self.assertRaises(ReviewNeeded):
			base.item_row(ctx, {}, line, "income_account", 1)
		with (
			mock.patch.object(payments.frappe.db, "get_value", side_effect=["QMS AR 1", "QMS AR 2"]),
			self.assertRaises(ReviewNeeded),
		):
			payments.invoice_account([("Sales Invoice", "A", 1), ("Sales Invoice", "B", 1)])
		company = frappe.get_all("Company", pluck="name", limit=1)[0]
		home = frappe.get_cached_value("Company", company, "default_currency")
		other = "EUR" if home != "EUR" else "USD"
		# A plain object: frappe._dict has the dict method `update`, which is always true.
		out_ctx = SimpleNamespace(connection=frappe._dict(company=company), update=False)
		with self.assertRaises(OutboundReview):
			masters.customer(out_ctx, frappe._dict(name="QMS", customer_name="QMS", default_currency=other))

	def test_i6_a_code_fault_keeps_its_traceback(self):
		"""Round 2 I6: a fault of the app that sends a record to review is in the Error Log; a
		validation of the record is not."""
		from quickbooks_migrate_sync.migrate.opening_base import log_fault

		with mock.patch.object(frappe, "log_error") as log_error:
			log_fault(frappe.ValidationError("bad record"))
			log_fault(KeyError("x"))
		self.assertEqual(log_error.call_count, 1)

	def test_b_i1_a_cut_cdc_answer_reads_the_entity_by_query(self):
		"""Round 1 B-I1 (closed in rounds 2 and 3): 1,000 changes of one entity with one time make
		the poll read that entity by query from that time on, and read its deletes after it."""
		from quickbooks_migrate_sync.api import cdc

		stamp = "2026-11-20T10:00:00-08:00"
		full = {
			"CDCResponse": [
				{
					"QueryResponse": [
						{
							"Invoice": [
								{"Id": str(n), "MetaData": {"LastUpdatedTime": stamp}} for n in range(1000)
							]
						}
					]
				}
			],
			"time": stamp,
		}
		deletes = {"CDCResponse": [{"QueryResponse": [{"Invoice": [{"Id": "7", "status": "Deleted"}]}]}]}
		client = mock.MagicMock()
		client.cdc.side_effect = [full, full, deletes]
		later = {"Id": "1000", "MetaData": {"LastUpdatedTime": stamp}}
		with mock.patch.object(cdc, "query_where", return_value=[later]) as query:
			changes, _time = cdc.read_changes(client, ["Invoice"], "2026-11-19T00:00:00-08:00")
		# Round 3: the query keeps the rows at the cut time (>=), and a CDC read after it adds the
		# deletes, which a query does not give.
		self.assertIn(f"MetaData.LastUpdatedTime >= '{stamp}'", query.call_args.args[2])
		ids = {r["Id"] for r in changes["Invoice"]}
		self.assertTrue({"1000", "7"} <= ids)
		self.assertEqual(client.cdc.call_args_list[-1].args[1], "2026-11-20T10:00:01-08:00")

	def test_b_i5_a_save_with_no_waiting_change_is_no_conflict(self):
		"""Round 1 B-I5 (closed in round 2): an ERPNext save that queued nothing (no QBO field
		changed) is no conflict with a QBO edit; a waiting update is."""
		from quickbooks_migrate_sync.engine import conflict

		row = frappe._dict(
			document_type="Customer",
			document_name="QMS",
			last_synced="2026-11-01 00:00:00",
			pending_operation=None,
		)
		with mock.patch.object(conflict.frappe.db, "get_value", return_value="2026-11-20 00:00:00"):
			self.assertFalse(conflict.changed_in_erpnext(row))
			row.pending_operation = "update"
			self.assertTrue(conflict.changed_in_erpnext(row))
