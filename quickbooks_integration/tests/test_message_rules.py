"""The words of the sync engine, the API layer, and the mappers (UX pass of the messages).

Each test is named as the rule it keeps. A message is one sentence: the cause first, then the fix,
in words that the user can find on the screen. A class name, a traceback, or a raw QuickBooks
entity name never reaches the user, and no sentence promises what the app will not do.
"""

import json
import textwrap
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.api import errors, retry_texts
from quickbooks_integration.api.transport import Response, TransportError
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine import retry as retry_engine
from quickbooks_integration.tests.test_errors import response_for
from quickbooks_integration.tests.test_gate import load_script
from quickbooks_integration.tests.utils import make_connection


def fault(code: str, message: str, detail: str = "") -> Response:
	body = {
		"Fault": {"Error": [{"Message": message, "Detail": detail, "code": code}], "type": "ValidationFault"}
	}
	return Response(400, {}, json.dumps(body))


class TestMessageRules(IntegrationTestCase):
	def test_every_throw_title_and_message_are_translated(self):
		"""A title or a message as a plain literal or an f-string reaches no translator."""
		audit = load_script("audit_conventions")
		bad = textwrap.dedent(
			"""
			import frappe
			from frappe import _
			def a(x):
				frappe.throw(_("Translated."), title="Plain Title")
			def b(x):
				frappe.throw(f"Row {x} is wrong.", title=_("Wrong Row"))
			def c(x):
				frappe.throw(_("Row {0} is wrong.").format(x), title=_("Wrong Row"))
			"""
		)
		messages = [f.message for f in audit.audit_source(bad, "sample.py")]
		self.assertEqual(
			messages,
			["frappe.throw title is not wrapped in _()", "frappe.throw message is not wrapped in _()"],
		)

	def test_an_exception_class_name_never_goes_into_a_text(self):
		"""`type(e).__name__` in a stored text showed "KeyError: 'x'" on the sync page."""
		audit = load_script("audit_conventions")
		bad = textwrap.dedent(
			"""
			import frappe
			def a(e):
				reason = f"{type(e).__name__}: {e}"
				frappe.log_error(title=f"Failed: {type(e).__name__}")
			"""
		)
		findings = [f for f in audit.audit_source(bad, "sample.py") if "class name" in f.message]
		self.assertEqual([f.line for f in findings], [4], "a log title may keep the class name")
		app = [f for f in audit.audit_files(audit.PACKAGE_DIR) if "class name" in f.message]
		self.assertEqual(app, [])

	def test_a_failed_record_shows_a_sentence_never_a_class_name(self):
		"""A fault in the code reads as one plain sentence; a user error keeps its own sentence."""
		self.assertEqual(errors.failure_reason(KeyError("qbo_id")), errors.fault_reason())
		self.assertNotIn("KeyError", errors.failure_reason(KeyError("qbo_id")))
		self.assertEqual(
			errors.failure_reason(frappe.ValidationError("Select a <b>warehouse</b>.")), "Select a warehouse."
		)
		timeout = TransportError("timeout", "HTTPSConnectionPool(host=x): Read timed out.")
		self.assertNotIn("HTTPSConnectionPool", errors.failure_reason(timeout))
		self.assertIn("Error Log", errors.fault_reason())

	def test_wrong_app_keys_and_a_lapsed_sign_in_get_different_fixes(self):
		"""Two causes that look alike get two sentences, each with the fix that works."""
		keys = errors.classify_error(Response(400, {}, '{"error": "invalid_client"}'))
		grant = errors.classify_error(Response(400, {}, '{"error": "invalid_grant"}'))
		self.assertEqual(keys.kind, errors.KIND_AUTH)
		self.assertEqual(grant.kind, errors.KIND_AUTH)
		self.assertIn("Client ID", keys.message)
		self.assertIn("connect to QuickBooks again", grant.message)
		self.assertNotIn("credentials", grant.message)

	def test_no_message_sends_the_user_to_a_log_row_that_is_not_written_yet(self):
		"""An error row of the API log is a deferred insert, so "check the API log" found nothing."""
		cases = [response_for(name) for name in ("401", "429", "5010", "6210", "6240", "610", "unreadable")]
		cases += [Response(418, {}, "{}"), Response(400, {}, "{}"), TransportError("timeout", "x")]
		for case in cases:
			with self.subTest(case=case):
				message = errors.classify_error(case).message
				self.assertNotIn("API log", message)
				self.assertNotIn("record map", message)

	def test_a_common_quickbooks_refusal_gets_a_sentence_with_its_fix(self):
		"""The common refusals get a sentence of the app; others keep the short QuickBooks name in
		brackets. The raw detail stays in the log."""
		reference = errors.classify_error(
			fault("2500", "Invalid Reference Id", "Accounts element id 81 not found")
		)
		self.assertIn("check the mappings", reference.message)
		self.assertNotIn("element id", reference.message)
		business = errors.classify_error(
			fault(
				"6000",
				"A business validation error has occurred while processing your request",
				"Business Validation Error: You must select a product/service or an account for each split line",
			)
		)
		self.assertEqual(
			business.message,
			"QuickBooks refused the document: You must select a product/service or an account for each split line.",
		)
		other = errors.classify_error(fault("2010", "Request has invalid or unsupported property"))
		self.assertEqual(
			other.message,
			"QuickBooks refused the data (Request has invalid or unsupported property), so correct it and try again.",
		)
		auth_style = errors.classify_error(fault("9999", "message=Unknown; errorCode=009999"))
		self.assertNotIn("errorCode", auth_style.message)

	def test_a_retry_promise_ends_after_the_last_automatic_try(self):
		"""After the fifth try, "the app tries again later" is no longer true: the row asks for Retry."""
		# This test is about the tries, not the wait between them (14 Dec 2026).
		skip_wait = mock.patch.object(retry_engine, "due", return_value=True)
		skip_wait.start()
		self.addCleanup(skip_wait.stop)
		later = retry_texts.retry_message("timeout")
		self.assertIn("tries again later", later)
		stopped = retry_texts.stopped_reason(later, 5)
		self.assertEqual(stopped, "QuickBooks did not answer in time on 5 tries, so click Retry.")
		self.assertEqual(retry_texts.stopped_reason("Select a warehouse.", 5), "Select a warehouse.")

		from quickbooks_integration.engine import retry

		connection = make_connection("9700000000000001")
		row = record_map.store(connection.name, "Invoice", {"Id": "QMS-MSG-1"}, "Failed", reason=later)
		row.db_set({"retryable": 1, "retry_count": 4})
		with mock.patch.object(retry, "retry_row"):
			retry.retry_connection(connection)
		row.reload()
		self.assertEqual(row.reason, "QuickBooks did not answer in time on 5 tries, so click Retry.")

	def test_a_step_the_user_waits_for_never_promises_an_automatic_retry(self):
		"""A setup step or a job that the user started has no retry job behind it."""
		timeout = TransportError("timeout", "read timed out")
		self.assertIn("tries again later", errors.classify_error(timeout).message)
		self.assertEqual(errors.action_message(timeout), "QuickBooks did not answer in time, so try again.")
		self.assertEqual(
			errors.action_message(response_for("6240")), errors.classify_error(response_for("6240")).message
		)

	def test_each_retry_sentence_has_a_stopped_and_a_now_form(self):
		"""Every retryable sentence can turn into the sentence after the last try and the sentence of
		a step the user waits for, so no promise stays on a screen where it is false."""
		for key, (later, stopped, now) in retry_texts._texts().items():
			with self.subTest(key=key):
				self.assertIn("{0}", stopped)
				self.assertIn("Retry", stopped)
				self.assertNotIn("the app tries", now)
				self.assertTrue(later.endswith("tries again later.") or later.endswith("document later."))

	def test_a_missing_dependency_is_retried_and_named_in_plain_words(self):
		"""A record that waits for its supplier gets the retry job, so "waits for it" is true. The
		sentence says "Supplier", not the QuickBooks entity name "Vendor"."""
		from quickbooks_integration.engine import inbound
		from quickbooks_integration.engine.mapper import MapperContext

		connection = make_connection("9700000000000002")
		ctx = MapperContext.for_connection(connection)
		with self.assertRaises(frappe.ValidationError) as caught:
			ctx.require("Vendor", {"value": "58"})
		self.assertTrue(inbound.is_retryable(caught.exception))
		self.assertIn("Supplier 58 is not in ERPNext yet", str(caught.exception))
		self.assertNotIn("Vendor", str(caught.exception))


