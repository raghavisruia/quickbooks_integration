"""The review of the chart of accounts, the Accounts step of the setup (design of 20 Dec 2026, OI-19).

The rules place each QuickBooks account by its type and detail type only. The checks read the shape
of the data. The decisions change how the account mapper makes the accounts, and Apply Structure
moves accounts that ERPNext already holds. Nothing goes to QuickBooks.
"""

from pathlib import Path

import frappe

from quickbooks_integration.api.transport import set_transport
from quickbooks_integration.engine.mapper import EXCLUDED, MapperContext
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.migrate.masters import run_entity
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup.chart import review
from quickbooks_integration.setup.chart.groups import ChartGroups
from quickbooks_integration.setup.chart.plan import read_plan, write_plan
from quickbooks_integration.setup.chart.rules import RULES, TARGETS, rule_cards, target_of, type_text
from quickbooks_integration.setup.chart.status import accounts_reviewed
from quickbooks_integration.tests.replay import ReplayTransport
from quickbooks_integration.tests.test_masters import make_company, masters_connection
from quickbooks_integration.tests.utils import ReplayTestCase

# A realm of its own: a connection is unique by realm and environment.
CHART_REALM = "9341458749300777"
META = {"SyncToken": "0", "MetaData": {"LastUpdatedTime": "2026-12-20T10:00:00-07:00"}}


def acct(qid, name, kind, detail, cls="Asset", num=None, active=True, balance=0, parent=None):
	row = {
		**META,
		"Id": qid,
		"Name": name,
		"FullyQualifiedName": name,
		"AccountType": kind,
		"AccountSubType": detail,
		"Classification": cls,
		"Active": active,
		"CurrentBalance": balance,
		"SubAccount": bool(parent),
	}
	if num:
		row["AcctNum"] = num
	if parent:
		row["ParentRef"] = {"value": parent}
	return row


# A company shape that has each finding: numbers, one number twice, one with no number, a deleted
# account with no balance, and two A/P accounts where the second holds the larger balance.
RECORDS = [
	acct("C1", "Operating Bank", "Bank", "Checking", num="10100", balance=500),
	acct("C2", "Customers Owe", "Accounts Receivable", "AccountsReceivable", num="11000", balance=900),
	acct(
		"C3", "Old Payables", "Accounts Payable", "AccountsPayable", cls="Liability", num="20100", balance=-10
	),
	acct("C4", "Payables", "Accounts Payable", "AccountsPayable", cls="Liability", num="20000", balance=-800),
	acct(
		"C5",
		"Note to Bank",
		"Other Current Liability",
		"LoanPayable",
		cls="Liability",
		num="20200",
		balance=-300,
	),
	acct("C6", "Note to Bank Asset Side", "Bank", "CashOnHand", num="20200", balance=30),
	acct("C7", "Spare Cash", "Other Current Asset", "CashOnHand", balance=5),
	acct(
		"C8",
		"Gone Account",
		"Expense",
		"OtherMiscellaneousServiceCost",
		cls="Expense",
		num="60500",
		active=False,
	),
	acct("C9", "Card Visa", "Credit Card", "CreditCard", cls="Liability", num="21000", balance=-40),
	acct("C10", "Rent", "Expense", "RentOrLeaseOfBuildings", cls="Expense", num="60100", balance=120),
	acct(
		"C11",
		"Rent Office",
		"Expense",
		"RentOrLeaseOfBuildings",
		cls="Expense",
		num="60110",
		balance=60,
		parent="C10",
	),
	acct("C12", "Sales", "Income", "SalesOfProductIncome", cls="Revenue", num="40000", balance=-1000),
]


