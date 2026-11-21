"""Masters step on the recorded US data: P3-S01, P3-S02, P3-S05 to P3-S07, P3-S09, P3-S11.

The class maps the recorded US masters once into a test company. Each test checks one scenario.
"""

import frappe

from quickbooks_migrate_sync.api.client import QuickBooksClient
from quickbooks_migrate_sync.api.transport import set_transport
from quickbooks_migrate_sync.migrate.masters import read_data, run_masters
from quickbooks_migrate_sync.reconcile.counts import check_counts
from quickbooks_migrate_sync.tests.replay import ReplayTransport
from quickbooks_migrate_sync.tests.utils import ReplayTestCase, make_connection

US_REALM = "9341458749322711"
COMPANY = "QMS Masters Co"


def make_company(name: str, abbr: str) -> str:
	# Canada as the country: a second US company would run the US regional setup (DDL).
	if not frappe.db.exists("Company", name):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": name,
				"abbr": abbr,
				"default_currency": "USD",
				"country": "Canada",
			}
		).insert()
	return name


def masters_connection(realm: str, company: str | None, **values):
	for name in (
		frappe.get_all("QuickBooks Connection", filters={"company": company}, pluck="name") if company else []
	):
		frappe.db.set_value("QuickBooks Connection", name, "company", None)
	defaults = {
		"environment": "Production",
		"company": company or "",
		"home_currency": "USD",
		"country": "US",
		"region_module": "US",
		"cutover_date": "2025-12-31",
	}
	return make_connection(realm, **{**defaults, **values})


class MastersTestCase(ReplayTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "QMSM")
		set_transport(ReplayTransport.from_fixtures(("US", "masters")))
		cls.connection = masters_connection(US_REALM, COMPANY)
		cls.data = read_data(QuickBooksClient(cls.connection))
		cls.runs = {run.step.split(":", 1)[1]: run for run in run_masters(cls.connection, cls.data)}

	def setUp(self):
		super().setUp()
		self.transport = ReplayTransport.from_fixtures(("US", "masters"))
		set_transport(self.transport)

	def doc_for(self, entity: str, qbo_id: str):
		row = frappe.get_value(
			"QuickBooks Record Map",
			{"connection": self.connection.name, "qbo_entity": entity, "qbo_id": qbo_id},
			["document_type", "document_name", "status"],
			as_dict=True,
		)
		self.assertTrue(row, f"{entity} {qbo_id} has a record map row")
		return frappe.get_doc(row.document_type, row.document_name) if row.document_name else None


