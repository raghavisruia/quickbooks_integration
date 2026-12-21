"""Defects that the video runs found on real data (findings 3, 5, 6, 7, and 8).

The masters class maps the recorded US masters once. In that realm the item "Gardening" posts to
"Landscaping Services", a parent account, and "Mastercard" is a credit card account.
"""

from pathlib import Path

import frappe

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.mappers.outbound.masters import account_kind
from quickbooks_integration.mappers.outbound.payments import pay_type
from quickbooks_integration.mappers.outbound.refs import OutboundContext
from quickbooks_integration.migrate.masters import run_entity
from quickbooks_integration.setup.readiness import bundles
from quickbooks_integration.setup.taxes import clear_unmapped_defaults, load_and_map
from quickbooks_integration.tests.test_masters import COMPANY, MastersTestCase

APP = Path(__file__).resolve().parents[1]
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

	def test_finding_5_counts_of_one_use_the_singular(self):
		"""Finding 5: each count text has a singular form for 1, in _() or __()."""
		self.assertIn(
			"1 bundle becomes a Product Bundle.",
			bundles({"Item": [{"Name": "B", "Type": "Group"}]})["detail"],
		)
		self.assertIn(
			"2 bundles become", bundles({"Item": [{"Name": n, "Type": "Group"} for n in "AB"]})["detail"]
		)
		texts = {
			"public/js/quickbooks_setup/steps_done.js": '__("1 record waits in Exceptions")',
			"public/js/quickbooks_setup/steps_migrate.js": '__("Stop this template in QuickBooks first.',
			"quickbooks_integration/page/quickbooks_sync_monitor/quickbooks_sync_monitor.js": '__("QuickBooks tries 1 record again.")',
			"quickbooks_integration/page/quickbooks_review/quickbooks_review_dialogs.js": '__("1 custom field is not synced.")',
		}
		for path, text in texts.items():
			self.assertIn(text, (APP / path).read_text(), path)
		# The Exceptions page of 20 Dec 2026 runs a fix of a pattern as one job (the pattern screen).
		review = (APP / "quickbooks_integration/page/quickbooks_review/quickbooks_review_pattern.js").read_text()
		self.assertIn('__("The fix runs on 1 record as a job.', review)

	def test_finding_6_each_bank_and_card_account_gets_a_bank_account(self):
		"""Finding 6: a QBO bank or credit card account gets a company Bank Account, once."""
		for qbo_id in (CHECKING, SAVINGS, MASTERCARD):
			account = self.account(qbo_id)
			bank_account = frappe.get_doc("Bank Account", {"account": account})
			self.assertEqual(bank_account.company, COMPANY)
			self.assertEqual(bank_account.is_company_account, 1)
			self.assertEqual(bank_account.is_credit_card, 1 if qbo_id == MASTERCARD else 0)
			self.assertTrue(frappe.db.exists("Bank", bank_account.bank))
		before = frappe.db.count("Bank Account", {"company": COMPANY})
		ctx = MapperContext.for_connection(self.connection)
		ctx.data = self.data
		run_entity(ctx, registry.get("Account"), self.data["Account"])
		self.assertEqual(frappe.db.count("Bank Account", {"company": COMPANY}), before)

	def test_finding_7_an_unmapped_tax_template_is_not_the_default(self):
		"""Finding 7: on path 1 the tax step clears the default of a template with no QBO tax
		code. A template that a Tax Map row uses stays the default."""
		tax_account = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Tax", "is_group": 0}
		)
		standard = {}
		for doctype in ("Sales Taxes and Charges Template", "Purchase Taxes and Charges Template"):
			doc = frappe.get_doc(
				{
					"doctype": doctype,
					"title": "QMS-TEST ST 6%",
					"company": COMPANY,
					"taxes": [
						{
							"charge_type": "On Net Total",
							"account_head": tax_account,
							"rate": 6,
							"description": "ST 6%",
						}
					],
				}
			).insert()
			frappe.db.set_value(doctype, doc.name, "is_default", 1)
			standard[doctype] = doc.name
		load_and_map(self.connection, QuickBooksClient(self.connection))
		for doctype, name in standard.items():
			self.assertEqual(frappe.db.get_value(doctype, name, "is_default"), 0, doctype)
		mapped = frappe.db.get_value(
			"QuickBooks Tax Map", {"connection": self.connection.name, "status": "Mapped"}, "sales_template"
		)
		self.assertTrue(mapped)
		frappe.db.set_value("Sales Taxes and Charges Template", mapped, "is_default", 1)
		clear_unmapped_defaults(self.connection)
		self.assertEqual(frappe.db.get_value("Sales Taxes and Charges Template", mapped, "is_default"), 1)

	def test_finding_8_a_credit_card_account_is_a_bank_type_account(self):
		"""Finding 8: a QBO credit card account is an ERPNext "Bank" account, so the bank tools and
		the Banking app can use it. Outbound it stays a credit card account in QBO."""
		card = frappe.get_doc("Account", self.account(MASTERCARD))
		self.assertEqual((card.account_type, card.root_type), ("Bank", "Liability"))
		self.assertEqual(account_kind(card), "Credit Card")
		self.assertEqual(account_kind(frappe.get_doc("Account", self.account(CHECKING))), "Bank")
		ctx = OutboundContext(self.connection, None, True)
		self.assertEqual(
			pay_type(ctx, card.name),
			{"PayType": "CreditCard", "CreditCardPayment": {"CCAccountRef": {"value": MASTERCARD}}},
		)
		self.assertEqual(pay_type(ctx, self.account(CHECKING))["PayType"], "Check")
