"""One-way sync, phase 6 review round 3: line links, paid documents of a row, opening items in the
review actions, the ignored version, failed rows that take a version, and cut-off CDC reads. The
tests use the recorded changes of tests/test_sync.py and change copies of them."""

import copy
from unittest import mock

import frappe

from quickbooks_migrate_sync.engine import inbound, review_actions, review_retry
from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.engine.record_map import material_hash
from quickbooks_migrate_sync.tests.test_sync import SyncTestCase


class TestSyncRound3(SyncTestCase):
	def test_a_moved_payment_line_is_an_edit(self):
		"""Round 3 B1: a payment line that links to another invoice changes the material hash."""
		payment = self.change("Payment", "169")
		moved = copy.deepcopy(payment)
		moved["Line"][0]["LinkedTxn"][0]["TxnId"] = "184"
		self.assertNotEqual(material_hash(payment), material_hash(moved))
		self.assertEqual(
			material_hash(payment),
			material_hash({**payment, "LinkedTxn": [{"TxnId": "x"}], "SyncToken": "9"}),
		)

	def test_an_edit_of_a_sales_receipt_is_applied(self):
		"""Round 3 B2: the payment of a sales receipt is the row's own document, so an edit of the
		receipt cancels and amends it, and does not go to review as "has payments"."""
		receipt = self.change("SalesReceipt", "171")
		self.run_changes({"SalesReceipt": [receipt]})
		old = self.document("SalesReceipt", "171").name
		edited = {**receipt, "SyncToken": "9", "PrivateNote": "edited receipt"}
		status = inbound.process(self.ctx, "SalesReceipt", edited, sync=True)
		self.assertEqual(status, "Synced", self.row("SalesReceipt", "171").reason)
		self.assertEqual(self.document("SalesReceipt", "171").amended_from, old)

	def test_an_opening_stock_item_keeps_the_item_master_row(self):
		"""Round 3 B4 and B5: "Try again" refuses an opening item, and "Post as Journal Entry" refuses
		opening stock. "Link to an existing document" gives the action its own row, so the Item master
		row stays."""
		from quickbooks_migrate_sync.engine.review import send_to_review

		detail = {"account": self.row("Account", "81").document_name, "amount": 8, "qbo_item": "11", "qty": 1}
		name = send_to_review(self.connection.name, "Item", "11", "Opening stock could not post", 8, detail)
		for action in (review_actions.TRY_AGAIN, review_actions.POST_JOURNAL):
			with self.assertRaises(frappe.ValidationError):
				review_actions.act(name, action)
		item_row = self.row("Item", "11")
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": "2026-11-18",
				"accounts": [
					{"account": self.row("Account", "15").document_name, "debit_in_account_currency": 8},
					{"account": self.row("Account", "35").document_name, "credit_in_account_currency": 8},
				],
			}
		).insert()
		entry.submit()
		review_actions.act(name, review_actions.LINK, doctype="Journal Entry", docname=entry.name)
		after = self.row("Item", "11")
		self.assertEqual(
			(after.document_type, after.document_name), (item_row.document_type, item_row.document_name)
		)
		self.assertEqual(self.row("Opening", "review-Item-11").document_name, entry.name)

	def test_ignore_keeps_the_hash_of_the_ignored_version(self):
		"""Round 3 I3: after "Ignore" of a held edit, a payment of the ignored version only takes the
		new version, and opens no review item."""
		edited = self.change("Invoice", "166")
		self.assertEqual(
			inbound.process(self.ctx, "Invoice", self.first_version(edited), sync=True), "Synced"
		)
		self.connection.db_set("edit_rule", "Hold all edits for review")
		ctx = MapperContext.for_connection(frappe.get_doc("QuickBooks Connection", self.connection.name))
		self.assertEqual(inbound.process(ctx, "Invoice", edited, sync=True), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "166", "status": "Open"}
		)
		review_actions.act(item.name, review_actions.IGNORE, reason="keep ERPNext")
		paid = {**edited, "SyncToken": "12", "Balance": 0}
		self.assertEqual(inbound.process(ctx, "Invoice", paid, sync=True), "Skipped")
		self.assertFalse(
			frappe.db.exists(
				"QuickBooks Review Item",
				{"connection": self.connection.name, "qbo_id": "166", "status": "Open"},
			)
		)

	def test_a_failed_row_that_takes_a_version_is_synced_again(self):
		"""Round 3 I7: a failed edit, then QBO goes back to the posted version: the row is Synced."""
		edited = self.change("Invoice", "166")
		first = self.first_version(edited)
		self.assertEqual(inbound.process(self.ctx, "Invoice", first, sync=True), "Synced")
		row = self.row("Invoice", "166")
		row.db_set({"status": "Failed", "retryable": 1, "reason": "test"})
		self.assertEqual(
			inbound.process(self.ctx, "Invoice", {**first, "SyncToken": "3"}, sync=True), "Skipped"
		)
		row = self.row("Invoice", "166")
		self.assertEqual((row.status, row.retryable), ("Synced", 0))

	def test_a_cut_off_cdc_read_reads_each_entity_on_its_own(self):
		"""Round 3 I6: a response of 1,000 objects is cut off; each entity is read again from its own
		newest time, also an entity that the cut-off response left out."""
		from quickbooks_migrate_sync.api import cdc

		calls = []

		class Client:
			def cdc(self, entities, since):
				calls.append((tuple(entities), since))
				if len(entities) > 1:
					rows = [
						{"Id": str(n), "MetaData": {"LastUpdatedTime": "2026-11-21T07:00:00-08:00"}}
						for n in range(1000)
					]
					return {"CDCResponse": [{"QueryResponse": [{"Invoice": rows}]}], "time": "t"}
				return {"CDCResponse": [], "time": "t"}

		changes, _time = cdc.read_changes(Client(), ["Invoice", "Bill"], "2026-11-21T06:00:00-08:00")
		self.assertEqual(len(changes["Invoice"]), 1000)
		self.assertIn((("Bill",), "2026-11-21T06:00:00-08:00"), calls)
		self.assertIn((("Invoice",), "2026-11-21T07:00:00-08:00"), calls)