class TestMasters(MastersTestCase):
	def test_p3_s01_accounts_keep_type_parent_currency_and_state(self):
		"""P3-S01: every QBO account becomes an ERPNext account with root type, type, parent, and currency."""
		accounts = self.data["Account"]
		self.assertEqual(self.runs["Account"].records_failed, 0)
		for record in accounts:
			doc = self.doc_for("Account", record["Id"])
			self.assertEqual(doc.company, COMPANY)
			expected_root = {"Revenue": "Income"}.get(record["Classification"], record["Classification"])
			self.assertEqual(doc.root_type, expected_root, record["Name"])
			self.assertEqual(doc.account_currency, record["CurrencyRef"]["value"])
			self.assertEqual(doc.disabled, 0 if record.get("Active", True) else 1)
			if record.get("SubAccount"):
				parent = self.doc_for("Account", record["ParentRef"]["value"])
				self.assertEqual(doc.parent_account, parent.name)
				self.assertEqual(parent.is_group, 1)
		bank = next(r for r in accounts if r["AccountType"] == "Bank" and not r.get("SubAccount"))
		self.assertEqual(self.doc_for("Account", bank["Id"]).account_type, "Bank")
		receivable = next(r for r in accounts if r["AccountType"] == "Accounts Receivable")
		self.assertEqual(self.doc_for("Account", receivable["Id"]).account_type, "Receivable")

	def test_p3_s02_parties_with_addresses_contacts_terms_and_parent(self):
		"""P3-S02: customers, suppliers, and employees come in with addresses, contacts, terms, currency."""
		for entity in ("Customer", "Vendor", "Employee"):
			self.assertEqual(self.runs[entity].records_failed, 0, entity)
		sub = next(r for r in self.data["Customer"] if r.get("ParentRef") and not r.get("IsProject"))
		child = self.doc_for("Customer", sub["Id"])
		self.assertEqual(child.qbo_parent_customer, self.doc_for("Customer", sub["ParentRef"]["value"]).name)
		with_addr = next(
			r
			for r in self.data["Customer"]
			if (r.get("BillAddr") or {}).get("Line1") and not r.get("IsProject")
		)
		customer = self.doc_for("Customer", with_addr["Id"])
		self.assertEqual(customer.default_currency, "USD")
		addresses = frappe.get_all(
			"Dynamic Link",
			filters={"link_doctype": "Customer", "link_name": customer.name, "parenttype": "Address"},
		)
		self.assertTrue(addresses)
		with_email = next(r for r in self.data["Vendor"] if r.get("PrimaryEmailAddr"))
		supplier = self.doc_for("Vendor", with_email["Id"])
		contacts = frappe.get_all(
			"Dynamic Link",
			filters={"link_doctype": "Supplier", "link_name": supplier.name, "parenttype": "Contact"},
		)
		self.assertTrue(contacts)
		with_term = next((r for r in self.data["Vendor"] if r.get("TermRef")), None)
		if with_term:
			self.assertEqual(
				self.doc_for("Vendor", with_term["Id"]).payment_terms,
				self.doc_for("Term", with_term["TermRef"]["value"]).name,
			)
		for record in self.data["Employee"]:
			self.assertEqual(self.doc_for("Employee", record["Id"]).company, COMPANY)

	def test_p3_s05_service_items_are_non_stock_and_inventory_items_use_fifo(self):
		"""P3-S05: service items are non-stock. Inventory items are stock items with FIFO."""
		for record in self.data["Item"]:
			doc = self.doc_for("Item", record["Id"])
			if record["Type"] == "Inventory":
				self.assertEqual((doc.is_stock_item, doc.valuation_method), (1, "FIFO"), record["Name"])
			else:
				self.assertEqual(doc.is_stock_item, 0, record["Name"])

	def test_p3_s06_terms_and_payment_methods(self):
		"""P3-S06: terms become Payment Terms Templates and payment methods become Modes of Payment."""
		for record in self.data["Term"]:
			doc = self.doc_for("Term", record["Id"])
			self.assertEqual(doc.doctype, "Payment Terms Template")
			if record.get("Type") == "STANDARD":
				self.assertEqual(doc.terms[0].credit_days, int(record.get("DueDays") or 0))
		for record in self.data["PaymentMethod"]:
			self.assertEqual(self.doc_for("PaymentMethod", record["Id"]).doctype, "Mode of Payment")

	def test_p3_s07_each_us_tax_code_has_a_tax_map_row_and_templates(self):
		"""P3-S07: each US tax code has a Tax Map row and a sales template with its rates."""
		for record in self.data["TaxCode"]:
			row = self.doc_for("TaxCode", record["Id"])
			self.assertEqual(row.status, "Mapped", record["Name"])
			template = frappe.get_doc("Sales Taxes and Charges Template", row.sales_template)
			self.assertEqual(template.company, COMPANY)
			self.assertEqual(len(template.taxes), len(record["SalesTaxRateList"]["TaxRateDetail"]))
			# Each rate posts to the QBO payable account of its agency, so R2 compares one account.
			for detail, row in zip(record["SalesTaxRateList"]["TaxRateDetail"], template.taxes, strict=True):
				rate = next(r for r in self.data["TaxRate"] if r["Id"] == detail["TaxRateRef"]["value"])
				agency = next(a for a in self.data["TaxAgency"] if a["Id"] == rate["AgencyRef"]["value"])
				payable = next(
					a for a in self.data["Account"] if a["Name"] == f"{agency['DisplayName']} Payable"
				)
				self.assertEqual(row.account_head, self.doc_for("Account", payable["Id"]).name)

	def test_p3_s09_a_second_run_creates_and_updates_nothing(self):
		"""P3-S09 (R6): a second run of the masters step creates 0 documents and updates 0 documents."""
		runs = run_masters(self.connection, self.data)
		self.assertEqual(sum(r.records_created for r in runs), 0)
		self.assertEqual(sum(r.records_updated for r in runs), 0)
		self.assertEqual(sum(r.records_failed for r in runs), 0)
		# The Migrate step shows these counts: each record read is counted once.
		for run in runs:
			counted = run.records_created + run.records_updated + run.records_skipped + run.records_failed
			self.assertEqual(counted, run.records_read, run.step)

	def test_p3_s11_check_r1_passes_for_all_master_entities(self):
		"""P3-S11: check R1 passes for all master entities on the recorded US data."""
		result = check_counts(self.connection.name, self.data)
		self.assertEqual(result["result"], "PASS", [r for r in result["rows"] if not r["ok"]])
