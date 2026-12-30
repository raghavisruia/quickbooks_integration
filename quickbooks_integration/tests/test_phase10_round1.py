"""The blockers of the phase 10 full review, round 1 (docs/phase-reports/phase-10.md)."""

import json
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.api import batch
from quickbooks_integration.api.errors import KIND_AUTH, KIND_THROTTLE, KIND_VALIDATION
from quickbooks_integration.mappers.outbound.refs import OutboundReview
from quickbooks_integration.mappers.transactions.base import ReviewNeeded


class Client:
	"""A client that answers each batch from a list of answers and keeps each call."""

	def __init__(self, answers):
		self.connection = frappe._dict(batch_size=10)
		self.answers, self.calls = list(answers), []

	def request(self, method, path, **kwargs):
		self.calls.append((method, path, kwargs))
		return self.answers.pop(0)


class TestPhase10Round1(IntegrationTestCase):
	def test_a1_a_batch_read_sends_no_fixed_request_id_and_reads_each_page(self):
		"""Area A B1 and I4: a batch read is not idempotent (no fixed request id), a full page asks
		for the next one, and the size stays within 10 to 30."""
		full = [{"Id": str(n)} for n in range(1000)]
		client = Client(
			[
				{
					"BatchItemResponse": [
						{"bId": "0", "QueryResponse": {"Item": full}},
						{"bId": "1", "QueryResponse": {}},
					]
				},
				{
					"BatchItemResponse": [
						{"bId": "0", "QueryResponse": {"Item": [{"Id": "1000"}]}},
						{"bId": "1", "QueryResponse": {}},
					]
				},
			]
		)
		found = batch.query_many(
			client,
			{"Item": ("Item", lambda s: f"select Item {s}"), "Term": ("Term", lambda s: f"select Term {s}")},
		)
		self.assertEqual((len(found["Item"]), found["Term"]), (1001, []))
		self.assertTrue(all(call[2]["idempotent"] is False for call in client.calls))
		second = client.calls[1][2]["payload"]["BatchItemRequest"]
		# The first answer held 1,000 objects, so the empty Term page may be cut short: it is read again.
		self.assertEqual(
			second, [{"bId": "0", "Query": "select Item 1001"}, {"bId": "1", "Query": "select Term 1"}]
		)
		self.assertEqual(
			[batch.batch_size(frappe._dict(batch_size=n)) for n in (0, 5, 50, 20)], [30, 10, 30, 20]
		)

	def test_f32_a_page_cut_short_by_the_batch_limit_is_read_again(self):
		"""F32: Intuit caps one batch response at 1,000 objects. Two lists of 700 records each come
		back as 700 and 300 in the first response, and the second list must not stop at 300."""
		lists = {key: [{"Id": f"{key}-{n}"} for n in range(700)] for key in ("Item", "Term")}

		class CappedClient(Client):
			def request(self, method, path, **kwargs):
				self.calls.append((method, path, kwargs))
				room, answers = batch.MAX_QUERY_RESULTS, []
				for item in kwargs["payload"]["BatchItemRequest"]:
					key, start = item["Query"].split()[1], int(item["Query"].split()[2])
					page = lists[key][start - 1 : start - 1 + batch.MAX_QUERY_RESULTS][:room]
					room -= len(page)
					answers.append({"bId": item["bId"], "QueryResponse": {key: page}})
				return {"BatchItemResponse": answers}

		found = batch.query_many(
			CappedClient([]),
			{key: (key, lambda s, key=key: f"select {key} {s}") for key in lists},
		)
		self.assertEqual(found, lists)

	def test_a1_a_fault_of_one_operation_keeps_its_kind(self):
		"""Area A I6: a fault of one batch operation is classified by its code."""
		for code, kind in (("3200", KIND_AUTH), ("3001", KIND_THROTTLE), ("4001", KIND_VALIDATION)):
			error = batch.fault_error({"Error": [{"code": code, "Message": "x"}]})
			self.assertEqual(error.info.kind, kind, code)

	def test_b1_an_in_review_row_with_a_live_document_is_an_edit(self):
		"""Area B B1: a pushed document in review (Total Mismatch) that QBO changes is an edit of
		that document, not a new record; and a posting closes no outbound item."""
		from quickbooks_integration.engine import inbound

		row = frappe._dict(
			status="In Review", document_type="Sales Invoice", document_name="QMS-SI", qbo_sync_token="1"
		)
		with mock.patch.object(inbound.frappe.db, "get_value", return_value=1):
			self.assertTrue(inbound.changed_after_import(row, {"SyncToken": "2"}))
		with mock.patch.object(inbound.frappe, "get_all", return_value=[]) as get_all:
			inbound.resolve_reviews("QMS", "Invoice", "1")
		self.assertEqual(get_all.call_args.kwargs["filters"]["direction"], ("!=", "Outbound"))

	def test_c1_a_foreign_balance_goes_to_review(self):
		"""Area C B1: a balance on an account in a second currency goes to review with its home
		amount on the account and on the temporary opening account; it is not posted."""
		from quickbooks_integration.migrate import opening_ledger

		ctx = frappe._dict(
			connection=frappe._dict(name="QMS"),
			currency="GBP",
			temp_account="QMS Temp",
			data={"trial_balance": {"9": 120.0}},
			require=lambda _entity, _id: "QMS USD Bank",
		)
		values = {("QMS USD Bank", "account_currency"): "USD"}
		with (
			mock.patch.object(opening_ledger, "ledger_for", side_effect=lambda a: a),
			mock.patch("quickbooks_integration.migrate.opening_parties.employee_balances", return_value={}),
			mock.patch.object(
				opening_ledger.frappe,
				"get_cached_value",
				side_effect=lambda _dt, name, field: (
					("Asset", "Bank") if isinstance(field, list) else values.get((name, field))
				),
			),
			mock.patch("quickbooks_integration.engine.review.send_to_review") as review,
		):
			self.assertEqual(opening_ledger.ledger_lines(ctx), ([], []))
		detail = review.call_args.args[5]
		self.assertEqual(detail["accounts"], {"QMS USD Bank": 120.0, "QMS Temp": -120.0})

	def test_d1_d4_wrong_postings_go_to_review(self):
		"""Area D B1, B3, B4: an invoice with a deposit, a paid debit note, and a write-off on an
		invoice or a bill go to review; area D B2: the A/R account comes from ARAccountRef."""
		from quickbooks_integration.mappers.outbound import purchases, sales
		from quickbooks_integration.mappers.transactions import party_account
		from quickbooks_integration.mappers.transactions import sales as inbound_sales

		with self.assertRaises(ReviewNeeded):
			inbound_sales.invoice(None, {"Deposit": 50})
		with self.assertRaises(OutboundReview):
			purchases.purchase_lines(None, frappe._dict(is_return=1, is_paid=1, taxes=[]))
		with self.assertRaises(OutboundReview):
			purchases.purchase_lines(None, frappe._dict(write_off_amount=5, taxes=[]))
		with self.assertRaises(OutboundReview):
			sales.sales_payload(None, frappe._dict(write_off_amount=5))
		ctx = frappe._dict(
			currency="USD", company="QMS", lookup=lambda _entity, ref: "QMS AR (USD)" if ref else None
		)
		with mock.patch("quickbooks_integration.mappers.masters.account.ledger_for", side_effect=lambda a: a):
			found = party_account.party_account(ctx, {"ARAccountRef": {"value": "7"}}, "Sales Invoice", "USD")
		self.assertEqual(found, {"debit_to": "QMS AR (USD)"})
		self.assertEqual(
			json.loads(json.dumps(party_account.party_account(ctx, {}, "Sales Invoice", "USD"))), {}
		)