class TestSyncRound4(SyncTestCase):
	"""Phase 6 review round 4: the first poll with no history, bulk "Try again", the version of an
	edit in review, and purchase order status."""

	def test_the_first_poll_reads_from_the_opening_date_with_no_history(self):
		"""Round 4 B1 (D5, D6): with no history import, the first poll reads each transaction after the
		opening date; with one, after the day of the history import."""
		from quickbooks_migrate_sync.migrate.opening_jobs import future_mark

		self.assertEqual(future_mark({"opening_date": "2025-12-31"}), "2025-12-31")
		self.assertEqual(
			future_mark({"opening_date": "2026-10-31", "history": {"today": "2026-11-21"}}), "2026-11-21"
		)

	def test_bulk_try_again_runs_each_item(self):
		"""Round 4 B2: the bulk job holds the lock of the connection for all items, so the second item
		is not refused while the lock waits for the job's commit."""
		from quickbooks_migrate_sync.engine import review_actions
		from quickbooks_migrate_sync.engine.poll import lock_key

		record = next(
			r for r in self.data["history"]["records"]["Invoice"] if r.get("DocNumber") == "QMS-H19"
		)
		second = {**copy.deepcopy(record), "Id": "QMS-NEG2", "DocNumber": "QMS-NEG2"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", second), "In Review")
		base = f"v3/company/{self.connection.realm_id}/invoice"
		for item_record in (record, second):
			self.transport.add(
				"GET",
				f"{base}/{item_record['Id']}",
				200,
				{"Invoice": item_record},
				query={"minorversion": "75"},
			)
		names = [
			frappe.db.get_value(
				"QuickBooks Review Item",
				{"connection": self.connection.name, "qbo_id": r["Id"], "status": "Open"},
			)
			for r in (record, second)
		]
		self.addCleanup(lambda: frappe.cache.delete(lock_key(self.connection.name)))
		# Outside tests the lock is freed after the job's commit; the stub keeps it for the whole job.
		with mock.patch("quickbooks_migrate_sync.engine.poll.release_after_commit"):
			results = review_retry.run_many(names, review_actions.TRY_AGAIN)
		self.assertEqual([r.get("error") for r in results], [None, None])

	def test_an_edit_in_review_keeps_its_version_for_ignore(self):
		"""Round 4 I1: a paid invoice edit goes to review with its QBO version, so "Ignore" keeps the
		document Synced with that version, and the next payment-only change is no edit."""
		from quickbooks_migrate_sync.engine import review_actions

		self.run_changes(self.changes)
		edited = {**self.change("Invoice", "165"), "SyncToken": "9", "PrivateNote": "edited after payment"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", edited, sync=True), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": "165", "status": "Open"}
		)
		review_actions.act(item.name, review_actions.IGNORE, reason="keep ERPNext")
		self.assertEqual(self.row("Invoice", "165").status, "Synced")
		again = {**edited, "SyncToken": "10", "Balance": 0}
		self.assertEqual(inbound.process(self.ctx, "Invoice", again, sync=True), "Skipped")

	def test_a_closed_purchase_order_is_no_edit(self):
		"""Round 4 I2: QBO closes a purchase order when a bill is made from it; that is no edit."""
		order = self.change("PurchaseOrder", "180")
		self.assertEqual(
			material_hash(order), material_hash({**order, "POStatus": "Closed", "SyncToken": "5"})
		)