class TestStatusWords(IntegrationTestCase):
	def test_last_synced_is_stamped_only_after_a_sync_that_worked(self):
		"""A failure or a review is no sync: "Last synced" keeps the time of the last one that worked."""
		from quickbooks_integration.engine import outbound

		doc = mock.Mock(doctype="Sales Invoice", name="X")
		doc.meta.has_field.return_value = True
		for status, stamped in (("Failed", False), ("In Review", False), ("Synced", True)):
			with self.subTest(status=status), mock.patch.object(frappe.db, "set_value") as set_value:
				outbound.mark_form(doc, "C", status, None)
				values = set_value.call_args.args[2]
				self.assertEqual("qbo_last_synced" in values, stamped)

	def test_a_stuck_queue_reads_not_sent_on_the_form(self):
		"""A calm blue "Queued" with no job behind it is a lie: the form says "Not sent" in orange,
		and offers Retry to a user who can write the connection."""
		from frappe.utils import add_to_date, now_datetime

		from quickbooks_integration.api import document_sync

		old = frappe._dict(
			status="Queued", pending_operation="create", modified=add_to_date(now_datetime(), hours=-2)
		)
		fresh = frappe._dict(old, modified=now_datetime())
		self.assertTrue(document_sync.is_stuck(old))
		self.assertFalse(document_sync.is_stuck(fresh))
		with mock.patch.object(frappe, "has_permission", return_value=True):
			words = document_sync.not_sent({"connection": "C"})
		self.assertEqual((words["label"], words["theme"], words["can_retry"]), ("Not sent", "orange", True))
		from quickbooks_integration.engine.monitor_rows import not_sent

		self.assertEqual(words["text"], not_sent(True)["text"], "the form and the page say the same")
		with mock.patch.object(frappe, "has_permission", return_value=False):
			words = document_sync.not_sent({"connection": "C"})
		self.assertFalse(words["can_retry"])
		self.assertIn("A QuickBooks Manager", words["text"])

	def test_an_excluded_record_with_no_reason_still_says_why(self):
		"""An "Excluded" badge with an empty hover card leaves the user guessing."""
		from quickbooks_integration.api import document_sync

		status = document_sync.row_status(frappe._dict(status="Excluded", reason=None), 1)
		self.assertTrue(status["text"])

	def test_an_old_sign_in_link_names_a_fix_for_both_starts(self):
		"""The sign-in can start on the form (Connect to QuickBooks) or in the setup page (Sign in with
		Intuit), so the text names neither button."""
		from quickbooks_integration.api import oauth

		text = oauth.state_refusal()
		self.assertIn("sign in", text)
		self.assertNotIn("Connect to QuickBooks", text)
		self.assertNotIn("Sign in with Intuit", text)
		self.assertNotIn("from the form", text)
		self.assertNotIn("state", text)


