"""One-way sync on the recorded US changes: P6-S01 to P6-S08, P6-S11, P6-S19.

The class runs the masters, the opening, and the history import of tests/test_history.py, then
switches the connection to One-way Sync. The recorded changes (tests/fixtures/US/changes.json)
are the 20 changes of tests/seed_changes.py: new transactions, an edit, a delete, and a void.
An edit, a delete, or a void needs an earlier version in ERPNext, so those tests first import a
copy of the record with the earlier sync token. Their docstrings say so.
"""

import copy

import frappe
from frappe.utils import add_days, flt, today

from quickbooks_integration.engine import inbound, poll
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.tests.replay import load_fixture
from quickbooks_integration.tests.test_history import FIXTURES, HistoryTestCase


def recorded_changes() -> dict:
	"""The recorded CDC changes and the reports as of 2026-11-30, as the recorder read them."""
	from quickbooks_integration.api.cdc import dedupe
	from quickbooks_integration.api.query import BODY_KEYS
	from quickbooks_integration.engine.poll import poll_entities

	changes = {}
	for interaction in load_fixture("US", "changes")["interactions"]:
		body = interaction["response"]["body"] or {}
		for block in body.get("CDCResponse") or []:
			for query in block.get("QueryResponse") or []:
				for entity in poll_entities():
					changes.setdefault(entity, []).extend(query.get(BODY_KEYS.get(entity, entity)) or [])
	return dedupe(changes)