class TestSyncRound5(SyncTestCase):
	"""Phase 6 review round 5: the delete of an opening invoice after "Ignore", the first poll with
	no history, and the marks of an opening-period item."""

	def opening_invoice(self) -> dict:
		qbo_id = frappe.get_all(
			"QuickBooks Record Map",
			filters={
				"connection": self.connection.name,
				"qbo_entity": "Invoice",
				"reason": "Opening invoice.",
			},
			pluck="qbo_id",
			limit=1,
		)[0]
		return copy.deepcopy(next(r for r in self.data["invoices"] if r["Id"] == qbo_id))

	def test_a_delete_of_an_opening_invoice_goes_to_review_also_after_ignore(self):
		"""Round 5 B1: the rule reads the opening flag of the document, so "Ignore" (which writes its
		own reason on the row) does not let a later delete cancel the opening invoice."""
		from quickbooks_migrate_sync.engine import review_actions

		record = self.opening_invoice()
		changed = {**record, "SyncToken": "77", "PrivateNote": "changed"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", changed, sync=True), "In Review")
		item = frappe.get_doc(
			"QuickBooks Review Item",
			{"connection": self.connection.name, "qbo_id": record["Id"], "status": "Open"},
		)
		detail = frappe.parse_json(item.detail)
		self.assertEqual((detail.get("opening"), detail.get("date")), (1, record["TxnDate"]))
		with self.assertRaises(frappe.ValidationError):
			review_actions.act(item.name, review_actions.TRY_AGAIN)
		review_actions.act(item.name, review_actions.IGNORE, reason="the opening balance is right")
		document = self.row("Invoice", record["Id"]).document_name
		self.assertEqual(inbound.delete(self.ctx, "Invoice", record["Id"]), "In Review")
		self.assertEqual(inbound.delete(self.ctx, "Invoice", record["Id"]), "Skipped")
		self.assertEqual(frappe.db.get_value("Sales Invoice", document, "docstatus"), 1)

	def test_the_first_poll_reads_inventory_adjustments_with_no_history(self):
		"""Round 5 B2: the first poll after a migration with no history also reads the inventory
		adjustments through CDC, and warns about the days before the CDC look-back."""
		from quickbooks_migrate_sync.migrate.history_data import add_future

		calls = []

		class Client:
			def cdc(self, entities, since):
				calls.append((tuple(entities), since))
				return {"CDCResponse": []}

			def query(self, statement):
				return {"QueryResponse": {}}

		_changes, warnings = add_future(Client(), {}, "2025-12-31")
		self.assertEqual([c[0] for c in calls], [("InventoryAdjustment",)])
		# Phase 6 follow-up 2: the warning names the change date of CDC, not a range of dates.
		self.assertTrue(warnings and "2025-12-31" in warnings[0])


class TestSyncRound6(SyncTestCase):
	"""Phase 6 review round 6: future-dated inventory adjustments, the delete of an opening invoice
	with an open item, and an edit of an opening invoice in the sync."""

	def test_the_first_poll_keeps_future_dated_inventory_adjustments(self):
		"""Round 6 B1: the CDC read starts at the look-back, not at the mark, and has no upper date,
		so an adjustment dated after today comes in; a warning names what CDC cannot reach."""
		from frappe.utils import add_days, today

		from quickbooks_migrate_sync.migrate.history_data import CDC_DAYS, add_future

		later = str(add_days(today(), 10))
		calls = []

		class Client:
			def cdc(self, entities, since):
				calls.append(since)
				rows = [{"Id": "IA1", "TxnDate": later}, {"Id": "IA0", "TxnDate": today()}]
				return {"CDCResponse": [{"QueryResponse": [{"InventoryAdjustment": rows}]}]}

			def query(self, statement):
				return {"QueryResponse": {}}

		changes, warnings = add_future(Client(), {}, today())
		self.assertEqual(calls, [f"{add_days(today(), -CDC_DAYS)}T00:00:00"])
		self.assertEqual([r["Id"] for r in changes["InventoryAdjustment"]], ["IA1"])
		self.assertTrue(any(str(CDC_DAYS) in w for w in warnings))

	def test_a_delete_of_an_opening_invoice_with_an_open_edit_updates_the_item(self):
		"""Round 6 I1: when an edit of the opening invoice is in review, its delete updates that item,
		so "Ignore" of the edit cannot hide the delete."""
		record = TestSyncRound5.opening_invoice(self)
		changed = {**record, "SyncToken": "78", "PrivateNote": "changed"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", changed, sync=True), "In Review")
		self.assertEqual(inbound.delete(self.ctx, "Invoice", record["Id"]), "Skipped")
		item = frappe.get_doc(
			"QuickBooks Review Item",
			{"connection": self.connection.name, "qbo_id": record["Id"], "status": "Open"},
		)
		self.assertIn("deleted", item.summary)
		# Phase 6 follow-up 5: the invoice stays, and the item keeps the version of the edit.
		document = self.row("Invoice", record["Id"]).document_name
		self.assertEqual(frappe.db.get_value("Sales Invoice", document, "docstatus"), 1)
		self.assertEqual(frappe.parse_json(item.detail).get("sync_token"), "78")

	def test_an_edit_of_an_opening_invoice_goes_to_review_in_the_sync(self):
		"""Round 6, outside the scope: an edit that moves an opening invoice after the opening date
		goes to review and does not amend it, also when edits are not held."""
		record = TestSyncRound5.opening_invoice(self)
		document = self.row("Invoice", record["Id"]).document_name
		moved = {**record, "SyncToken": "79", "TxnDate": "2026-11-20", "PrivateNote": "moved"}
		self.assertEqual(inbound.process(self.ctx, "Invoice", moved, sync=True), "In Review")
		self.assertEqual(frappe.db.get_value("Sales Invoice", document, "docstatus"), 1)
		detail = frappe.parse_json(
			frappe.db.get_value(
				"QuickBooks Review Item",
				{"connection": self.connection.name, "qbo_id": record["Id"], "status": "Open"},
				"detail",
			)
		)
		self.assertEqual(detail.get("opening"), 1)
