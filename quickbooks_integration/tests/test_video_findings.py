"""Defects that the video runs found on real data (finding 3).

The masters class maps the recorded US masters once. In that realm the item "Gardening" posts to
"Landscaping Services", a parent account, and "Mastercard" is a credit card account.
"""

import frappe

from quickbooks_integration.mappers.outbound.refs import OutboundContext
from quickbooks_integration.tests.test_masters import COMPANY, MastersTestCase

GARDENING, LANDSCAPING = "6", "45"
CHECKING, SAVINGS, MASTERCARD = "35", "36", "41"


class TestVideoFindings(MastersTestCase):
	def account(self, qbo_id: str) -> str:
		return self.doc_for("Account", qbo_id).name

	def test_finding_3_an_item_default_never_holds_a_group_account(self):
		"""Finding 3: an item of a QBO parent account gets its "QuickBooks own" ledger, so an
		invoice can post it. QBO still gets the parent account for that ledger."""
		group = self.account(LANDSCAPING)
		self.assertEqual(frappe.db.get_value("Account", group, "is_group"), 1)
		item = self.doc_for("Item", GARDENING)
		income = next(r.income_account for r in item.item_defaults if r.company == COMPANY)
		self.assertEqual(frappe.db.get_value("Account", income, "is_group"), 0)
		self.assertEqual(frappe.db.get_value("Account", income, "parent_account"), group)
		ctx = OutboundContext(self.connection, None, True)
		self.assertEqual(ctx.ref("Account", income), {"value": LANDSCAPING})
		for row in frappe.get_all(
			"Item Default", filters={"company": COMPANY}, fields=["income_account", "expense_account"]
		):
			for account in (row.income_account, row.expense_account):
				if account:
					self.assertEqual(frappe.db.get_value("Account", account, "is_group"), 0, account)