class SyncTestCase(HistoryTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.connection.db_set({"mode": "One-way Sync", "edit_rule": "Cancel and amend"})
		cls.connection.reload()
		cls.changes = recorded_changes()

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_sync_case")
		self.addCleanup(frappe.db.rollback, save_point="qms_sync_case")
		self.ctx = MapperContext.for_connection(self.connection)
		self.connection.reload()

	def first_version(self, edited: dict) -> dict:
		"""The earlier version of the edited invoice 166 (2 hours, not 5), with the token 0."""
		first = copy.deepcopy(edited)
		first["SyncToken"] = "0"
		detail = {**first["Line"][0]["SalesItemLineDetail"], "Qty": 2}
		first["Line"][0].update({"Amount": 50, "SalesItemLineDetail": detail})
		first["TotalAmt"] = 50
		return first

	def change(self, entity: str, qbo_id: str) -> dict:
		return copy.deepcopy(next(r for r in self.changes[entity] if r["Id"] == qbo_id))

	def run_changes(self, changes: dict):
		run = poll.start_run(self.connection.name, 0, None)
		poll.apply_changes(self.connection, changes, run)
		return run

	def document(self, entity: str, qbo_id: str):
		row = self.row(entity, qbo_id)
		return frappe.get_doc(row.document_type, row.document_name) if row and row.document_name else None


class TestSync(SyncTestCase):
	def test_p6_s01_a_new_invoice_comes_in_on_the_next_poll_and_the_cursor_moves(self):
		"""P6-S01: the poll reads a new invoice from CDC, posts it, and moves the cursor to the server
		time of the response. The CDC response is the recorded record in a hand-made response."""
		record = self.change("Invoice", "165")
		# A cursor of yesterday: a fixed date turns older than 30 days, and the poll then reads by
		# query in place of the change feed.
		day = add_days(today(), -1)
		since = f"{day} 06:00:00"
		self.connection.db_set("cdc_cursor", since)
		body = {
			"CDCResponse": [{"QueryResponse": [{"Invoice": [record]}]}],
			"time": f"{day}T07:30:00.000-08:00",
		}
		self.transport.add(
			"GET",
			f"v3/company/{self.connection.realm_id}/cdc",
			200,
			body,
			query={
				"entities": ",".join(poll.poll_entities()),
				"changedSince": poll.qbo_time(since),
				"minorversion": "75",
			},
		)
		result = poll.poll(self.connection.name)
		self.assertNotIn("error", result, (result, [r.url for r in self.transport.requests]))
		self.assertEqual(self.row("Invoice", "165").status, "Synced")
		cursor = frappe.db.get_value("QuickBooks Connection", self.connection.name, "cdc_cursor")
		self.assertEqual(cursor, poll.system_time(f"{day}T07:30:00.000-08:00"))

	def test_p6_s02_the_same_changes_two_times_create_one_document(self):
		"""P6-S02: the same CDC response processed two times creates one document of each record."""
		self.run_changes(self.changes)
		self.run_changes(self.changes)
		self.assertEqual(
			frappe.db.count(
				"Sales Invoice", {"qbo_connection": self.connection.name, "qbo_id": "165", "docstatus": 1}
			),
			1,
		)

	def test_p6_s03_an_edited_invoice_is_cancelled_and_amended(self):
		"""P6-S03: QBO edited invoice 166 (2 hours became 5). The first version posts, then the edit
		cancels it and posts an amended document; the record map row points to the new one (D18)."""
		edited = self.change("Invoice", "166")
		first = copy.deepcopy(edited)
		first["SyncToken"] = "0"
		first["Line"][0].update(
			{"Amount": 50, "SalesItemLineDetail": {**first["Line"][0]["SalesItemLineDetail"], "Qty": 2}}
		)
		first["TotalAmt"] = 50
		self.assertEqual(inbound.process(self.ctx, "Invoice", first, sync=True), "Synced")
		old = self.document("Invoice", "166").name
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "Synced")
		new = self.document("Invoice", "166")
		self.assertEqual((new.amended_from, flt(new.grand_total)), (old, flt(edited["TotalAmt"])))
		self.assertEqual(frappe.db.get_value("Sales Invoice", old, "docstatus"), 2)

	def test_p6_s04_with_hold_all_edits_the_edit_goes_to_review(self):
		"""P6-S04: with the edit rule "Hold all edits for review", the edit is a review item and the
		document does not change."""
		edited = self.change("Invoice", "166")
		self.assertEqual(
			inbound.process(self.ctx, "Invoice", self.first_version(edited), sync=True), "Synced"
		)
		old = self.document("Invoice", "166").name
		self.connection.db_set("edit_rule", "Hold all edits for review")
		self.ctx = MapperContext.for_connection(frappe.get_doc("QuickBooks Connection", self.connection.name))
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "In Review")
		self.assertEqual(
			(self.document("Invoice", "166").name, frappe.db.get_value("Sales Invoice", old, "docstatus")),
			(old, 1),
		)
		item = frappe.get_doc("QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "166"})
		self.assertEqual(item.category, "Edit Held")

	def test_p6_s05_an_edit_in_a_closed_period_goes_to_review(self):
		"""P6-S05: an edit of a document in a closed ERPNext period is a review item with the category
		Closed Period, and the document stays."""
		edited = self.change("Invoice", "166")
		self.assertEqual(
			inbound.process(self.ctx, "Invoice", self.first_version(edited), sync=True), "Synced"
		)
		frappe.db.set_value("Company", self.connection.company, "accounts_frozen_till_date", "2026-11-30")
		frappe.clear_document_cache("Company", self.connection.company)
		self.addCleanup(frappe.clear_document_cache, "Company", self.connection.company)
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "In Review")
		item = frappe.get_doc("QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "166"})
		self.assertEqual(item.category, "Closed Period")
		self.assertEqual(self.document("Invoice", "166").docstatus, 1)

	def test_p6_s06_a_delete_and_a_void_each_cancel_the_document(self):
		"""P6-S06: QBO deleted invoice 167 and voided invoice 168. Each one posted first (a copy with
		the earlier token); the delete and the void then cancel the documents (D24)."""
		voided = self.change("Invoice", "168")
		before_void = {**voided, "SyncToken": "0", "PrivateNote": "QMS-TEST-S04", "TotalAmt": 35}
		before_void["Line"] = copy.deepcopy(self.change("Invoice", "165")["Line"])
		before_void["Line"][0].update(
			{
				"Amount": 35,
				"SalesItemLineDetail": {
					**before_void["Line"][0]["SalesItemLineDetail"],
					"Qty": 1,
					"UnitPrice": 35,
				},
			}
		)
		deleted = {**copy.deepcopy(before_void), "Id": "167", "DocNumber": "QMS-S03"}
		for record in (before_void, deleted):
			self.assertEqual(inbound.process(self.ctx, "Invoice", record, sync=True), "Synced")
		docs = {qbo_id: self.document("Invoice", qbo_id).name for qbo_id in ("167", "168")}
		self.run_changes({"Invoice": [voided, next(r for r in self.changes["Invoice"] if r["Id"] == "167")]})
		for qbo_id, name in docs.items():
			self.assertEqual(frappe.db.get_value("Sales Invoice", name, "docstatus"), 2, qbo_id)
			# The cancel reached ERPNext: Synced, as TaxJar keeps a cancel it sent (14 Dec 2026).
			self.assertEqual(self.row("Invoice", qbo_id).status, "Synced")

	def test_p6_s07_a_deactivated_master_disables_the_erpnext_master(self):
		"""P6-S07 (a changed copy): the sandbox masters stay as recorded, so the test sets Active to
		false on a copy of a recorded customer with a new sync token."""
		# A party that another connection maps keeps what the first realm gave it (D3). The dev site
		# maps the same sandbox, so the test removes those rows in its savepoint.
		name = self.row("Customer", "6").document_name
		frappe.db.delete(
			"QuickBooks Record Map",
			{"connection": ("!=", self.connection.name), "document_type": "Customer", "document_name": name},
		)
		customer = {**self.change("Customer", "6"), "Active": False}
		customer["SyncToken"] = str(int(customer["SyncToken"]) + 1)
		run = self.run_changes({"Customer": [customer]})
		row = self.row("Customer", "6")
		self.assertEqual(frappe.db.get_value("Customer", row.document_name, "disabled"), 1)
		self.assertEqual(run.records_updated, 1)

	def test_p6_s08_a_merge_moves_the_row_and_opens_a_review_item(self):
		"""P6-S08: QBO merged customer 3 into customer 6. The row of 3 is Excluded (6 has its own row),
		and a review item tells the user to merge the two customers in ERPNext."""
		from quickbooks_integration.api.webhooks import merge

		merge(self.connection.name, "Customer", "3", "6")
		self.assertEqual(self.row("Customer", "3").status, "Excluded")
		item = frappe.get_doc(
			"QuickBooks Review Item",
			{"connection": self.connection.name, "qbo_entity": "Customer", "qbo_id": "3"},
		)
		self.assertIn(self.row("Customer", "6").document_name, item.summary)

	def test_p6_s11_and_s19_the_poll_alone_brings_all_changes_and_the_checks_pass(self):
		"""P6-S11 and P6-S19: with no webhook, the recorded 20 changes come in through the poll path.
		R1 counts each changed record, and R2, R3, and R4 pass as of 2026-11-30."""
		from quickbooks_integration.migrate.opening_base import OpeningContext
		from quickbooks_integration.reconcile import checks
		from quickbooks_integration.reconcile.counts import check_counts
		from quickbooks_integration.tests.scenarios import CHANGES_AS_OF

		self.assertFalse(frappe.db.exists("QuickBooks Webhook Event", {"connection": self.connection.name}))
		self.run_changes(self.changes)
		data = load_recorded_reports()
		ctx = OpeningContext(self.connection, {**data, "opening_date": CHANGES_AS_OF, "today": CHANGES_AS_OF})
		live = {e: [r for r in rows if r.get("status") != "Deleted"] for e, rows in self.changes.items()}
		results = [
			check_counts(self.connection.name, live),
			checks.ledger(ctx),
			checks.parties(ctx),
			checks.stock(ctx),
		]
		failed = {
			r["check"]: [x for x in r["rows"] if not x["ok"]][:4] for r in results if r["result"] != "PASS"
		}
		self.assertEqual(failed, {})


def load_recorded_reports() -> dict:
	"""The reports of the changes fixture, read through the replay transport."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.reports import aging_detail, inventory_valuation, trial_balance
	from quickbooks_integration.api.transport import set_transport
	from quickbooks_integration.tests.replay import ReplayTransport
	from quickbooks_integration.tests.scenarios import CHANGES_AS_OF, RECORDED_YEAR_START

	set_transport(ReplayTransport.from_fixtures(*FIXTURES, ("US", "changes")))
	client = QuickBooksClient(
		frappe.get_last_doc("QuickBooks Connection", filters={"company": "QMS History Co"})
	)
	return {
		"trial_balance": trial_balance(client, RECORDED_YEAR_START, CHANGES_AS_OF),
		"inventory": inventory_valuation(client, CHANGES_AS_OF),
		"receivable": aging_detail(client, "AgedReceivableDetail", CHANGES_AS_OF),
		"payable": aging_detail(client, "AgedPayableDetail", CHANGES_AS_OF),
	}
