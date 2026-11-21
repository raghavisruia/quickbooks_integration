"""P7-S28 (D34), on the site quickbooks-taxjar.localhost, where TaxJar is installed.

The test makes its own US company with the stored nexus address and configures TaxJar through the
TaxJar setup methods (SPEC 13 phase 7, rules 2 and 3). It replaces only the HTTP calls of the
TaxJar SDK: no call reaches TaxJar, and the token is a fake value, not the stored live token. The
test never turns on filing for a live account: the filing switch is on only with the fake HTTP.

  bench --site quickbooks-taxjar.localhost run-tests --module quickbooks_migrate_sync.tests.test_taxjar
"""

import json
import unittest
from unittest import mock

import frappe
import requests
from frappe.tests import IntegrationTestCase
from frappe.utils import today

COMPANY, ABBR = "QMS TaxJar Co", "QTJ"
FAKE_TOKEN = "qms-test-not-a-token"
TAX = {
	"order_total_amount": 100.0,
	"shipping": 0.0,
	"taxable_amount": 100.0,
	"amount_to_collect": 8.88,
	"rate": 0.08875,
	"has_nexus": True,
	"freight_taxable": False,
	"tax_source": "destination",
	"breakdown": {
		"taxable_amount": 100.0,
		"tax_collectable": 8.88,
		"combined_tax_rate": 0.08875,
		"line_items": [
			{"id": "1", "taxable_amount": 100.0, "tax_collectable": 8.88, "combined_tax_rate": 0.08875}
		],
	},
}


class FakeTaxJar:
	"""The TaxJar HTTP API, as the SDK calls it: requests.get/post/put/delete."""

	def __init__(self):
		self.calls = []

	def response(self, body: dict, status: int = 200):
		response = requests.Response()
		response.status_code = status
		response._content = json.dumps(body).encode()
		response.headers["Content-Type"] = "application/json"
		return response

	def request(self, session, method: str, url: str, **kwargs):
		"""requests.Session.request: a TaxJar URL gets the fake answer; any other URL stops the test,
		so no call reaches the network."""
		if "taxjar.com" not in url:
			raise AssertionError(f"The TaxJar test made a call outside TaxJar: {method} {url}")
		method = method.lower()
		path = url.split("/v2/", 1)[-1]
		self.calls.append((method, path, kwargs.get("json") or kwargs.get("params")))
		if path.startswith("taxes"):
			return self.response({"tax": TAX})
		if path.startswith("nexus/regions"):
			return self.response(
				{
					"regions": [
						{
							"country_code": "US",
							"country": "United States",
							"region_code": "NY",
							"region": "New York",
						}
					]
				}
			)
		if path.startswith("transactions/orders"):
			return self.response({"order": {"transaction_id": "qms", "amount": 100.0, "sales_tax": 8.88}})
		return self.response({})

	def filings(self) -> list:
		return [c for c in self.calls if c[0] == "post" and c[1].startswith("transactions/orders")]


