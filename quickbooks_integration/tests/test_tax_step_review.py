"""The Taxes step of the design of 20 Dec 2026 (OI-17, OI-18): the items to review, the choices and
"Change", the template names, the agency accounts, and the ledger lookup of an agency account."""

import json

import frappe
from frappe.utils import add_years, nowdate

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.api.constants import MINOR_VERSION
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.mappers.masters import tax as tax_mapper
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.regions.templates import template
from quickbooks_integration.setup import tax_decisions, tax_issues, tax_ledger
from quickbooks_integration.tests.utils import ReplayTestCase, company_path, make_connection

COMPANY = "QMS Tax Step Co"
ABBR = "QMSTX"
STC = "Sales Taxes and Charges Template"


def make_company() -> str:
	# Canada as the country: a second US company would run the US regional setup (DDL).
	if not frappe.db.exists("Company", COMPANY):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": COMPANY,
				"abbr": ABBR,
				"default_currency": "USD",
				"country": "Canada",
			}
		).insert()
	return COMPANY


def tax_group() -> str:
	return frappe.db.get_value(
		"Account", {"company": COMPANY, "account_type": "Tax", "is_group": 1}, order_by="lft asc"
	)


def tax_account(name: str) -> str:
	existing = frappe.db.get_value("Account", {"company": COMPANY, "account_name": name})
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": name,
				"company": COMPANY,
				"parent_account": tax_group(),
				"root_type": "Liability",
				"account_type": "Tax",
			}
		)
		.insert()
		.name
	)


def make_template(title: str, rows: list[tuple]) -> str:
	return template(
		frappe._dict(company=COMPANY),
		STC,
		title,
		[{"charge_type": "On Net Total", "account_head": a, "rate": r, "description": d} for d, a, r in rows],
	)


def rate(rid, name, value, account=None, agency_id=None, agency=None, agency_account=None) -> dict:
	row = {"id": rid, "name": name, "rate": value, "type": "TaxOnAmount", "side": "Sales", "account": account}
	if agency_id:
		row.update({"agency_id": agency_id, "agency": agency, "agency_account": agency_account})
	return row


def tax_map(connection, code_id, name, rates, sales_template=None, status="Mapped") -> str:
	doc = frappe.get_doc(
		{
			"doctype": "QuickBooks Tax Map",
			"connection": connection.name,
			"qbo_tax_code_id": code_id,
			"qbo_tax_code_name": name,
			"tax_type": "Sales",
			"rate_percent": sum(r["rate"] for r in rates),
			"qbo_rates": json.dumps(rates),
			"status": status,
			"sales_template": sales_template,
		}
	)
	doc.flags.qbo_tax_sync = True
	return doc.insert().name


