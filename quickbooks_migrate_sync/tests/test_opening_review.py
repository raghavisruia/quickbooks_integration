"""Opening records that go to review, slices, employee balances, and R6 (phase 4 round 2)."""

import frappe
from frappe.utils import flt

from quickbooks_migrate_sync.migrate import opening_invoices, opening_ledger, opening_parties, opening_stock
from quickbooks_migrate_sync.migrate.opening_base import OpeningContext
from quickbooks_migrate_sync.reconcile import checks
from quickbooks_migrate_sync.tests.test_opening import OpeningTestCase


class TestOpeningReview(OpeningTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_review_case")
		self.addCleanup(frappe.db.rollback, save_point="qms_review_case")

	def context(self, **data):
		return OpeningContext(self.connection, {**self.data, **data})

	def bad_bill(self, qbo_id: str, balance: float) -> tuple[dict, dict]:
		record = {**self.data["bills"][0], "Id": qbo_id, "DocNumber": qbo_id}
		record["Line"] = [
			{
				**line,
				"ItemBasedExpenseLineDetail": {
					**line["ItemBasedExpenseLineDetail"],
					"ItemRef": {"value": "QMS-NO-ITEM"},
				},
			}
			for line in record["Line"]
			if line.get("DetailType") == "ItemBasedExpenseLineDetail"
		] or [
			{
				"Id": "1",
				"Amount": balance,
				"DetailType": "ItemBasedExpenseLineDetail",
				"ItemBasedExpenseLineDetail": {
					"ItemRef": {"value": "QMS-NO-ITEM"},
					"Qty": 1,
					"UnitPrice": balance,
				},
			}
		]
		row = {
			"type": "Bill",
			"type_id": qbo_id,
			"party_id": record["VendorRef"]["value"],
			"open_balance": balance,
		}
		return record, row

	def test_p4_s12_a_bill_in_review_has_the_payable_sign(self):
		"""Round 2 B3: a bill in review is a credit. R3 subtracts it with the payable sign and passes."""
		record, row = self.bad_bill("QMS-BADBILL", 30)
		ctx = self.context(bills=[record], payable=[*self.data["payable"], row])
		self.assertEqual(opening_invoices.run(ctx, "bills"), [])
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "QMS-BADBILL"}
		)
		self.assertEqual(frappe.parse_json(item.detail)["amount"], -30)
		# The bill is not in the recorded trial balance, so R5 shows only its sign here: a missing
		# credit on the payable leaves a credit of 30 in the temporary opening account.
		r5 = checks.opening_account(ctx)
		self.assertEqual(r5["rows"][0]["in_review"], 30)
		r3 = checks.parties(ctx)
		self.assertEqual(r3["result"], "PASS", [r for r in r3["rows"] if not r["ok"]])

	def test_p4_s12_a_record_in_review_does_not_end_a_slice_early(self):
		"""Round 2 B2: the slice counts handled records. A record in review in the first slice does not
		stop the step, and the next slice posts the rest."""
		bad, bad_row = self.bad_bill("QMS-SLICE-BAD", 10)
		good = []
		for n in range(2):
			record = {**self.data["bills"][0], "Id": f"QMS-SLICE-{n}", "DocNumber": f"QMS-SLICE-{n}"}
			good.append(
				(
					record,
					{
						"type": "Bill",
						"type_id": record["Id"],
						"party_id": record["VendorRef"]["value"],
						"open_balance": 5,
					},
				)
			)
		records = [bad] + [g[0] for g in good]
		rows = [bad_row] + [g[1] for g in good]
		first = self.context(bills=records, payable=rows)
		self.assertEqual(len(opening_invoices.run(first, "bills", 2)), 1)
		self.assertTrue(first.more, "the slice stopped at its size, so the chain queues the next slice")
		second = self.context(bills=records, payable=rows)
		self.assertEqual(len(opening_invoices.run(second, "bills", 2)), 1)
		self.assertFalse(second.more)

	def test_p4_s12_a_party_row_in_review_is_skipped_later(self):
		"""Round 2 B2: a party row that cannot post is held In Review, so a later run skips it."""
		row = {
			"type": "Payment",
			"type_id": "QMS-NOPARTY",
			"party_id": "QMS-NO-CUSTOMER",
			"open_balance": -12,
		}
		ctx = self.context(receivable=[row], payable=[], journal_entries=[])
		self.assertEqual(opening_parties.run(ctx), [])
		self.assertTrue(
			frappe.db.exists(
				"QuickBooks Review Item",
				{
					"connection": self.connection.name,
					"qbo_id": ("like", "aging-receivable-Payment-QMS-NOPARTY-%"),
				},
			)
		)
		before = frappe.db.count("QuickBooks Review Item")
		opening_parties.run(self.context(receivable=[row], payable=[], journal_entries=[]))
		self.assertEqual(frappe.db.count("QuickBooks Review Item"), before)

	def test_p4_s06_an_employee_balance_on_an_account_with_no_type_posts_with_the_employee(self):
		"""Round 2 I1: an employee balance on a balance sheet account with no account type posts with the
		Employee party, and the ledger step leaves the same amount out of that account."""
		employee = self.masters["Employee"][0]
		qbo_account = next(
			a
			for a in self.masters["Account"]
			if a["Classification"] in ("Asset", "Liability")
			and a["Id"] in self.data["trial_balance"]
			and not frappe.get_cached_value("Account", self.mapped("Account", a["Id"]), "account_type")
		)
		line = {
			"Amount": 40,
			"JournalEntryLineDetail": {
				"PostingType": "Debit",
				"AccountRef": {"value": qbo_account["Id"]},
				"Entity": {"Type": "Employee", "EntityRef": {"value": employee["Id"]}},
			},
		}
		ctx = self.context(journal_entries=[{"Id": "QMS-EMP", "Line": [line]}])
		account = self.mapped("Account", qbo_account["Id"])
		made = opening_parties.employees(ctx)
		row = next(r for r in frappe.get_doc("Journal Entry", made[0]).accounts if r.party)
		self.assertEqual(
			(row.account, row.party_type, flt(row.debit_in_account_currency)), (account, "Employee", 40)
		)
		balance_sheet, _pl = opening_ledger.ledger_lines(ctx)
		posted = next(ln["balance"] for ln in balance_sheet if ln["account"] == account)
		self.assertAlmostEqual(posted, self.data["trial_balance"][qbo_account["Id"]] - 40, places=2)

	def test_p4_s08_a_stock_row_that_cannot_post_goes_to_review(self):
		"""Round 2 I4: an inventory row of an item that is not migrated goes to review, and R4 shows
		its quantity and value in review."""
		inventory = {**self.data["inventory"], "QMS-NO-ITEM": (2, 8)}
		ctx = self.context(inventory=inventory)
		frappe.db.delete(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": "Opening", "qbo_id": "opening-stock"},
		)
		for name in frappe.get_all(
			"Stock Reconciliation", {"qbo_connection": self.connection.name, "docstatus": 1}, pluck="name"
		):
			frappe.get_doc("Stock Reconciliation", name).cancel()
		self.assertEqual(len(opening_stock.run(ctx)), 1)
		r4 = checks.stock(ctx)
		bad = [r for r in r4["rows"] if "QMS-NO-ITEM" in r["label"]]
		self.assertEqual([(r["in_review"], r["ok"]) for r in bad], [(2, True), (8, True)])

	def test_p4_s12_r6_a_second_run_creates_nothing_and_changes_nothing(self):
		"""R6: the check runs the opening steps again inside a savepoint and finds 0 new documents."""
		count = frappe.db.count("Journal Entry")
		r6 = checks.idempotency(self.context())
		self.assertEqual((r6["result"], r6["rows"][0]["erpnext"]), ("PASS", 0))
		self.assertEqual(frappe.db.count("Journal Entry"), count)

	def mapped(self, entity, qbo_id):
		return frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": entity, "qbo_id": qbo_id},
			"document_name",
		)

	def employee_line(self, qbo_account_id: str, employee_id: str, amount: float) -> dict:
		return {
			"Amount": amount,
			"JournalEntryLineDetail": {
				"PostingType": "Credit",
				"AccountRef": {"value": qbo_account_id},
				"Entity": {"Type": "Employee", "EntityRef": {"value": employee_id}},
			},
		}

	def test_p4_s05_two_party_rows_of_one_transaction_both_post(self):
		"""Round 3 B1: one QBO journal entry with A/R lines for two customers gives two aged report rows
		with one id. Both rows post, and a second run posts neither again."""
		customers = [
			c for c in self.masters["Customer"] if not c.get("IsProject") and not c.get("ParentRef")
		][:2]
		rows = [
			{"type": "Journal Entry", "type_id": "QMS-JE-TWO", "party_id": c["Id"], "open_balance": 11 + n}
			for n, c in enumerate(customers)
		]
		ctx = self.context(receivable=rows, payable=[], journal_entries=[])
		made = opening_parties.run(ctx)
		parties = {
			next(r.party for r in frappe.get_doc("Journal Entry", name).accounts if r.party) for name in made
		}
		self.assertEqual(parties, {self.mapped("Customer", c["Id"]) for c in customers})
		self.assertEqual(
			opening_parties.run(self.context(receivable=rows, payable=[], journal_entries=[])), []
		)

	def test_p4_s06_one_employee_on_two_accounts_keeps_two_review_items(self):
		"""Round 3 I2: an employee that is not migrated, with balances on two accounts, gives two review
		items with their own amounts."""
		accounts = [
			a["Id"]
			for a in self.masters["Account"]
			if a["Classification"] == "Liability"
			and a["Id"] in self.data["trial_balance"]
			and not frappe.get_cached_value("Account", self.mapped("Account", a["Id"]), "account_type")
		][:2]
		self.assertEqual(len(accounts), 2, "the recorded US data has two liability accounts with no type")
		lines = [
			self.employee_line(accounts[0], "QMS-NO-EMP", 7),
			self.employee_line(accounts[1], "QMS-NO-EMP", 9),
		]
		ctx = self.context(journal_entries=[{"Id": "QMS-EMP2", "Line": lines}])
		self.assertEqual(opening_parties.employees(ctx), [])
		items = frappe.get_all(
			"QuickBooks Review Item",
			filters={"connection": self.connection.name, "qbo_entity": "Employee", "status": "Open"},
			pluck="qbo_total",
		)
		self.assertEqual(sorted(items), [-9, -7])

	def test_p4_s06_a_quickbooks_manager_posts_an_employee_balance(self):
		"""Round 3 N1: the role has no Employee right, and a QuickBooks Manager still posts an employee
		balance (the job writes with ignore_permissions)."""
		from frappe.tests.classes.context_managers import set_user

		from quickbooks_migrate_sync.setup.roles import make_read_permissions
		from quickbooks_migrate_sync.tests.utils import ensure_user

		make_read_permissions()
		ensure_user("qms-only-manager@example.com", ["QuickBooks Manager"])
		employee = self.masters["Employee"][0]
		account = next(
			a["Id"]
			for a in self.masters["Account"]
			if a["Classification"] == "Liability"
			and a["Id"] in self.data["trial_balance"]
			and not frappe.get_cached_value("Account", self.mapped("Account", a["Id"]), "account_type")
		)
		ctx = self.context(
			journal_entries=[{"Id": "QMS-EMP3", "Line": [self.employee_line(account, employee["Id"], 5)]}]
		)
		with set_user("qms-only-manager@example.com"):
			made = opening_parties.employees(ctx)
		self.assertEqual(len(made), 1)

	def test_p4_s08_two_qbo_items_on_one_erpnext_item_compare_as_one_row(self):
		"""Round 3 I3: two QBO items that share one ERPNext item (path 2) compare as one R4 row."""
		qbo_id, (qty, value) = next(iter(self.data["inventory"].items()))
		item = self.mapped("Item", qbo_id)
		from quickbooks_migrate_sync.engine import record_map

		record_map.store(self.connection.name, "Item", {"Id": "QMS-SHARED"}, "Synced", "Item", None)
		frappe.db.set_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": "Item", "qbo_id": "QMS-SHARED"},
			"document_name",
			item,
		)
		inventory = {
			**self.data["inventory"],
			qbo_id: (qty - 1, value - value / qty),
			"QMS-SHARED": (1, value / qty),
		}
		r4 = checks.stock(self.context(inventory=inventory))
		rows = [r for r in r4["rows"] if r["label"].startswith(f"{item}:")]
		self.assertEqual([r["ok"] for r in rows], [True, True])

	def test_p4_s12_a_party_that_is_not_migrated_is_subtracted_in_r3(self):
		"""Round 3 I4: an invoice of a customer that is not migrated goes to review with the default
		receivable account and the QBO party label, so R3 subtracts it."""
		record = {
			**self.data["invoices"][0],
			"Id": "QMS-NOCUST",
			"DocNumber": "QMS-NOCUST",
			"CustomerRef": {"value": "QMS-NO-CUST"},
		}
		row = {"type": "Invoice", "type_id": "QMS-NOCUST", "party_id": "QMS-NO-CUST", "open_balance": 20}
		ctx = self.context(invoices=[record], receivable=[*self.data["receivable"], row])
		self.assertEqual(opening_invoices.run(ctx, "invoices"), [])
		detail = frappe.parse_json(
			frappe.db.get_value(
				"QuickBooks Review Item",
				{"connection": self.connection.name, "qbo_id": "QMS-NOCUST"},
				"detail",
			)
		)
		self.assertEqual(
			detail["account"],
			frappe.get_cached_value("Company", self.connection.company, "default_receivable_account"),
		)
		r3 = checks.parties(ctx)
		self.assertEqual(r3["result"], "PASS", [r for r in r3["rows"] if not r["ok"]])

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
		"""Round 4 B1 and N5: make_read_permissions removes the retired Employee right of the role, and
		keeps the role's rows on other doctypes (an app doctype that an admin customized)."""
		from frappe.permissions import add_permission

		from quickbooks_migrate_sync.setup.roles import QUICKBOOKS_MANAGER, make_read_permissions

		add_permission("Employee", QUICKBOOKS_MANAGER, 0, "read")
		if not frappe.db.exists(
			"Custom DocPerm", {"parent": "QuickBooks Review Item", "role": QUICKBOOKS_MANAGER}
		):
			add_permission("QuickBooks Review Item", QUICKBOOKS_MANAGER, 0, "read")
		make_read_permissions()
		self.assertFalse(
			frappe.db.exists("Custom DocPerm", {"parent": "Employee", "role": QUICKBOOKS_MANAGER})
		)
		self.assertTrue(
			frappe.db.exists(
				"Custom DocPerm", {"parent": "QuickBooks Review Item", "role": QUICKBOOKS_MANAGER}
			)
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