class TestTaxJar(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		if "taxjar_integration" not in frappe.get_installed_apps():
			# P7-S27 runs on the site without TaxJar; this module runs on the TaxJar site.
			raise unittest.SkipTest("TaxJar Integration is not installed on this site.")
		super().setUpClass()
		cls.http = FakeTaxJar()
		http = cls.http
		cls.patches = [
			mock.patch.object(
				requests.Session,
				"request",
				autospec=True,
				side_effect=lambda session, method, url, **kw: http.request(session, method, url, **kw),
			)
		]
		for patch in cls.patches:
			patch.start()
		frappe.set_user("Administrator")
		make_company()
		cls.tax_account = make_account("QMS TaxJar Tax", "Duties and Taxes - " + ABBR, "Tax")
		# The account that QBO posts its tax to: another account than the TaxJar tax account.
		cls.qbo_tax_account = make_account("QMS QuickBooks Tax", "Duties and Taxes - " + ABBR, "Tax")
		shipping = make_account("QMS TaxJar Shipping", "Direct Income - " + ABBR, "")
		configure_taxjar(cls.tax_account, shipping)
		cls.connection = make_connection()
		cls.customer = make_customer()
		cls.item = make_item()

	@classmethod
	def tearDownClass(cls):
		for patch in cls.patches:
			patch.stop()
		super().tearDownClass()

	def invoice(self, inbound: bool = False, qbo_tax: float = 7.77):
		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": self.customer,
				"posting_date": today(),
				"due_date": today(),
				"currency": "USD",
				"conversion_rate": 1,
				"selling_price_list": "Standard Selling",
				"items": [{"item_code": self.item, "qty": 1, "rate": 100}],
				"taxes": [
					{
						"charge_type": "Actual",
						"account_head": self.qbo_tax_account,
						"tax_amount": qbo_tax,
						"description": "QuickBooks tax",
					}
				]
				if inbound
				else [],
			}
		)
		if inbound:
			doc.flags.qbo_inbound = True
		return doc

	def submit_inbound(self, doc):
		from quickbooks_migrate_sync.integrations.taxjar import inbound

		with inbound(doc):
			doc.insert(ignore_permissions=True)
			doc.submit()
		return doc

	def test_p7_s28_an_erpnext_invoice_sends_the_taxjar_tax_as_the_override(self):
		"""P7-S28 (D34 2): TaxJar calculates the tax of an ERPNext invoice, and the outbound tax
		override (the TxnTaxDetail of the payload) takes that amount."""
		from quickbooks_migrate_sync.mappers.outbound.lines import tax_override
		from quickbooks_migrate_sync.mappers.outbound.refs import OutboundContext

		doc = self.invoice().insert(ignore_permissions=True)
		self.assertEqual(round(doc.total_taxes_and_charges, 2), 8.88)
		fields, code = tax_override(OutboundContext(self.connection, doc, True), doc, "Sales")
		self.assertEqual((fields["TxnTaxDetail"]["TotalTax"], code), (8.88, "QMS-NY"))

	def test_p7_s28_an_inbound_invoice_keeps_the_qbo_tax(self):
		"""P7-S28 (D34 1): TaxJar does not calculate an inbound invoice again, so it keeps the QBO tax
		amount, and its payment schedule matches its total."""
		asked = self.tax_calls()
		doc = self.submit_inbound(self.invoice(inbound=True, qbo_tax=7.77))
		self.assertEqual(self.tax_calls(), asked)
		self.assertEqual([round(t.tax_amount, 2) for t in doc.taxes], [7.77])
		self.assertEqual(round(frappe.db.get_value("Sales Invoice", doc.name, "grand_total"), 2), 107.77)
		self.assertEqual(round(sum(p.payment_amount for p in doc.payment_schedule), 2), 107.77)
		# The control: with the switch off, TaxJar calculates and its row stays on the invoice.
		frappe.db.set_value("QuickBooks Connection", self.connection.name, "taxjar_keep_qbo_tax", 0)
		try:
			other = self.submit_inbound(self.invoice(inbound=True, qbo_tax=7.77))
		finally:
			frappe.db.set_value("QuickBooks Connection", self.connection.name, "taxjar_keep_qbo_tax", 1)
		self.assertGreater(self.tax_calls(), asked)
		self.assertIn(8.88, [round(t.tax_amount, 2) for t in other.taxes])

	def tax_calls(self) -> int:
		return len([c for c in self.http.calls if c[1].startswith("taxes")])

	def test_p7_s28_the_filing_switch_controls_inbound_filing(self):
		"""P7-S28 (D34 3): with the switch off (default), an inbound invoice does not go to TaxJar for
		filing, and its inbound cancel sends no delete; with the switch on, TaxJar files it."""
		from quickbooks_migrate_sync.integrations.taxjar import inbound

		before = len(self.http.filings())
		doc = self.submit_inbound(self.invoice(inbound=True))
		self.assertEqual(len(self.http.filings()), before)
		calls = len(self.http.calls)
		with inbound(doc):
			doc.cancel()
		self.assertFalse([c for c in self.http.calls[calls:] if c[0] == "delete"])
		frappe.db.set_value("QuickBooks Connection", self.connection.name, "taxjar_file_inbound", 1)
		try:
			self.submit_inbound(self.invoice(inbound=True))
		finally:
			frappe.db.set_value("QuickBooks Connection", self.connection.name, "taxjar_file_inbound", 0)
		self.assertEqual(len(self.http.filings()), before + 1)


def make_company() -> None:
	from erpnext.setup.setup_wizard.operations.install_fixtures import install

	if not frappe.db.exists("Item Group", "All Item Groups"):
		install("United States")
	if not frappe.db.exists("Price List", "Standard Selling"):
		frappe.get_doc(
			{"doctype": "Price List", "price_list_name": "Standard Selling", "selling": 1, "currency": "USD"}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Company", COMPANY):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": COMPANY,
				"abbr": ABBR,
				"default_currency": "USD",
				"country": "United States",
				"create_chart_of_accounts_based_on": "Standard Template",
				"chart_of_accounts": "Standard",
			}
		).insert(ignore_permissions=True)
	if not frappe.db.get_value("Company", COMPANY, "default_income_account"):
		frappe.db.set_value(
			"Company",
			COMPANY,
			{
				"default_income_account": f"Sales - {ABBR}",
				"round_off_account": f"Round Off - {ABBR}",
				"round_off_cost_center": f"Main - {ABBR}",
			},
		)
	year = today()[:4]
	if not frappe.db.exists("Fiscal Year", year):
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": year,
				"year_start_date": f"{year}-01-01",
				"year_end_date": f"{year}-12-31",
				"companies": [{"company": COMPANY}],
			}
		).insert(ignore_permissions=True)
	address = frappe.conf.get("taxjar_nexus_address") or {}
	if address and not frappe.db.exists("Address", {"address_title": COMPANY}):
		frappe.get_doc(
			{
				"doctype": "Address",
				**address,
				"address_title": COMPANY,
				"address_type": "Billing",
				"is_your_company_address": 1,
				"links": [{"link_doctype": "Company", "link_name": COMPANY}],
			}
		).insert(ignore_permissions=True)