class ChartReviewTestCase(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = make_company("QMS Chart Review Co", "QMSCR")

	def setUp(self):
		super().setUp()
		self.transport = ReplayTransport.from_fixtures(("US", "masters"))
		set_transport(self.transport)

	def connection(self, records=RECORDS, **values):
		for name in frappe.get_all("QuickBooks Connection", filters={"realm_id": CHART_REALM}, pluck="name"):
			frappe.delete_doc("QuickBooks Connection", name, force=True)
		connection = masters_connection(
			CHART_REALM, self.company, **{"company_path": "New Company", **values}
		)
		plan = read_plan(connection)
		plan["qbo"] = [
			{k: v for k, v in r.items() if k not in ("SyncToken", "MetaData", "ParentRef")}
			| ({"Parent": r["ParentRef"]["value"]} if r.get("ParentRef") else {})
			for r in records
		]
		write_plan(connection, plan)
		return connection

	def finding(self, state, kind):
		return next(f for f in state["findings"] if f["kind"] == kind)

	def ctx(self, connection):
		connection.reload()
		ctx = MapperContext.for_connection(connection)
		ctx.data = {"Account": RECORDS}
		return ctx


class TestChartRules(ChartReviewTestCase):
	def test_each_rule_reads_the_type_only_and_has_a_target(self):
		"""Each rule names a known target; the same type gives the same group whatever the name."""
		for _kind, _details, target in RULES:
			self.assertIn(target, TARGETS)
		a = acct("X1", "Anything At All", "Other Current Asset", "Inventory")
		b = acct("X2", "Completely Different", "Other Current Asset", "Inventory")
		self.assertEqual(target_of(a), "stock")
		self.assertEqual(target_of(a), target_of(b))
		self.assertEqual(
			target_of(acct("X3", "N", "Other Current Asset", "SomethingNew")), "other_current_assets"
		)
		self.assertIsNone(target_of(acct("X4", "N", "Unknown Type", None)))
		self.assertEqual(type_text(a), "Other Current Asset \u203a Inventory")
		cards = rule_cards()
		self.assertEqual(
			[c["root"] for c in cards], ["Assets", "Liabilities", "Equity", "Income", "Expenses"]
		)
		self.assertTrue(any(r["is_new"] for c in cards for r in c["rules"]))

	def test_groups_resolve_in_the_company_chart_and_new_groups_wait(self):
		"""A target finds its group by account type or name; a new group is a marker until an account goes in."""
		chart = ChartGroups(self.company)
		self.assertEqual(frappe.db.get_value("Account", chart.place("bank", "Asset"), "account_type"), "Bank")
		self.assertTrue(chart.place("credit_cards", "Liability").startswith("new:"))
		self.assertEqual(chart.place(None, "Asset"), chart.root("Asset"))
		made = chart.make("new:credit_cards")
		self.assertEqual(
			frappe.db.get_value("Account", made, ["account_name", "is_group"]), ("Credit Cards", 1)
		)
		self.assertEqual(chart.make("new:credit_cards"), made, "a second call reuses the group")
		self.assertIsNone(chart.make("user:9", {}))
		self.assertIsNone(chart.make(""))


class TestChartFindings(ChartReviewTestCase):
	def test_the_checks_find_each_shape(self):
		"""Deleted with no balance, one number twice, no number, two A/P accounts, unused standard accounts."""
		state = review.chart_state(self.connection())
		kinds = {f["kind"] for f in state["findings"]}
		self.assertEqual(kinds, {"deleted", "dup", "nonum", "defaults", "unused"})
		self.assertEqual(state["pending"], len(state["findings"]))
		dup = self.finding(state, "dup")
		self.assertEqual(dup["id"], "dup:20200")
		self.assertEqual(dup["rows"][0]["left"]["text"], "Note to Bank", "the larger balance stays")
		self.assertEqual(dup["other"]["input"]["value"], "20201")
		self.assertEqual(self.finding(state, "nonum")["rows"][0]["right"]["input"]["value"], "10010")
		self.assertIn("Payables", self.finding(state, "defaults")["rows"][0]["left"]["text"])
		self.assertEqual(state["ok_checks"], [])
		self.assertGreater(state["qbo_count"], 0)
		tree = state["tree"]
		self.assertIn("qbo:C10", {g["id"] for g in tree["groups"]}, "a parent with a sub-account is a group")
		sub = next(a for a in tree["accounts"] if a["id"] == "qbo:C11")
		self.assertEqual(sub["group"], "qbo:C10")
		self.assertIn("new:credit_cards", {g["id"] for g in tree["groups"] if g.get("is_new")})

	def test_a_clean_company_has_no_findings_and_lists_the_checks(self):
		clean = [r for r in RECORDS if r["Id"] in ("C1", "C2", "C4", "C12")]
		connection = self.connection(clean, company_path="Existing Company")
		state = review.chart_state(connection)
		self.assertEqual(state["findings"], [])
		self.assertEqual(len(state["ok_checks"]), 5)


class TestChartDecisions(ChartReviewTestCase):
	def test_accept_change_and_the_other_option(self):
		"""Accept stores the suggested option; Change removes it; the other option takes a typed number."""
		connection = self.connection()
		state = review.decide(connection, "deleted", "suggested")
		self.assertEqual(self.finding(state, "deleted")["done"]["title"], "Leave Them Out")
		self.assertEqual(read_plan(connection)["decisions"]["deleted"]["out"], ["C8"])
		self.assertNotIn(
			"qbo:C8", {a["id"] for a in state["tree"]["accounts"]}, "a left-out account is not in the tree"
		)
		state = review.undo(connection, "deleted")
		self.assertIsNone(self.finding(state, "deleted")["done"])
		state = review.decide(connection, "dup:20200", "other", value="20299")
		self.assertEqual(read_plan(connection)["decisions"]["dup:20200"]["numbers"], {"C6": "20299"})
		self.assertIn("20299", self.finding(state, "dup")["done"]["text"])
		state = review.decide(connection, "nonum", "suggested", values={"C7": "10150"})
		self.assertEqual(read_plan(connection)["decisions"]["nonum"]["numbers"], {"C7": "10150"})
		with self.assertRaises(frappe.ValidationError):
			review.decide(connection, "no-such-finding", "suggested")

	def test_move_add_group_and_apply(self):
		"""A move and a new group go into the plan; Apply waits until nothing is pending."""
		connection = self.connection()
		state = review.add_group(connection, "new:credit_cards", "Fuel Cards")
		self.assertIn("user:1", {g["id"] for g in state["tree"]["groups"]})
		state = review.move(connection, "qbo:C9", "user:1")
		self.assertEqual(state["moved"], 1)
		self.assertEqual(next(a for a in state["tree"]["accounts"] if a["id"] == "qbo:C9")["how"], "moved")
		with self.assertRaises(frappe.ValidationError):
			review.move(connection, "Cash - QMSCR", "user:1")
		with self.assertRaises(frappe.ValidationError):
			review.add_group(connection, "new:credit_cards", "  ")
		with self.assertRaises(frappe.ValidationError, msg="items pending"):
			review.apply_structure(connection)
		for finding in review.chart_state(connection)["findings"]:
			review.decide(connection, finding["id"], "suggested")
		self.assertEqual(review.apply_structure(connection), {"next": "history"})
		connection.reload()
		self.assertTrue(accounts_reviewed(connection))
		off = read_plan(connection)["decisions"]["unused"]["off"]
		self.assertEqual(frappe.db.get_value("Account", off[0], "disabled"), 1)

	def test_a_standard_account_that_a_quickbooks_account_takes_over_shows_once(self):
		"""Browser test of 30 Dec 2026: the tree showed Retained Earnings twice, as "By rule" and as
		"Standard". In a new company the mapper takes over the ERPNext account of the same name and
		root type, so only the QuickBooks row shows. An existing company keeps both."""
		cash = acct("C20", "Cash", "Bank", "CashOnHand")
		ids = lambda connection: {a["id"] for a in review.chart_state(connection)["tree"]["accounts"]}  # noqa: E731
		self.assertIn("Cash - QMSCR", ids(self.connection()))
		shown = ids(self.connection([*RECORDS, cash]))
		self.assertIn("qbo:C20", shown)
		self.assertNotIn("Cash - QMSCR", shown)
		self.assertIn("Cash - QMSCR", ids(self.connection([*RECORDS, cash], company_path="Existing Company")))

	def test_the_page_methods_check_the_choice_and_the_company(self):
		connection = self.connection()
		with self.assertRaises(frappe.ValidationError):
			page.decide_chart(connection.name, "deleted", "maybe")
		state = page.decide_chart(connection.name, "deleted", "other")
		self.assertEqual(self.finding(state, "deleted")["done"]["title"], "Keep Them Turned Off")
		self.assertIsNone(
			self.finding(page.undo_chart_decision(connection.name, "deleted"), "deleted")["done"]
		)
		self.assertEqual(page.add_chart_group(connection.name, "new:credit_cards", "Store Cards")["moved"], 0)
		self.assertEqual(page.move_chart_account(connection.name, "qbo:C9", "user:1")["moved"], 1)
		self.assertTrue(page.open_accounts(connection.name)["loaded"])
		bare = masters_connection("9341458749300099", None)
		with self.assertRaises(frappe.ValidationError):
			page.open_accounts(bare.name)


class TestChartMapper(ChartReviewTestCase):
	def test_the_mapper_follows_the_applied_plan(self):
		"""Placed by rule, left out, merged into the main account, given numbers, and the chosen default."""
		connection = self.connection()
		review.add_group(connection, "new:credit_cards", "Fuel Cards")
		review.move(connection, "qbo:C9", "user:1")
		for finding in review.chart_state(connection)["findings"]:
			review.decide(connection, finding["id"], "suggested")
		review.apply_structure(connection)
		run = run_entity(self.ctx(connection), registry.get("Account"), RECORDS)
		failed = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": connection.name, "status": "Failed"},
			fields=["qbo_id", "reason"],
		)
		self.assertEqual(run.records_failed, 0, failed)

		def doc(qid):
			name = frappe.db.get_value(
				"QuickBooks Record Map",
				{"connection": connection.name, "qbo_entity": "Account", "qbo_id": qid},
				["document_name", "status"],
				as_dict=True,
			)
			return name

		self.assertEqual(doc("C8").status, "Excluded")
		self.assertNotEqual(doc("C6").document_name, doc("C5").document_name)
		self.assertFalse(
			frappe.db.get_value("Account", doc("C6").document_name, "account_number"),
			"one number twice: the second has none",
		)
		bank = frappe.get_doc("Account", doc("C1").document_name)
		self.assertEqual(frappe.db.get_value("Account", bank.parent_account, "account_type"), "Bank")
		self.assertEqual(bank.qbo_account_type, "Bank \u203a Checking")
		self.assertEqual(frappe.db.get_value("Account", doc("C7").document_name, "account_number"), "10010")
		card_parent = frappe.db.get_value("Account", doc("C9").document_name, "parent_account")
		self.assertEqual(frappe.db.get_value("Account", card_parent, "account_name"), "Fuel Cards")
		rent_office_parent = frappe.db.get_value("Account", doc("C11").document_name, "parent_account")
		self.assertEqual(rent_office_parent, doc("C10").document_name, "a sub-account stays under its parent")
		self.assertEqual(
			frappe.db.get_value("Company", self.company, "default_payable_account"), doc("C4").document_name
		)

	def test_apply_moves_accounts_that_erpnext_already_holds(self):
		"""A run again: the accounts exist under the root group; the job moves them into the groups."""
		connection = self.connection()
		run_entity(self.ctx(connection), registry.get("Account"), RECORDS)
		bank = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": connection.name, "qbo_entity": "Account", "qbo_id": "C1"},
			"document_name",
		)
		frappe.db.set_value(
			"Account",
			bank,
			"parent_account",
			frappe.db.get_value(
				"Account",
				{
					"company": self.company,
					"root_type": "Asset",
					"is_group": 1,
					"parent_account": ("is", "not set"),
				},
			),
		)
		state = review.chart_state(connection)
		self.assertTrue(state["tree"]["accounts"][0]["entries"])
		for finding in state["findings"]:
			review.decide(connection, finding["id"], "other")
		from quickbooks_integration.setup.chart import apply

		self.assertTrue(apply.has_accounts(connection))
		apply.apply_job(connection.name)
		ctx = self.ctx(connection)
		self.assertTrue(apply.move_entries(ctx, bank, bank) is False)
		self.assertTrue(apply.move_entries(ctx, bank, None) is False)
		receivable = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": connection.name, "qbo_entity": "Account", "qbo_id": "C2"},
			"document_name",
		)
		self.assertTrue(apply.move_entries(ctx, receivable, bank), "no balance: nothing to move")
		self.assertEqual(
			frappe.db.get_value(
				"Account", frappe.db.get_value("Account", bank, "parent_account"), "account_type"
			),
			"Bank",
		)
		self.assertTrue(apply.not_made_reason())