class TaxStepTestCase(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company()

	def connection(self, realm: str):
		for name in frappe.get_all("QuickBooks Connection", filters={"company": COMPANY}, pluck="name"):
			frappe.db.set_value("QuickBooks Connection", name, "company", None)
		return make_connection(
			realm,
			company=COMPANY,
			home_currency="USD",
			country="US",
			region_module="US",
			tax_codes_loaded_on=frappe.utils.now_datetime(),
		)


class TestTaxRules(TaxStepTestCase):
	def test_rate_kind_comes_from_the_last_word_of_the_rate_name(self):
		self.assertEqual(tax_issues.rate_kind("Virginia State"), "state")
		self.assertEqual(tax_issues.rate_kind("Caroline County"), "county")
		self.assertEqual(tax_issues.rate_kind("Alexandria City"), "city")
		self.assertEqual(tax_issues.rate_kind("Northern Virginia District"), "district")
		self.assertEqual(tax_issues.rate_kind("Houston Mta"), "district", "any other name is a district")
		self.assertEqual(tax_issues.rate_kind(None), "district")

	def test_state_label_comes_from_the_state_rate_else_the_code_name(self):
		self.assertEqual(tax_issues.state_label([{"name": "Virginia State"}], "VA-York"), "Virginia")
		self.assertEqual(tax_issues.state_label([{"name": "York County"}], "VA-York"), "VA")
		self.assertEqual(tax_issues.state_label([], ""), "Other")

	def test_a_repeated_code_name_gets_its_rate_or_code_id_not_quickbooks(self):
		"""OI-17: the second template of a name takes the rate, then the code ID."""
		account = tax_account("QMS-TX State Tax")
		first = make_template("QMS-TX DC", [("DC", account, 6)])
		ctx = frappe._dict(company=COMPANY)
		rows = [{"charge_type": "On Net Total", "account_head": account, "rate": 5.75, "description": "DC"}]
		second = template(ctx, STC, "QMS-TX DC", rows, ["QMS-TX DC 5.75%", "QMS-TX DC 77"])
		self.assertNotEqual(first, second)
		self.assertEqual(frappe.db.get_value(STC, second, "title"), "QMS-TX DC 5.75%")
		self.assertNotIn("(QuickBooks)", second)
		rows[0]["rate"] = 5.5
		third = template(ctx, STC, "QMS-TX DC", rows, ["QMS-TX DC 5.75%", "QMS-TX DC 77"])
		self.assertEqual(frappe.db.get_value(STC, third, "title"), "QMS-TX DC 77")
		self.assertEqual(template(ctx, STC, "QMS-TX DC", rows, []), third, "the same rows reuse the template")

	def test_other_titles_use_the_rate_then_the_code_id(self):
		from quickbooks_integration.regions.templates import other_titles

		self.assertEqual(
			other_titles({"Name": "DC", "Id": "9"}, frappe._dict(rate_percent=5.75)), ["DC 5.75%", "DC 9"]
		)


class TestRepeatedNames(TaxStepTestCase):
	def test_rename_both_then_change_puts_the_names_back(self):
		connection = self.connection("9800000000020001")
		account = tax_account("QMS-TX Repeated Tax")
		a = make_template("QMS-TX RN", [("RN State", account, 6)])
		b = make_template("QMS-TX RN (old)", [("RN State", account, 5.75)])
		ma = tax_map(connection, "21", "QMS-TX RN", [rate("1", "RN State", 6, account)], a)
		mb = tax_map(connection, "22", "QMS-TX RN", [rate("2", "RN State", 5.75, account)], b)
		review = tax_issues.tax_review(connection)
		item = next(i for i in review["repeated"] if i["name"] == "QMS-TX RN")
		self.assertEqual([c["suggested"] for c in item["codes"]], ["QMS-TX RN 6%", "QMS-TX RN 5.75%"])
		self.assertGreaterEqual(review["counts"]["pending"], 1)
		review = page.decide_tax_item(
			connection.name, item["key"], "rename", {ma: "QMS-TX RN 6%", mb: "QMS-TX RN 5.75%"}
		)
		self.assertEqual(
			frappe.db.get_value("QuickBooks Tax Map", ma, "sales_template"), f"QMS-TX RN 6% - {ABBR}"
		)
		self.assertTrue(frappe.db.exists(STC, f"QMS-TX RN 5.75% - {ABBR}"))
		done = next(i for i in review["repeated"] if i["name"] == "QMS-TX RN")["done"]
		self.assertEqual(done["title"], "Rename Both")
		page.change_tax_item(connection.name, item["key"])
		self.assertTrue(frappe.db.exists(STC, a))
		self.assertTrue(frappe.db.exists(STC, b))
		self.assertFalse(frappe.db.exists("QuickBooks Tax Decision", {"connection": connection.name}))

	def test_no_action_holds_only_the_codes_that_no_card_waits_for(self):
		"""Owner, 21 Dec 2026: the stat cards are the tabs. No Action counts and shows only the codes
		that need nothing; a code on a card that waits is in Review only. After the choice it moves."""
		connection = self.connection("9800000000020009")
		account = tax_account("QMS-TX NA Tax")
		a = make_template("QMS-TX NA", [("NA State", account, 6)])
		b = make_template("QMS-TX NA (old)", [("NA State", account, 5.75)])
		ma = tax_map(connection, "91", "QMS-TX NA", [rate("1", "NA State", 6, account)], a)
		mb = tax_map(connection, "92", "QMS-TX NA", [rate("2", "NA State", 5.75, account)], b)
		shown = lambda review: {c["tax_map"] for g in review["groups"] for c in g["cards"]}
		review = tax_issues.tax_review(connection)
		self.assertNotIn(ma, shown(review))
		self.assertNotIn(mb, shown(review))
		self.assertEqual(review["counts"]["no_action"], len(shown(review)))
		self.assertEqual(review["counts"]["no_action"], review["counts"]["codes"] - 2)
		item = next(i for i in review["repeated"] if i["name"] == "QMS-TX NA")
		review = page.decide_tax_item(connection.name, item["key"], "keep", {})
		self.assertIn(ma, shown(review))
		self.assertEqual(review["counts"]["no_action"], review["counts"]["codes"])

	def test_rename_needs_two_different_names(self):
		connection = self.connection("9800000000020002")
		account = tax_account("QMS-TX Repeated Tax")
		ma = tax_map(
			connection,
			"31",
			"QMS-TX SAME",
			[rate("1", "S State", 6, account)],
			make_template("QMS-TX SAME", [("S", account, 6)]),
		)
		mb = tax_map(
			connection,
			"32",
			"QMS-TX SAME",
			[rate("2", "S State", 6, account)],
			make_template("QMS-TX SAME 32", [("S", account, 6.5)]),
		)
		item = next(i for i in tax_issues.tax_review(connection)["repeated"] if i["name"] == "QMS-TX SAME")
		self.assertTrue(item["same_rate"])
		self.assertEqual(item["codes"][0]["suggested"], "QMS-TX SAME 31")
		with self.assertRaises(frappe.ValidationError):
			tax_decisions.decide(connection, item["key"], "rename", {ma: "X", mb: "X"})
		with self.assertRaises(frappe.ValidationError):
			tax_decisions.decide(connection, item["key"], "rename", {ma: "X", mb: ""})
		review = tax_decisions.decide(connection, item["key"], "keep")
		self.assertEqual(
			next(i for i in review["repeated"] if i["name"] == "QMS-TX SAME")["done"]["choice"], "keep"
		)
		# A second choice changes the first one back before it applies.
		tax_decisions.decide(connection, item["key"], "keep")
		self.assertEqual(frappe.db.count("QuickBooks Tax Decision", {"connection": connection.name}), 1)

	def test_an_unknown_item_is_refused(self):
		connection = self.connection("9800000000020003")
		with self.assertRaises(frappe.ValidationError):
			tax_decisions.decide(connection, "other:1", "keep")
		self.assertEqual(tax_decisions.change(connection, "name:none")["counts"]["codes"], 0)


class TestAgencyAccounts(TaxStepTestCase):
	def test_use_the_quickbooks_account_points_the_template_rows_and_change_restores(self):
		connection = self.connection("9800000000020011")
		payable = tax_account("QMS-TX Revenue Payable")
		separate = tax_account("QMS-TX Maryland State")
		record_map.store(
			connection.name, "TaxRate", {"Id": "MD1", "Name": "Maryland State"}, "Synced", "Account", separate
		)
		tpl = make_template("QMS-TX MD", [("Maryland State", separate, 6)])
		row = tax_map(
			connection,
			"41",
			"QMS-TX MD",
			[rate("MD1", "Maryland State", 6, separate, "A1", "Comptroller", payable)],
			tpl,
		)
		review = tax_issues.tax_review(connection)
		item = next(i for i in review["agencies"] if i["key"] == "agency:A1")
		self.assertEqual(item["suggested"], payable)
		self.assertEqual(item["current"], [separate])
		self.assertIn(payable, [c["value"] for c in review["account_choices"]])
		with self.assertRaises(frappe.ValidationError):
			tax_decisions.decide(connection, "agency:A1", "use", {})
		tax_decisions.decide(connection, "agency:A1", "use", {"account": payable})
		self.assertEqual(frappe.get_doc(STC, tpl).taxes[0].account_head, payable)
		self.assertEqual(
			json.loads(frappe.db.get_value("QuickBooks Tax Map", row, "qbo_rates"))[0]["account"], payable
		)
		self.assertEqual(
			tax_mapper.chosen_account(
				MapperContext.for_connection(connection), {"AgencyRef": {"value": "A1"}}
			),
			payable,
		)
		tax_decisions.change(connection, "agency:A1")
		self.assertEqual(frappe.get_doc(STC, tpl).taxes[0].account_head, separate)

	def test_keep_separate_makes_an_account_and_a_template_for_a_waiting_code(self):
		connection = self.connection("9800000000020012")
		row = tax_map(
			connection,
			"51",
			"QMS-TX NJ",
			[rate("NJ1", "QMS-TX New Jersey State", 6.625, None, "A2", "NJ Taxation")],
			status="Needs Mapping",
		)
		item = next(i for i in tax_issues.tax_review(connection)["agencies"] if i["key"] == "agency:A2")
		self.assertEqual(item["waiting"], 1)
		self.assertIsNone(item["suggested"])
		tax_decisions.decide(connection, "agency:A2", "keep")
		doc = frappe.get_doc("QuickBooks Tax Map", row)
		self.assertEqual(doc.status, "Mapped")
		account = frappe.get_doc(STC, doc.sales_template).taxes[0].account_head
		self.assertEqual(frappe.db.get_value("Account", account, "account_name"), "QMS-TX New Jersey State")
		tax_decisions.change(connection, "agency:A2")
		self.assertEqual(frappe.db.get_value("QuickBooks Tax Map", row, "status"), "Needs Mapping")
		self.assertFalse(frappe.db.exists("Account", account))

	def test_a_rate_with_payable_accounts_and_no_match_waits_for_the_user(self):
		"""OI-18: no separate account for a rate without the user's choice."""
		connection = self.connection("9800000000020013")
		ctx = MapperContext.for_connection(connection)
		ctx.data = {
			"Account": [
				{"Id": "P1", "Name": "One Payable", "AccountSubType": "GlobalTaxPayable"},
				{"Id": "P2", "Name": "Two Payable", "AccountSubType": "GlobalTaxPayable"},
			],
			"TaxAgency": [{"Id": "A9", "DisplayName": "Renamed Agency"}],
			"TaxRate": [
				{"Id": "R9", "Name": "QMS-TX Waiting State", "RateValue": 5, "AgencyRef": {"value": "A9"}}
			],
		}
		outcome = tax_mapper.inbound_tax_rate(ctx, ctx.data["TaxRate"][0], ctx.data["TaxRate"])
		self.assertIn("Taxes step", outcome.reason)
		self.assertFalse(
			frappe.db.exists("Account", {"company": COMPANY, "account_name": "QMS-TX Waiting State"})
		)
		# The ledger names the account: the rate posts there.
		account = tax_account("QMS-TX Two Payable")
		record_map.store(
			connection.name, "Account", {"Id": "P2", "Name": "Two Payable"}, "Synced", "Account", account
		)
		ctx.data["LedgerTaxAccounts"] = {"R9": "P2"}
		self.assertEqual(tax_mapper.payable_account(ctx, ctx.data["TaxRate"][0], wait=False), account)

	def test_a_code_keeps_the_agency_of_each_rate(self):
		connection = self.connection("9800000000020014")
		ctx = MapperContext.for_connection(connection)
		account = tax_account("QMS-TX Agency Payable")
		record_map.store(
			connection.name, "Account", {"Id": "P5", "Name": "Agency Payable"}, "Synced", "Account", account
		)
		ctx.data = {
			"Account": [{"Id": "P5", "Name": "QMS Agency Payable", "AccountSubType": "GlobalTaxPayable"}],
			"TaxAgency": [{"Id": "A5", "DisplayName": "QMS Agency"}],
			"TaxRate": [
				{"Id": "R5", "Name": "QMS-TX Five State", "RateValue": 5, "AgencyRef": {"value": "A5"}}
			],
		}
		code = {
			"Id": "61",
			"Name": "QMS-TX FIVE",
			"SalesTaxRateList": {
				"TaxRateDetail": [{"TaxRateRef": {"value": "R5"}, "TaxTypeApplicable": "TaxOnAmount"}]
			},
		}
		tax_mapper.inbound_tax_code(ctx, code, [code])
		stored = json.loads(
			frappe.db.get_value(
				"QuickBooks Tax Map", {"connection": connection.name, "qbo_tax_code_id": "61"}, "qbo_rates"
			)
		)
		self.assertEqual(
			(stored[0]["agency_id"], stored[0]["agency"], stored[0]["agency_account"], stored[0]["account"]),
			("A5", "QMS Agency", account, account),
		)


class TestOlderAccounts(TaxStepTestCase):
	def test_close_freezes_the_older_accounts_and_change_opens_them(self):
		connection = self.connection("9800000000020021")
		older = tax_account("QMS-TX Sales Tax Payable - MD")
		record_map.store(
			connection.name,
			"Account",
			{"Id": "O1", "Name": "Sales Tax Payable - MD"},
			"Synced",
			"Account",
			older,
		)
		review = tax_issues.tax_review(connection)
		self.assertEqual([a["account"] for a in review["older"]["accounts"]], [older])
		review = page.decide_tax_item(connection.name, "older", "close")
		self.assertEqual(frappe.db.get_value("Account", older, "freeze_account"), "Yes")
		self.assertEqual(review["older"]["done"]["title"], "Close to New Documents")
		self.assertEqual(review["counts"]["pending"], 0)
		page.change_tax_item(connection.name, "older")
		self.assertEqual(frappe.db.get_value("Account", older, "freeze_account"), "No")
		review = tax_decisions.decide(connection, "older", "keep")
		self.assertEqual(review["older"]["done"]["choice"], "keep")


class TestImportedView(TaxStepTestCase):
	def test_codes_group_by_state_with_their_parts_and_use(self):
		connection = self.connection("9800000000020031")
		account = tax_account("QMS-TX View Tax")
		tpl = make_template("QMS-TX VA-York", [("Virginia State", account, 4.3), ("York County", account, 1)])
		tax_map(
			connection,
			"71",
			"QMS-TX VA-York",
			[rate("V1", "Virginia State", 4.3, account), rate("V2", "York County", 1, account)],
			tpl,
		)
		tax_map(connection, "72", "Out of scope", [])
		review = tax_issues.tax_review(connection)
		virginia = next(g for g in review["groups"] if g["label"] == "Virginia")
		card = virginia["cards"][0]
		self.assertEqual([p["kind"] for p in card["parts"]], ["state", "county"])
		self.assertEqual(card["line"], "2 tax rows · Not used yet")
		self.assertEqual(virginia["aside"], "")
		self.assertEqual(review["groups"][-1]["label"], "No Tax")
		self.assertEqual(review["counts"]["no_tax"], 1)
		self.assertIn("Each tax code has a name of its own.", review["checks"])

	def test_the_setup_state_carries_the_view_once_the_codes_load(self):
		from quickbooks_integration.setup.wizard import tax_review_of

		connection = self.connection("9800000000020032")
		self.assertIsNotNone(tax_review_of(connection))
		connection.db_set("tax_codes_loaded_on", None)
		self.assertIsNone(tax_review_of(frappe.get_doc("QuickBooks Connection", connection.name)))


class TestLedgerLookup(TaxStepTestCase):
	def test_the_ledger_names_the_account_of_a_renamed_agency(self):
		connection = self.connection("9800000000020041")
		realm = connection.realm_id
		start, end = add_years(nowdate(), -2), nowdate()
		gl = {
			"Rows": {
				"Row": [
					{
						"Rows": {
							"Row": [
								{"ColData": [{"value": "Invoice", "id": "130"}]},
								{"ColData": [{"value": "Deposit", "id": "131"}]},
							]
						}
					}
				]
			},
			"Header": {"ReportBasis": "Accrual"},
		}
		self.transport.add(
			"GET",
			company_path(realm, "reports/GeneralLedger"),
			200,
			gl,
			query={
				"account": "P2",
				"start_date": start,
				"end_date": end,
				"columns": "txn_type",
				"accounting_method": "Accrual",
				"minorversion": str(MINOR_VERSION),
			},
		)
		self.transport.add(
			"GET",
			company_path(realm, "reports/GeneralLedger"),
			200,
			{"Rows": {}, "Header": {"ReportBasis": "Accrual"}},
			query={
				"account": "P3",
				"start_date": start,
				"end_date": end,
				"columns": "txn_type",
				"accounting_method": "Accrual",
				"minorversion": str(MINOR_VERSION),
			},
		)
		invoices = {
			"QueryResponse": {
				"Invoice": [
					{
						"Id": "130",
						"TxnTaxDetail": {"TaxLine": [{"TaxLineDetail": {"TaxRateRef": {"value": "R1"}}}]},
					}
				]
			}
		}
		self.transport.add(
			"GET",
			company_path(realm, "query"),
			200,
			invoices,
			query={
				"query": "select * from Invoice where Id in ('130') startposition 1 maxresults 1000",
				"minorversion": str(MINOR_VERSION),
			},
		)
		data = {
			"Account": [
				{"Id": "P1", "Name": "Named Agency Payable", "AccountSubType": "GlobalTaxPayable"},
				{"Id": "P2", "Name": "Old Name Payable", "AccountSubType": "GlobalTaxPayable"},
				{"Id": "P3", "Name": "Other Payable", "AccountSubType": "SalesTaxPayable"},
			],
			"TaxAgency": [
				{"Id": "A1", "DisplayName": "Named Agency"},
				{"Id": "A2", "DisplayName": "Renamed Agency"},
			],
			"TaxRate": [
				{"Id": "R0", "AgencyRef": {"value": "A1"}},
				{"Id": "R1", "AgencyRef": {"value": "A2"}},
			],
		}
		self.assertEqual(tax_ledger.ledger_rate_accounts(QuickBooksClient(connection), data), {"R1": "P2"})

	def test_no_lookup_when_every_agency_matches_or_one_account(self):
		self.assertEqual(
			tax_ledger.ledger_rate_accounts(
				None, {"Account": [{"Id": "P1", "AccountSubType": "GlobalTaxPayable"}]}
			),
			{},
		)
		self.assertEqual(tax_ledger.rates_on_documents(None, {"Invoice": ["x"]}), set())

	def test_a_failed_lookup_leaves_the_choice_to_the_user(self):
		connection = self.connection("9800000000020042")
		data = {
			"Account": [
				{"Id": "P1", "Name": "A Payable", "AccountSubType": "GlobalTaxPayable"},
				{"Id": "P2", "Name": "B Payable", "AccountSubType": "GlobalTaxPayable"},
			],
			"TaxAgency": [{"Id": "A2", "DisplayName": "Renamed"}],
			"TaxRate": [{"Id": "R1", "AgencyRef": {"value": "A2"}}],
		}
		# No recorded answer: the replay transport fails the request, and the lookup gives nothing.
		self.assertEqual(tax_ledger.ledger_rate_accounts(QuickBooksClient(connection), data), {})
