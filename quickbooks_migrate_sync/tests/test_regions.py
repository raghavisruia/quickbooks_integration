"""Phase 8: the GB, CA, AU, and Generic region modules on the recorded sandbox data (P8-S01 to
P8-S16). The class migrates each region one time, as gate step 7 does (reconcile/gate.py)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from quickbooks_migrate_sync.api.transport import set_transport
from quickbooks_migrate_sync.tests.replay import ReplayTransport, load_fixture

REGIONS = ("GB", "CA", "AU")
# The seeded invoices of tests/seed_regions.py: net 100 and the tax of the code.
TAX = {"GB": 20.0, "CA": 13.0, "AU": 10.0}
CODES = {"GB": "3", "CA": "5", "AU": "10"}


def connection_of(region: str):
	return frappe.get_last_doc("QuickBooks Connection", filters={"company": f"QMS Gate {region}"})


def mapped(connection: str, entity: str, qbo_id: str) -> str | None:
	return frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": connection, "qbo_entity": entity, "qbo_id": qbo_id},
		"document_name",
	)


class TestRegions(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		from quickbooks_migrate_sync.reconcile.gate import region_result

		super().setUpClass()
		frappe.flags.in_test = True
		cls.results = {region: region_result(region) for region in REGIONS}
		cls.connections = {region: connection_of(region) for region in REGIONS}

	def test_p8_s01_to_s03_each_tax_code_maps_and_two_rates_make_two_rows(self):
		"""P8-S01, P8-S02, P8-S03: each GB, CA, and AU tax code is mapped; a code with two rates (the CA
		combined code of the seed, and the GB code 0.0% ECG) builds a template with two rows."""
		for region, connection in self.connections.items():
			rows = frappe.get_all(
				"QuickBooks Tax Map",
				filters={"connection": connection.name},
				fields=["qbo_tax_code_name", "status"],
			)
			self.assertTrue(rows, region)
			self.assertEqual(
				{r.qbo_tax_code_name: r.status for r in rows if r.status != "Mapped"}, {}, region
			)
		for region, name in (("CA", "QMS-TEST GST PST"), ("GB", "0.0% ECG")):
			template = frappe.db.get_value(
				"QuickBooks Tax Map",
				{"connection": self.connections[region].name, "qbo_tax_code_name": name},
				"sales_template",
			)
			self.assertEqual(
				len(frappe.get_doc("Sales Taxes and Charges Template", template).taxes), 2, region
			)

	def test_p8_s04_to_s06_inclusive_and_exclusive_invoices_have_equal_amounts(self):
		"""P8-S04, P8-S05, P8-S06: the seeded exclusive (R1) and inclusive (R2) invoices come in with net 100,
		the tax of the code, and the QBO total. On a TaxInclusive record QBO gives the net line amount."""
		for region, connection in self.connections.items():
			history = load_fixture(region, "history")["interactions"]
			invoices = [
				r
				for i in history
				for r in ((i["response"].get("body") or {}).get("QueryResponse") or {}).get("Invoice") or []
				if (r.get("PrivateNote") or "") in ("QMS-TEST-R1", "QMS-TEST-R2")
			]
			self.assertEqual(len(invoices), 2, region)
			for record in invoices:
				name = mapped(connection.name, "Invoice", record["Id"])
				net, tax, total = frappe.db.get_value(
					"Sales Invoice", name, ["net_total", "total_taxes_and_charges", "grand_total"]
				)
				self.assertEqual(
					(net, tax, total),
					(100.0, TAX[region], record["TotalAmt"]),
					(region, record["GlobalTaxCalculation"]),
				)

	def test_p8_s07_to_s09_the_full_migration_reconciles(self):
		"""P8-S07, P8-S08, P8-S09: R1 to R5 pass for GB, CA, and AU on the recorded data, as of the opening
		date and as of today. A difference that QBO itself holds is an amount in review."""
		for region, outcome in self.results.items():
			failed = {
				c["check"]: [r for r in c["rows"] if not r["ok"]][:3]
				for c in outcome["checks"]
				if c["result"] != "PASS"
			}
			self.maxDiff = None
			self.assertEqual(failed, {}, region)
		# The gaps come from QBO data only (the trial balance less the report rows), so a gap item
		# holds the difference that QBO itself has (docs/api-notes.md, "Phase 8 facts").
		gaps = {
			(region, round(item.qbo_total, 2))
			for region, connection in self.connections.items()
			for item in frappe.get_all(
				"QuickBooks Review Item",
				filters={
					"connection": connection.name,
					"qbo_id": ("like", "ledger-difference-%"),
					"status": "Open",
				},
				fields=["qbo_total"],
			)
		}
		self.assertTrue({("GB", -4338.07), ("AU", -6040.65), ("AU", -5543.48)} <= gaps, gaps)

	def test_p8_s10_to_s12_an_outbound_invoice_has_line_codes_and_an_equal_total(self):
		"""P8-S10, P8-S11, P8-S12: the payload of an ERPNext invoice has the real code on each line,
		GlobalTaxCalculation, and one tax line for each rate; the recorded QBO answer to that form of
		payload (outbound_region) has an equal total."""
		from quickbooks_migrate_sync.mappers.outbound import build
		from quickbooks_migrate_sync.mappers.outbound.refs import OutboundContext

		for region, connection in self.connections.items():
			template = frappe.db.get_value(
				"QuickBooks Tax Map",
				{"connection": connection.name, "qbo_tax_code_id": CODES[region]},
				"sales_template",
			)
			doc = frappe.get_doc(
				{
					"doctype": "Sales Invoice",
					"company": connection.company,
					"customer": mapped(connection.name, "Customer", "1"),
					"posting_date": today(),
					"currency": connection.home_currency,
					"conversion_rate": 1,
					"selling_price_list": frappe.db.get_value("Price List", {"selling": 1}),
					"items": [{"item_code": mapped(connection.name, "Item", "5"), "qty": 1, "rate": 100}],
					"taxes_and_charges": template,
				}
			)
			doc.name = f"QMS-TEST-{region}-1"
			doc.set_missing_values()
			doc.calculate_taxes_and_totals()
			payload = build(OutboundContext.for_doc(connection, doc), "Invoice", doc)
			self.assertEqual(
				payload["Line"][0]["SalesItemLineDetail"]["TaxCodeRef"]["value"], CODES[region], region
			)
			self.assertEqual(payload["GlobalTaxCalculation"], "TaxExcluded", region)
			self.assertEqual(payload["TxnTaxDetail"]["TotalTax"], TAX[region], region)
			recorded = next(
				i["response"]["body"]["Invoice"]
				for i in load_fixture(region, "outbound_region")["interactions"]
				if i["request"]["method"] == "POST" and "operation" not in (i["request"].get("query") or {})
			)
			self.assertEqual(recorded["TotalAmt"], round(100 + TAX[region], 2), region)
			# One tax line for each rate, with the rate IDs that QBO returned for this code.
			sent = [
				line["TaxLineDetail"]["TaxRateRef"]["value"] for line in payload["TxnTaxDetail"]["TaxLine"]
			]
			answer = [
				line["TaxLineDetail"]["TaxRateRef"]["value"] for line in recorded["TxnTaxDetail"]["TaxLine"]
			]
			self.assertEqual(sent, answer, region)
			self.assertEqual(
				{line["TaxLineDetail"]["NetAmountTaxable"] for line in payload["TxnTaxDetail"]["TaxLine"]},
				{100.0},
				region,
			)

	def test_p8_s10_a_mixed_rate_invoice_and_a_bill_have_the_code_of_each_line(self):
		"""P8-S10 (rounds 1 and 2 of phase 8): a GB invoice with a row of the zero-rated code has two
		codes, and the override of one code cannot carry both, so it goes to review (D19). An invoice
		with no tax sends NotApplicable and the no-tax code; each line of a bill has a code too."""
		from quickbooks_migrate_sync.mappers.outbound import build
		from quickbooks_migrate_sync.mappers.outbound.refs import OutboundContext, OutboundReview

		connection = self.connections["GB"]
		vat = frappe.db.get_value(
			"Account", {"company": connection.company, "account_type": "Tax", "is_group": 0}
		)
		zero = frappe.get_doc(
			{
				"doctype": "Item Tax Template",
				"title": "QMS Zero",
				"company": connection.company,
				"taxes": [{"tax_type": vat, "tax_rate": 0}],
			}
		).insert()
		frappe.db.set_value(
			"QuickBooks Tax Map",
			{"connection": connection.name, "qbo_tax_code_id": "10"},
			"item_tax_template",
			zero.name,
		)
		template = frappe.db.get_value(
			"QuickBooks Tax Map", {"connection": connection.name, "qbo_tax_code_id": "3"}, "sales_template"
		)
		item = mapped(connection.name, "Item", "5")
		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"name": "QMS-TEST-GB-MIX",
				"company": connection.company,
				"customer": mapped(connection.name, "Customer", "1"),
				"posting_date": today(),
				"currency": connection.home_currency,
				"conversion_rate": 1,
				"selling_price_list": frappe.db.get_value("Price List", {"selling": 1}),
				"items": [
					{"item_code": item, "qty": 1, "rate": 100},
					{"item_code": item, "qty": 1, "rate": 50, "item_tax_template": zero.name},
				],
				"taxes_and_charges": template,
			}
		)
		doc.set_missing_values()
		doc.calculate_taxes_and_totals()
		with self.assertRaises(OutboundReview):
			build(OutboundContext.for_doc(connection, doc), "Invoice", doc)
		# Round 3: a zero-rated invoice keeps its own code, which goes on the VAT return.
		zero_template = frappe.db.get_value(
			"QuickBooks Tax Map", {"connection": connection.name, "qbo_tax_code_id": "10"}, "sales_template"
		)
		zeroed = frappe.copy_doc(doc)
		zeroed.name = "QMS-TEST-GB-ZERO"
		zeroed.taxes_and_charges = zero_template
		zeroed.set("taxes", [])
		for row in zeroed.items:
			row.item_tax_template = None
		zeroed.set_missing_values()
		zeroed.calculate_taxes_and_totals()
		payload = build(OutboundContext.for_doc(connection, zeroed), "Invoice", zeroed)
		self.assertEqual(
			(payload["GlobalTaxCalculation"], payload["TxnTaxDetail"]["TotalTax"]), ("TaxExcluded", 0)
		)
		self.assertEqual(payload["TxnTaxDetail"]["TxnTaxCodeRef"]["value"], "10")
		self.assertEqual(
			{line["SalesItemLineDetail"]["TaxCodeRef"]["value"] for line in payload["Line"]}, {"10"}
		)
		untaxed = frappe.copy_doc(doc)
		untaxed.name = "QMS-TEST-GB-NOTAX"
		untaxed.taxes_and_charges = None
		untaxed.set("taxes", [])
		for row in untaxed.items:
			row.item_tax_template = None
		untaxed.calculate_taxes_and_totals()
		payload = build(OutboundContext.for_doc(connection, untaxed), "Invoice", untaxed)
		no_vat = frappe.db.get_value(
			"QuickBooks Tax Map",
			{"connection": connection.name, "qbo_tax_code_name": "No VAT"},
			"qbo_tax_code_id",
		)
		self.assertEqual(payload["GlobalTaxCalculation"], "NotApplicable")
		self.assertEqual(
			{line["SalesItemLineDetail"]["TaxCodeRef"]["value"] for line in payload["Line"]}, {no_vat}
		)
		bill = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"name": "QMS-TEST-GB-BILL",
				"company": connection.company,
				"supplier": frappe.db.get_value(
					"QuickBooks Record Map",
					{"connection": connection.name, "qbo_entity": "Vendor", "document_name": ("is", "set")},
					"document_name",
				),
				"posting_date": today(),
				"currency": connection.home_currency,
				"conversion_rate": 1,
				"buying_price_list": frappe.db.get_value("Price List", {"buying": 1}),
				"items": [
					{
						"item_code": item,
						"qty": 1,
						"rate": 40,
						"expense_account": frappe.db.get_value(
							"Account", {"company": connection.company, "root_type": "Expense", "is_group": 0}
						),
					}
				],
				"taxes_and_charges": frappe.db.get_value(
					"QuickBooks Tax Map",
					{"connection": connection.name, "qbo_tax_code_id": "3"},
					"purchase_template",
				),
			}
		)
		bill.set_missing_values()
		bill.calculate_taxes_and_totals()
		payload = build(OutboundContext.for_doc(connection, bill), "Bill", bill)
		detail = payload["Line"][0].get("AccountBasedExpenseLineDetail") or payload["Line"][0].get(
			"ItemBasedExpenseLineDetail"
		)
		self.assertEqual(detail["TaxCodeRef"]["value"], "3")
		self.assertEqual(payload["GlobalTaxCalculation"], "TaxExcluded")

	def test_p8_s14_a_region_only_entity_is_a_region_limit(self):
		"""P8-S14: an InventoryAdjustment in a non-US company goes to review as a Region Limit."""
		from quickbooks_migrate_sync.engine import inbound
		from quickbooks_migrate_sync.engine.mapper import MapperContext

		connection = self.connections["GB"]
		record = {"Id": "QMS-IA", "SyncToken": "0", "TxnDate": today(), "Line": []}
		self.assertEqual(
			inbound.process(
				MapperContext.for_connection(connection), "InventoryAdjustment", record, sync=True
			),
			"In Review",
		)
		item = frappe.db.get_value(
			"QuickBooks Review Item",
			{"connection": connection.name, "qbo_id": "QMS-IA"},
			["category", "summary"],
			as_dict=True,
		)
		self.assertEqual(item.category, "Region Limit")

	def test_p8_s15_a_non_us_company_decodes_accents(self):
		"""P8-S15 (VERIFY 6): the GB customer with accents of the seed comes in with the same text."""
		from quickbooks_migrate_sync.tests.seed_regions import ACCENT_NAME

		name = frappe.db.get_value("Customer", {"customer_name": ACCENT_NAME})
		self.assertTrue(name)
		self.assertEqual(
			frappe.db.get_value("Customer", name, "customer_name"), "QMS-TEST Café Müller Ångström"
		)

	def test_p8_s16_a_sync_of_one_connection_leaves_the_other_alone(self):
		"""P8-S16: two connections of two regions on one site. A poll batch of the GB connection
		changes no row or document of the AU company, and the GB record maps to the GB company."""
		from quickbooks_migrate_sync.engine import poll

		gb, au = self.connections["GB"], self.connections["AU"]
		before = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": au.name},
			fields=["name", "modified"],
			order_by="name",
		)
		au_documents = frappe.db.count("Sales Invoice", {"company": au.company})
		history = load_fixture("GB", "history")["interactions"]
		record = next(
			r
			for i in history
			for r in ((i["response"].get("body") or {}).get("QueryResponse") or {}).get("Invoice") or []
			if r.get("PrivateNote") == "QMS-TEST-R1"
		)
		changed = {
			**record,
			"SyncToken": str(int(record["SyncToken"]) + 1),
			"PrivateNote": "QMS-TEST-R1 edited",
		}
		transport = ReplayTransport()
		set_transport(transport)
		try:
			run = poll.start_run(gb.name, 0, None)
			poll.apply_changes(gb, {"Invoice": [changed]}, run)
		finally:
			set_transport(None)
		self.assertFalse([r for r in transport.requests if au.realm_id in r.url])
		edited = mapped(gb.name, "Invoice", record["Id"])
		self.assertEqual(frappe.db.get_value("Sales Invoice", edited, "company"), gb.company)
		after = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": au.name},
			fields=["name", "modified"],
			order_by="name",
		)
		self.assertEqual(before, after)
		self.assertEqual(frappe.db.count("Sales Invoice", {"company": au.company}), au_documents)
