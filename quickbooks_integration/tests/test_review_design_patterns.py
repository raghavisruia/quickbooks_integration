"""The Exceptions page of 20 Dec 2026: data patterns, their fixes, and the page data.

The review items are made with send_to_review on a test connection, with the causes that the
mappers write. No item and no rule reads a name of a customer, a supplier or an account.
"""

from unittest.mock import patch

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.engine import pattern_rules, patterns_view, review_actions
from quickbooks_integration.engine.patterns import BY_ID, PATTERNS, cause_regex, pattern_of
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.quickbooks_integration.page.quickbooks_review import quickbooks_review as page
from quickbooks_integration.tests.utils import READER_USER, ReplayTestCase, ensure_user, make_connection

NEGATIVE = "A line has a negative quantity, which an ERPNext invoice cannot hold, so post the document by hand."
DISCOUNT = "A discount line needs discount accounting, so turn it on in Selling Settings and try again."
TAX = "The QuickBooks tax code {0} has no mapping, so map it in the Map taxes step."
HISTORY = {"scope": "history", "accounts": {"Sales": -80, "Debtors": 80}, "date": "2026-03-03"}


class PatternTestCase(ReplayTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qbo_patterns")
		self.addCleanup(frappe.db.rollback, save_point="qbo_patterns")
		self.connection = make_connection(f"98{frappe.generate_hash(length=6)}")
		self.enqueue = patch("frappe.enqueue").start()
		self.addCleanup(patch.stopall)

	def item(self, qbo_id, summary, category="Unsupported Structure", detail=None, entity="Invoice"):
		return send_to_review(self.connection.name, entity, qbo_id, summary, 80, detail or dict(HISTORY), category)


class TestPatternOf(PatternTestCase):
	def test_each_cause_of_each_pattern_finds_its_pattern(self):
		for pattern in PATTERNS:
			for cause in pattern.causes:
				summary = cause.format("Invoice", "1203")
				row = {"category": pattern.category, "summary": summary, "detail": {}}
				self.assertEqual(pattern_of(row).id, pattern.id, summary)

	def test_a_scope_finds_the_template_patterns(self):
		self.assertEqual(pattern_of({"category": "Unsupported Structure", "summary": "x", "detail": {"scope": "recurring"}}).id, "recurring")
		self.assertEqual(pattern_of({"category": "Unsupported Structure", "summary": "x", "detail": '{"scope": "budget"}'}).id, "budgets")

	def test_another_category_or_cause_is_an_individual_record(self):
		self.assertIsNone(pattern_of({"category": "Total Mismatch", "summary": NEGATIVE, "detail": {}}))
		self.assertIsNone(pattern_of({"category": "Unsupported Structure", "summary": "Something new happened.", "detail": {}}))
		self.assertIsNone(pattern_of({"category": "Tax Not Mapped", "summary": TAX.format("CA 7%"), "detail": {}}))

	def test_a_placeholder_matches_any_text_and_nothing_more(self):
		regex = cause_regex("The tax {0} has no code.")
		self.assertTrue(regex.match("The tax CA 7.25% (QuickBooks) has no code."))
		self.assertFalse(regex.match("The tax CA has no code. More text"))

	def test_each_pattern_has_a_group_and_fixes_of_a_known_kind(self):
		from quickbooks_integration.engine.patterns import GROUPS, KEEP

		groups = {g[0] for g in GROUPS}
		for pattern in PATTERNS:
			self.assertIn(pattern.group, groups)
			self.assertTrue(any(o.kind == KEEP for o in pattern.options), pattern.id)
			if pattern.suggestion:
				self.assertIsNotNone(pattern.option(pattern.suggestion))


class TestExceptionsPage(PatternTestCase):
	def test_the_page_groups_patterns_and_records(self):
		self.item("201", NEGATIVE)
		self.item("202", NEGATIVE)
		self.item("203", DISCOUNT)
		single = self.item("204", TAX.format("CA 7%"), category="Tax Not Mapped")
		data = page.get_exceptions(self.connection.name)
		states = {p["id"]: (p["state"], p["count"]) for p in data["patterns"]}
		self.assertEqual(states, {"negative_lines": ("manual", 2), "discount_accounting": ("awaiting", 1)})
		self.assertEqual([r.name for r in data["records"]], [single])
		self.assertEqual(data["records"][0]["lines"], [["Sales", -80.0], ["Debtors", 80.0]])
		self.assertNotIn("detail", data["records"][0])
		self.assertEqual(data["summary"], {"manual": 2, "manual_patterns": 1, "manual_other": 1, "manual_records": 3, "auto": 1, "awaiting": 1})
		self.assertEqual(len(data["categories"]), 8)
		negative = next(p for p in data["patterns"] if p["id"] == "negative_lines")
		self.assertEqual((negative["amount"], negative["accounts"], negative["types"]), (160.0, 2, "Invoice"))

	def test_the_pattern_screen_has_the_fixes_and_samples(self):
		for n in range(7):
			self.item(f"30{n}", NEGATIVE)
		p = page.get_pattern(self.connection.name, "negative_lines")
		self.assertEqual([o["id"] for o in p["options"]], ["keep", "skip"])
		self.assertEqual(len(p["samples"]), patterns_view.SAMPLES)
		self.assertEqual(p["samples"][0]["date"], "2026-03-03")
		self.assertEqual(p["count"], 7)
		self.assertTrue(p["intro"] and p["question"] and p["rule"])

	def test_an_unknown_pattern_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			page.get_pattern(self.connection.name, "no_such_pattern")

	def test_an_empty_connection_has_nothing_to_review(self):
		data = page.get_exceptions(self.connection.name)
		self.assertEqual((data["patterns"], data["records"]), ([], []))
		self.assertEqual(data["summary"]["manual"], 0)


class TestPatternRules(PatternTestCase):
	def test_approving_a_suggestion_turns_the_setting_on_and_retries_the_waiting_records(self):
		frappe.db.set_single_value("Selling Settings", "enable_discount_accounting", 0)
		names = [self.item("401", DISCOUNT), self.item("402", DISCOUNT)]
		result = page.save_pattern(self.connection.name, "discount_accounting", "discount_accounting")
		self.assertEqual((result["waiting"], result["queued"]), (2, 2))
		self.assertEqual(frappe.db.get_single_value("Selling Settings", "enable_discount_accounting"), 1)
		kwargs = self.enqueue.call_args.kwargs
		self.assertEqual((kwargs["action"], sorted(kwargs["names"])), (review_actions.TRY_AGAIN, sorted(names)))
		pattern = next(p for p in page.get_exceptions(self.connection.name)["patterns"] if p["id"] == "discount_accounting")
		self.assertEqual((pattern["state"], pattern["fix_label"]), ("approved", "Turn On Discount Accounting"))
		self.assertEqual(frappe.db.get_value("QuickBooks Pattern Rule", result["rule"], "approved_by"), frappe.session.user)

	def test_a_later_record_of_an_approved_pattern_gets_its_fix_at_once(self):
		self.item("501", NEGATIVE)
		page.save_pattern(self.connection.name, "negative_lines", "skip")
		self.enqueue.reset_mock()
		new = self.item("502", NEGATIVE)
		kwargs = self.enqueue.call_args.kwargs
		self.assertEqual((kwargs["action"], kwargs["names"]), (review_actions.IGNORE, [new]))
		self.assertIn("Lines with a Negative Quantity", kwargs["reason"])

	def test_an_update_of_an_item_does_not_run_the_fix_again(self):
		"""A retry that stays in review updates its item: the fix must not run in a loop."""
		self.item("601", NEGATIVE)
		page.save_pattern(self.connection.name, "negative_lines", "skip")
		self.enqueue.reset_mock()
		self.item("601", NEGATIVE)
		self.enqueue.assert_not_called()

	def test_keep_saves_the_choice_and_changes_nothing(self):
		self.item("701", NEGATIVE)
		result = page.save_pattern(self.connection.name, "negative_lines", "keep")
		self.assertEqual(result["queued"], 0)
		self.enqueue.assert_not_called()
		self.assertEqual(pattern_rules.rules_of(self.connection.name)["negative_lines"].fix, "keep")

	def test_changing_the_fix_updates_the_one_rule(self):
		self.item("801", NEGATIVE)
		page.save_pattern(self.connection.name, "negative_lines", "keep")
		page.save_pattern(self.connection.name, "negative_lines", "skip")
		rules = frappe.get_all("QuickBooks Pattern Rule", filters={"connection": self.connection.name}, pluck="fix")
		self.assertEqual(rules, ["skip"])

	def test_a_fix_runs_only_on_records_that_take_its_action(self):
		"""An opening item cannot be tried again, so a retry fix leaves it out."""
		self.item("901", DISCOUNT, detail={"scope": "history", "opening": 1})
		result = page.save_pattern(self.connection.name, "discount_accounting", "discount_accounting")
		self.assertEqual(result["queued"], 0)
		self.enqueue.assert_not_called()

	def test_unknown_patterns_and_fixes_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			page.save_pattern(self.connection.name, "nope", "keep")
		with self.assertRaises(frappe.ValidationError):
			page.save_pattern(self.connection.name, "negative_lines", "discount_accounting")

	def test_a_reader_cannot_choose_a_fix(self):
		ensure_user(READER_USER, ["Accounts Manager"])
		self.item("951", NEGATIVE)
		with set_user(READER_USER), self.assertRaises(frappe.PermissionError):
			page.save_pattern(self.connection.name, "negative_lines", "skip")

	def test_the_sync_continues_only_when_nothing_waits_for_the_user(self):
		self.connection.db_set("paused", 1)
		self.item("961", NEGATIVE)
		with self.assertRaises(frappe.ValidationError):
			page.continue_sync(self.connection.name)
		page.save_pattern(self.connection.name, "negative_lines", "keep")
		self.assertEqual(page.continue_sync(self.connection.name), {"paused": 0})

	def test_each_suggestion_is_a_fix_the_app_can_run_alone(self):
		"""A suggestion runs after one approval, so it never needs an input of the user."""
		for pattern in PATTERNS:
			if pattern.suggestion:
				self.assertNotEqual(BY_ID[pattern.id].option(pattern.suggestion).kind, "keep")