class TestChartMerge(ChartReviewTestCase):
	def test_a_journal_entry_moves_the_entries_of_the_second_account(self):
		"""One number on two accounts, Move the Entries: after the move, the apply job moves the balance
		of the second account to the main one with a Journal Entry and turns the second one off."""
		from frappe.utils import nowdate

		from quickbooks_integration.setup.chart import apply

		connection = self.connection()
		review.decide(connection, "dup:20200", "suggested")
		connection.db_set("chart_applied_on", frappe.utils.now_datetime())
		run_entity(self.ctx(connection), registry.get("Account"), RECORDS)
		main, second = (
			frappe.db.get_value(
				"QuickBooks Record Map",
				{"connection": connection.name, "qbo_entity": "Account", "qbo_id": qid},
				"document_name",
			)
			for qid in ("C5", "C6")
		)
		cash = frappe.db.get_value(
			"Account",
			{
				"company": self.company,
				"account_type": "Cash",
				"is_group": 0,
				"name": ("not in", [main, second]),
			},
		)
		je = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.company,
				"posting_date": nowdate(),
				"accounts": [
					{"account": second, "debit_in_account_currency": 30},
					{"account": cash, "credit_in_account_currency": 30},
				],
			}
		)
		je.insert()
		je.submit()
		apply.apply_job(connection.name)
		self.assertEqual(frappe.db.get_value("Account", second, "disabled"), 1)
		moved = frappe.get_all("GL Entry", filters={"account": main, "is_cancelled": 0}, pluck="debit")
		self.assertIn(30, [round(d) for d in moved])


class TestChartScreen(ChartReviewTestCase):
	def test_the_step_uses_the_design_parts(self):
		"""The step draws the resolve cards, the tree and the rule cards of the review page."""
		root = Path(frappe.get_app_path("quickbooks_integration"))
		js = (root / "public/js/quickbooks_setup/steps_accounts.js").read_text()
		tree = (root / "public/js/quickbooks_setup/steps_accounts_tree.js").read_text()
		for part in (
			"P.resolve_card(",
			"P.icon_action(",
			"frappe.ui.stat_card(",
			'"decide_chart"',
			'"undo_chart_decision"',
			'"save_accounts"',
		):
			self.assertIn(part, js)
		for part in (
			"P.account_tree(",
			"P.rule_cards(",
			"P.section(",
			'"move_chart_account"',
			'"add_chart_group"',
		):
			self.assertIn(part, tree)
		hooks = (root / "hooks.py").read_text()
		self.assertIn("steps_accounts_tree.js", hooks)
