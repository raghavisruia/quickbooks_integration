"""Masters rules from review round 1 of phase 3: P3-S01, P3-S02, P3-S05, P3-S08, P3-S10."""

import frappe

from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.engine.registry import registry
from quickbooks_migrate_sync.migrate import jobs, steps
from quickbooks_migrate_sync.migrate.masters import run_entity
from quickbooks_migrate_sync.migrate.match import find_pairs
from quickbooks_migrate_sync.tests.test_masters import MastersTestCase, make_company, masters_connection

META = {"SyncToken": "0", "MetaData": {"LastUpdatedTime": "2026-10-24T12:17:04-07:00"}}


class TestMastersRules(MastersTestCase):
	def ctx(self, connection):
		ctx = MapperContext.for_connection(connection)
		ctx.data = self.data
		return ctx

	def test_p3_s08_path_two_never_links_by_name(self):
		"""P3-S08: on path 2 a record with no accepted pair becomes a new record, not the existing one."""
		company = make_company("QMS Rules Path Co", "QMSP")
		connection = masters_connection("9341458749300021", company, company_path="Existing Company")
		existing = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST Lookalike", "customer_type": "Company"}
		).insert()
		run = run_entity(
			self.ctx(connection),
			registry.get("Customer"),
			[{**META, "Id": "QMS-L1", "DisplayName": "QMS-TEST Lookalike"}],
		)
		self.assertEqual(run.records_created, 1)
		row = frappe.db.get_value(
			"QuickBooks Record Map", {"connection": connection.name, "qbo_id": "QMS-L1"}, "document_name"
		)
		self.assertNotEqual(row, existing.name)
		with self.assertRaises(frappe.ValidationError, msg="path 2 needs the match decision"):
			steps.queue_masters(connection)

	def test_p3_s01_a_missing_parent_fails_the_record_and_a_later_run_fixes_it(self):
		"""P3-S01: a child whose parent is not migrated fails, and the next run maps it under the parent."""
		connection = masters_connection("9341458749300022", None)
		child = {
			**META,
			"Id": "QMS-I1",
			"Name": "QMS-TEST Child Item",
			"Type": "Service",
			"ParentRef": {"value": "QMS-CAT9"},
		}
		first = run_entity(self.ctx(connection), registry.get("Item"), [child])
		self.assertEqual(first.records_failed, 1)
		reason = frappe.db.get_value(
			"QuickBooks Record Map", {"connection": connection.name, "qbo_id": "QMS-I1"}, "reason"
		)
		self.assertIn("not migrated yet", reason)
		category = {**META, "Id": "QMS-CAT9", "Name": "QMS-TEST Rules Category", "Type": "Category"}
		second = run_entity(self.ctx(connection), registry.get("Item"), [category, child])
		self.assertEqual((second.records_created, second.records_failed), (2, 0))

	def test_p3_s10_a_clash_fails_one_record_and_the_run_goes_on(self):
		"""P3-S10: a record that clashes on a unique index fails alone. The run ends, so it can resume."""
		connection = masters_connection("9341458749300023", None)
		records = [
			{**META, "Id": f"QMS-S{n}", "Name": "QMS-TEST Same Sku", "Sku": "QMS-SKU-1", "Type": "Service"}
			for n in (1, 2)
		]
		run = run_entity(self.ctx(connection), registry.get("Item"), records)
		self.assertEqual(run.status, "Completed")
		names = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": connection.name, "qbo_entity": "Item"},
			pluck="document_name",
		)
		self.assertEqual(len(set(names)), 2, "the second item gets its own code")

	def test_p3_s02_a_vendor_with_the_name_of_a_tax_agency_gets_its_own_supplier(self):
		"""P3-S02: a vendor and a tax agency with one name become two suppliers, with no failure."""
		connection = masters_connection("9341458749300024", None)
		record = {**META, "Id": "QMS-AG1", "DisplayName": "QMS-TEST Revenue Office"}
		run_entity(self.ctx(connection), registry.get("TaxAgency"), [record])
		run = run_entity(self.ctx(connection), registry.get("Vendor"), [record])
		self.assertEqual((run.records_created, run.records_failed), (1, 0))

	def test_p3_s01_path_one_points_the_company_defaults_at_the_qbo_accounts(self):
		"""P3-S01: after the accounts, the company receivable and payable defaults are the QBO accounts."""
		receivable = next(r for r in self.data["Account"] if r["AccountType"] == "Accounts Receivable")
		row = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": "Account", "qbo_id": receivable["Id"]},
			"document_name",
		)
		self.assertEqual(
			frappe.db.get_value("Company", self.connection.company, "default_receivable_account"), row
		)

	def test_p3_s08_names_twice_in_quickbooks_do_not_pair(self):
		"""P3-S08: a name that occurs twice in QuickBooks gives no pair."""
		company = make_company("QMS Rules Twice Co", "QMST")
		connection = masters_connection("9341458749300025", company, company_path="Existing Company")
		frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST Twice", "customer_type": "Company"}
		).insert()
		data = {"Customer": [{**META, "Id": f"QMS-T{n}", "DisplayName": "QMS-TEST Twice"} for n in (1, 2)]}
		self.assertEqual(find_pairs(connection, data), [])
		jobs.store_result(connection.name, "match-accepted", {"accepted": 0})

	def test_p3_s10_slices_skip_current_records_and_finished_entities(self):
		"""P3-S10 (round 2 B1): only mapped records count against a slice, and a chain does not walk a
		finished entity again, so a realm larger than one slice ends."""
		from quickbooks_migrate_sync.migrate.masters import run_masters

		runs = run_masters(self.connection, self.data, max_records=5, chain="QMS-CHAIN")
		self.assertTrue(
			all(r.status == "Completed" for r in runs), "every record is current, so nothing counts"
		)
		self.assertEqual(run_masters(self.connection, self.data, max_records=5, chain="QMS-CHAIN"), [])

	def test_p3_s08_path_two_can_accept_no_pair(self):
		"""P3-S08 (round 2 B3): with no pair, path 2 can still decide and start the migration."""
		company = make_company("QMS Rules None Co", "QMSN")
		connection = masters_connection("9341458749300026", company, company_path="Existing Company")
		jobs.store_result(connection.name, "match", {"pairs": []})
		self.assertEqual(steps.accept_matches(connection, []), {"accepted": 0})
		self.assertTrue(jobs.latest_result(connection.name, "match-accepted") is not None)

	def test_p3_s09_a_second_start_is_refused_while_a_chain_runs(self):
		"""P3-S09 (round 2 I1): one masters chain at a time for a connection (SPEC 9)."""
		connection = masters_connection("9341458749300027", None)
		frappe.cache.set_value(jobs.lock_key(connection.name), "QMS-CHAIN", expires_in_sec=60)
		try:
			with self.assertRaises(frappe.ValidationError):
				jobs.queue_masters(connection)
			self.assertTrue(steps.migrate_state(connection)["job_running"])
		finally:
			frappe.cache.delete_value(jobs.lock_key(connection.name))

	def test_p3_s10_a_resumed_run_does_not_try_its_failures_again(self):
		"""P3-S10 (round 3 blocker): records that keep failing do not use up each slice, so the run ends."""
		connection = masters_connection("9341458749300028", None)
		records = [
			{
				**META,
				"Id": f"QMS-F{n}",
				"Name": f"QMS-TEST Orphan {n}",
				"Type": "Service",
				"ParentRef": {"value": "QMS-NONE"},
			}
			for n in range(3)
		]
		first = run_entity(self.ctx(connection), registry.get("Item"), records, max_records=2)
		self.assertEqual((first.status, first.records_failed), ("Running", 2))
		second = run_entity(self.ctx(connection), registry.get("Item"), records, max_records=2)
		self.assertEqual((second.name, second.status, second.records_failed), (first.name, "Completed", 3))

	def test_p3_s09_two_starts_at_once_take_the_lock_once(self):
		"""P3-S09 (round 3 issue): the lock is taken in one step, so a second start is refused."""
		connection = masters_connection("9341458749300029", None)
		try:
			self.assertEqual(jobs.queue_masters(connection), {"queued": True})
			with self.assertRaises(frappe.ValidationError):
				jobs.queue_masters(connection)
		finally:
			frappe.cache.delete_value(jobs.lock_key(connection.name))
