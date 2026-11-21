"""Opening keys, the job lock, the role clean-up, and the tax failure (phase 4 rounds 4 and 5,
and the phase 4 follow-up items corrected in phase 5)."""

import frappe

from quickbooks_migrate_sync.migrate import opening_parties
from quickbooks_migrate_sync.migrate.opening_base import OpeningContext
from quickbooks_migrate_sync.tests.test_opening import OpeningTestCase


class TestOpeningKeys(OpeningTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_keys_case")
		self.addCleanup(frappe.db.rollback, save_point="qms_keys_case")

	def context(self, **data):
		return OpeningContext(self.connection, {**self.data, **data})

	def test_p4_s05_two_rows_of_one_transaction_for_one_party_both_post(self):
		"""Round 4 N6: two rows of one transaction for the same party and amount get a sequence number."""
		customer = next(
			c for c in self.masters["Customer"] if not c.get("IsProject") and not c.get("ParentRef")
		)
		row = {"type": "Deposit", "type_id": "QMS-DEP-TWO", "party_id": customer["Id"], "open_balance": -6}
		rows = [dict(row), dict(row)]
		made = opening_parties.run(self.context(receivable=rows, payable=[], journal_entries=[]))
		self.assertEqual(len(made), 2)
		keys = frappe.get_all("Journal Entry", filters={"name": ("in", made)}, pluck="qbo_id")
		self.assertEqual(len(set(keys)), 2)

	def test_p4_s12_the_role_clean_up_keeps_rows_that_the_app_did_not_retire(self):
		"""Round 4 B1, N5, and phase 4 follow-up 3 and 6: the one-time patch removes the retired Employee
		right and the Employee copy that the app made. The role's rows on other doctypes stay, and
		make_read_permissions does not touch an Employee right that an admin gives later."""
		from frappe.permissions import add_permission

		from quickbooks_migrate_sync.setup import roles

		self.assertFalse(
			frappe.db.exists("Custom DocPerm", {"parent": "Employee"}),
			"the test starts with no Employee copy",
		)
		add_permission("Employee", roles.QUICKBOOKS_MANAGER, 0, "read")
		frappe.db.set_default(roles.COPIED_KEY, frappe.as_json(["Employee"]))
		if not frappe.db.exists(
			"Custom DocPerm", {"parent": "QuickBooks Review Item", "role": roles.QUICKBOOKS_MANAGER}
		):
			add_permission("QuickBooks Review Item", roles.QUICKBOOKS_MANAGER, 0, "read")
		roles.remove_retired_rights()
		self.assertFalse(frappe.db.exists("Custom DocPerm", {"parent": "Employee"}), "the copy is gone too")
		self.assertTrue(
			frappe.db.exists(
				"Custom DocPerm", {"parent": "QuickBooks Review Item", "role": roles.QUICKBOOKS_MANAGER}
			)
		)
		add_permission("Employee", roles.QUICKBOOKS_MANAGER, 0, "read")
		roles.make_read_permissions()
		self.assertTrue(
			frappe.db.exists("Custom DocPerm", {"parent": "Employee", "role": roles.QUICKBOOKS_MANAGER})
		)

	def test_p4_s12_a_chain_that_lost_its_lock_fails_its_runs_only_when_the_lock_is_free(self):
		"""Round 4 I1: a stopped chain does not fail the open runs of a newer chain that holds the lock."""
		from quickbooks_migrate_sync.migrate import jobs, opening_jobs

		run = frappe.get_doc(
			{
				"doctype": "QuickBooks Sync Run",
				"connection": self.connection.name,
				"run_type": "Migration Step",
				"step": "opening:invoices",
				"status": "Running",
			}
		).insert(ignore_permissions=True)
		key = jobs.lock_key(self.connection.name)
		self.addCleanup(frappe.cache.delete_value, key)
		frappe.cache.set_value(key, "opening-newer", expires_in_sec=60)
		opening_jobs.lost_lock(self.connection.name, "opening")
		self.assertEqual(frappe.db.get_value("QuickBooks Sync Run", run.name, "status"), "Running")
		frappe.cache.delete_value(key)
		opening_jobs.lost_lock(self.connection.name, "opening")
		self.assertEqual(frappe.db.get_value("QuickBooks Sync Run", run.name, "status"), "Failed")
		# Phase 4 follow-up 4: lock free and no open run (a newer chain ended): no new Failed run.
		failed = frappe.db.count(
			"QuickBooks Sync Run", {"connection": self.connection.name, "status": "Failed"}
		)
		opening_jobs.lost_lock(self.connection.name, "opening")
		self.assertEqual(
			frappe.db.count("QuickBooks Sync Run", {"connection": self.connection.name, "status": "Failed"}),
			failed,
		)

	def test_p3_s04_only_a_later_tax_code_load_clears_a_tax_failure(self):
		"""Round 4 N4: a later match run does not hide a tax job failure, and a later tax code load does
		not hide an opening failure."""
		from quickbooks_migrate_sync.migrate import jobs

		def run(step, status):
			doc = frappe.get_doc(
				{
					"doctype": "QuickBooks Sync Run",
					"connection": self.connection.name,
					"run_type": "Migration Step",
					"step": step,
					"status": status,
					"error": f"{step} stopped" if status == "Failed" else None,
				}
			).insert(ignore_permissions=True)
			frappe.db.set_value(
				"QuickBooks Sync Run",
				doc.name,
				"creation",
				frappe.utils.add_to_date(None, seconds=len(created)),
			)
			created.append(doc.name)

		created = []
		run("tax", "Failed")
		run("match", "Completed")
		self.assertEqual(
			jobs.last_failure(self.connection.name, ("tax",), ("masters:TaxCode",)), "tax stopped"
		)
		run("opening:stock", "Failed")
		run("masters:TaxCode", "Completed")
		self.assertIsNone(jobs.last_failure(self.connection.name, ("tax",), ("masters:TaxCode",)))
		self.assertEqual(jobs.last_failure(self.connection.name), "opening:stock stopped")
		# Phase 4 follow-up 2: the general list has no tax step, so a tax failure shows only on Mapping.
		run("opening:stock", "Completed")
		run("reconcile", "Completed")
		run("tax", "Failed")
		self.assertIsNone(jobs.last_failure(self.connection.name))

	def test_p4_s05_the_party_key_does_not_depend_on_the_amount_or_the_order(self):
		"""Phase 4 follow-up 1: a QBO edit that changes the amount, or another report order, keeps the
		keys of the rows, so a second run posts no row again."""
		customer = next(
			c for c in self.masters["Customer"] if not c.get("IsProject") and not c.get("ParentRef")
		)
		rows = [
			{
				"type": "Journal Entry",
				"type_id": "QMS-JE-K",
				"party_id": customer["Id"],
				"open_balance": 9,
				"date": "2026-10-02",
			},
			{
				"type": "Journal Entry",
				"type_id": "QMS-JE-K",
				"party_id": customer["Id"],
				"open_balance": 4,
				"date": "2026-10-01",
			},
		]
		first = [k for k, _row in opening_parties.party_rows(self.context(receivable=rows), "receivable")]
		edited = [dict(rows[1]), {**rows[0], "open_balance": 7}]
		second = [k for k, _row in opening_parties.party_rows(self.context(receivable=edited), "receivable")]
		self.assertEqual(sorted(first), sorted(second))
		self.assertEqual(len(set(first)), 2)