def make_account(name: str, parent: str, account_type: str) -> str:
	full = f"{name} - {ABBR}"
	if not frappe.db.exists("Account", full):
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": name,
				"parent_account": parent,
				"company": COMPANY,
				"account_type": account_type,
			}
		).insert(ignore_permissions=True)
	return full


def configure_taxjar(tax_account: str, shipping_account: str) -> None:
	"""Rule 3: through the setup methods of the TaxJar app, never into its tables."""
	from taxjar_integration.taxjar_integration.page.taxjar_setup import taxjar_setup as setup

	setup.save_connection("Live", [{"company": COMPANY, "token": FAKE_TOKEN}])
	setup.save_company_accounts(
		[{"company": COMPANY, "tax_account_head": tax_account, "shipping_account_head": shipping_account}]
	)
	address = frappe.db.get_value("Address", {"address_title": COMPANY})
	setup.save_company_address([{"company": COMPANY, "address": address}])
	# The nexus step reads the regions from TaxJar: here from the fake HTTP (New York).
	setup.fetch_nexus()
	setup.save_features([{"company": COMPANY, "calculate": 1, "file": 1}])


def make_connection():
	name = frappe.db.get_value("QuickBooks Connection", {"company": COMPANY})
	if not name:
		doc = frappe.get_doc(
			{
				"doctype": "QuickBooks Connection",
				"company": COMPANY,
				"environment": "Sandbox",
				"realm_id": "qms-taxjar-test",
				"qbo_company_name": COMPANY,
				"country": "US",
				"region_module": "US",
				"taxjar_keep_qbo_tax": 1,
				"taxjar_file_inbound": 0,
			}
		)
		doc.flags.qbo_step = True
		doc.insert(ignore_permissions=True)
		name = doc.name
	connection = frappe.get_doc("QuickBooks Connection", name)
	if not frappe.db.exists("QuickBooks Tax Map", {"connection": name, "qbo_tax_code_id": "QMS-NY"}):
		# As the tax code load makes it (flags.qbo_tax_sync), then mapped to the TaxJar tax account.
		tax_map = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": name,
				"qbo_tax_code_id": "QMS-NY",
				"qbo_tax_code_name": "New York",
				"tax_type": "Sales",
				"status": "Mapped",
				"tax_account": f"QMS TaxJar Tax - {ABBR}",
				"sales_template": sales_template(),
			}
		)
		tax_map.flags.qbo_tax_sync = True
		tax_map.insert(ignore_permissions=True)
	return connection


def sales_template() -> str:
	title = "QMS TaxJar NY"
	name = frappe.db.get_value("Sales Taxes and Charges Template", {"title": title, "company": COMPANY})
	if not name:
		name = (
			frappe.get_doc(
				{
					"doctype": "Sales Taxes and Charges Template",
					"title": title,
					"company": COMPANY,
					"taxes": [
						{
							"charge_type": "On Net Total",
							"account_head": f"QMS TaxJar Tax - {ABBR}",
							"rate": 8.875,
							"description": "New York",
						}
					],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	return name


def make_customer() -> str:
	name = "QMS TaxJar Customer"
	if not frappe.db.exists("Customer", name):
		frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company"}).insert(
			ignore_permissions=True
		)
	address = frappe.conf.get("taxjar_nexus_address") or {}
	if address and not frappe.db.exists("Address", {"address_title": name}):
		frappe.get_doc(
			{
				"doctype": "Address",
				**address,
				"address_title": name,
				"address_type": "Shipping",
				"is_your_company_address": 0,
				"is_primary_address": 1,
				"is_shipping_address": 1,
				"links": [{"link_doctype": "Customer", "link_name": name}],
			}
		).insert(ignore_permissions=True)
	return name


def make_item() -> str:
	code = "QMS TaxJar Widget"
	if not frappe.db.exists("Item", code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_group": "All Item Groups",
				"is_stock_item": 0,
				"stock_uom": "Nos",
			}
		).insert(ignore_permissions=True)
	return code