class TestReviewWords(IntegrationTestCase):
	def test_a_tax_rate_in_a_summary_is_named_not_numbered(self):
		"""A raw QuickBooks rate id ("7") is nothing a user can find; the Tax Map row has its name."""
		from quickbooks_integration.mappers.transactions.tax import rate_name

		maps = [{"qbo_rates": json.dumps([{"id": "7", "name": "California", "side": "Sales"}])}]
		self.assertEqual(rate_name(maps, "7"), "California")
		self.assertEqual(rate_name(maps, "8"), "8", "an unknown rate keeps its id rather than a blank")

	def test_every_mapper_summary_ends_with_a_fix(self):
		"""Each review or exclusion reason of the mappers says what to do, so it has "so", "then",
		or a verb of the fix (cause, then fix)."""
		import ast
		from pathlib import Path

		# An exclusion that states a fact needs no fix: the record has nothing to bring in.
		facts = {
			"The QuickBooks payment has a zero total and applies no document.",
			"ERPNext has no currency {0}.",
			"The bundle has no lines.",
			"The bundle line item {0} is not in ERPNext yet.",
		}
		root = Path(frappe.get_app_path("quickbooks_integration", "mappers"))
		missing = []
		for path in root.rglob("*.py"):
			for node in ast.walk(ast.parse(path.read_text())):
				if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_" and node.args):
					continue
				text = node.args[0].value if isinstance(node.args[0], ast.Constant) else ""
				sentence = text.endswith(".") and " " in text
				if (
					sentence
					and text not in facts
					and not any(w in text for w in (" so ", "then", "Posts to"))
				):
					missing.append(f"{path.name}:{node.lineno}: {text}")
		self.assertEqual(missing, [])
