"""The data patterns of the Exceptions page as rows of Check Your Data (engine/patterns_check.py)."""

from unittest.mock import patch

import frappe

from quickbooks_integration.engine import pattern_rules
from quickbooks_integration.engine.patterns_check import check_rows
from quickbooks_integration.setup.check_groups import CHECK_ROWS_HOOK, hook_rows
from quickbooks_integration.tests.test_review_design_patterns import DISCOUNT, NEGATIVE, PatternTestCase


class TestPatternsCheck(PatternTestCase):
	def test_the_hook_adds_one_row_for_each_pattern_with_records(self):
		self.item("301", NEGATIVE)
		self.item("302", NEGATIVE)
		self.item("303", DISCOUNT)
		self.assertIn("quickbooks_integration.engine.patterns_check.check_rows", frappe.get_hooks(CHECK_ROWS_HOOK))
		rows = {r["key"]: r for r in hook_rows(self.connection)}
		negative = rows["pattern:negative_lines"]
		self.assertEqual((negative["group"], negative["count"], negative["open"]), ("accounts", "2 records", True))
		self.assertEqual(negative["target"]["route"], ["quickbooks-review"])
		self.assertEqual(negative["target"]["options"], {"connection": self.connection.name, "pattern": "negative_lines"})
		# A suggestion that waits for approval still needs the user.
		discount = rows["pattern:discount_accounting"]
		self.assertEqual((discount["group"], discount["count"], discount["open"], discount["rule"]), ("prices", "1 record", True, ""))

	def test_an_approved_fix_makes_the_row_done_with_the_fix(self):
		self.item("311", DISCOUNT)
		with patch.object(pattern_rules, "run_fix", return_value=0):
			pattern_rules.save_rule(self.connection.name, "discount_accounting", "discount_accounting")
		row = next(r for r in check_rows(self.connection.name) if r["key"] == "pattern:discount_accounting")
		self.assertFalse(row["open"])
		self.assertTrue(row["rule"])

	def test_a_connection_with_no_open_records_adds_no_row(self):
		self.assertEqual(check_rows(self.connection), [])
