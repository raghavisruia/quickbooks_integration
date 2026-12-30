"""Phase 3 follow-up items, corrected at the start of phase 4: P3-S07, P3-S08, P3-S09, P3-S10."""

import frappe

from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.migrate import jobs
from quickbooks_integration.migrate.masters import run_entity
from quickbooks_integration.migrate.match import accept_pairs, find_pairs
from quickbooks_integration.regions.templates import template
from quickbooks_integration.tests.test_masters import MastersTestCase, make_company, masters_connection

META = {"SyncToken": "0", "MetaData": {"LastUpdatedTime": "2026-10-24T12:17:04-07:00"}}


class TestMastersFollowup(MastersTestCase):
	def ctx(self, connection):
		ctx = MapperContext.for_connection(connection)
		ctx.data = self.data
		return ctx

	def path_two(self, realm: str, company: str, abbr: str):
		return masters_connection(realm, make_company(company, abbr), company_path="Existing Company")

	def test_p3_s07_a_free_named_rate_account_keeps_its_name_on_update(self):
		"""P3-S07: a rate account that got a free name keeps it when the rate changes in QBO."""
		connection = self.path_two("9341458749300031", "QMS Follow Tax Co", "QMSFT")
		parent = frappe.db.get_value(
			"Account", {"company": connection.company, "account_type": "Tax", "is_group": 1}
		)
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": "QMS-TEST GST",
				"company": connection.company,
				"parent_account": parent,
				"account_type": "Tax",
			}
		).insert()
		rate = {**META, "Id": "QMS-R1", "Name": "QMS-TEST GST", "RateValue": 5}
		ctx = self.ctx(connection)
		ctx.data = {"TaxRate": [rate], "Account": [], "TaxAgency": []}
		run_entity(ctx, registry.get("TaxRate"), [rate])
		name = frappe.db.get_value(
			"QuickBooks Record Map", {"connection": connection.name, "qbo_id": "QMS-R1"}, "document_name"
		)
		self.assertEqual(frappe.db.get_value("Account", name, "account_name"), "QMS-TEST GST (QuickBooks)")
		changed = {**rate, "SyncToken": "1", "RateValue": 6}
		run_entity(ctx, registry.get("TaxRate"), [changed])
		self.assertEqual(frappe.db.get_value("Account", name, "account_name"), "QMS-TEST GST (QuickBooks)")

	def test_p3_s08_path_two_term_gets_a_free_name(self):
		"""P3-S08: on path 2 a term never links by name, so a new template gets a free name."""
		connection = self.path_two("9341458749300032", "QMS Follow Term Co", "QMST2")
		term = self.data["Term"][0]
		run_entity(self.ctx(connection), registry.get("Term"), [term])
		name = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": connection.name, "qbo_id": term["Id"], "qbo_entity": "Term"},
			"document_name",
		)
		self.assertNotEqual(name, term["Name"], "the class run made a template with this name already")

	def test_p3_s08_an_accepted_item_pair_gets_the_company_default_only(self):
		"""P3-S08: the masters step visits an accepted item pair once and adds only the Item Default."""
		connection = self.path_two("9341458749300033", "QMS Follow Item Co", "QMSI")
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "QMS-TEST Paired Item",
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"description": "kept",
			}
		).insert()
		record = {
			**META,
			"Id": "QMS-PI",
			"Name": "QMS-TEST Paired Item",
			"Type": "Service",
			"Description": "QBO text",
		}
		data = {"Item": [record]}
		accept_pairs(connection, find_pairs(connection, data), [{"entity": "Item", "qbo_id": "QMS-PI"}])
		ctx = self.ctx(connection)
		ctx.data = data
		run = run_entity(ctx, registry.get("Item"), [record])
		self.assertEqual(run.records_failed, 0)
		item = frappe.get_doc("Item", "QMS-TEST Paired Item")
		self.assertEqual(item.description, "kept", "a pair never changes the record's fields")
		self.assertIn(connection.company, [d.company for d in item.item_defaults])
		second = run_entity(ctx, registry.get("Item"), [record])
		self.assertEqual(second.records_skipped, 1, "the pair is current after its first visit")

	def test_p3_s07_a_template_with_other_rows_is_not_reused(self):
		"""P3-S07: a template with the same title and other rows stays as it is. The code gets a new one."""
		ctx = self.ctx(self.connection)
		account = frappe.db.get_value(
			"Account", {"company": self.connection.company, "account_type": "Tax", "is_group": 0}
		)
		rows = [{"charge_type": "On Net Total", "account_head": account, "rate": 1, "description": "a"}]
		first = template(ctx, "Sales Taxes and Charges Template", "QMS-TEST Title", rows)
		self.assertEqual(template(ctx, "Sales Taxes and Charges Template", "QMS-TEST Title", rows), first)
		other = template(ctx, "Sales Taxes and Charges Template", "QMS-TEST Title", [{**rows[0], "rate": 2}])
		self.assertNotEqual(other, first)

	def test_oi20_with_taxjar_on_the_quickbooks_sales_templates_are_disabled(self):
		"""OI-20: TaxJar taxes the rows of another template as a charge, so with TaxJar on, the QuickBooks
		sales templates are disabled: new and reused ones, but not the default one. Purchase templates
		stay on, because TaxJar does not calculate purchases."""
		from unittest.mock import patch

		from quickbooks_integration.integrations import taxjar

		ctx = self.ctx(self.connection)
		account = frappe.db.get_value(
			"Account", {"company": self.connection.company, "account_type": "Tax", "is_group": 0}
		)
		rows = [{"charge_type": "On Net Total", "account_head": account, "rate": 1, "description": "a"}]
		sales, purchase = "Sales Taxes and Charges Template", "Purchase Taxes and Charges Template"
		disabled = lambda doctype, name: frappe.db.get_value(doctype, name, "disabled")  # noqa: E731
		kept = template(ctx, sales, "QMS-OI20 Kept", rows)
		default = template(ctx, sales, "QMS-OI20 Default", rows)
		frappe.db.set_value(sales, default, "is_default", 1)
		with patch.object(taxjar, "calculates", return_value=True):
			new = template(ctx, sales, "QMS-OI20 New", rows)
			self.assertEqual(template(ctx, sales, "QMS-OI20 Kept", rows), kept)
			self.assertEqual(template(ctx, sales, "QMS-OI20 Default", rows), default)
			bought = template(ctx, purchase, "QMS-OI20 Bought", rows)
		self.assertEqual(
			[
				disabled(sales, new),
				disabled(sales, kept),
				disabled(sales, default),
				disabled(purchase, bought),
			],
			[1, 1, 0, 0],
		)
		self.assertEqual(disabled(sales, template(ctx, sales, "QMS-OI20 Off", rows)), 0, "TaxJar off")

	def test_p3_s09_the_tax_step_runs_as_a_job_under_the_chain_lock(self):
		"""P3-S09: the tax step is a job, and it shares the lock of the masters chain."""
		connection = masters_connection("9341458749300034", None)
		try:
			self.assertEqual(jobs.queue_tax_codes(connection), {"queued": True})
			with self.assertRaises(frappe.ValidationError):
				jobs.queue_masters(connection)
		finally:
			frappe.cache.delete_value(jobs.lock_key(connection.name))

	def test_p3_s10_a_later_slice_refreshes_only_its_own_chain(self):
		"""P3-S10 (phase 4 round 1 B1): slice 1 reads the lock that slice 0 took and refreshes it.
		A slice of another chain does not take a lock that is not its own."""
		connection = masters_connection("9341458749300035", None)
		try:
			jobs.queue_masters(connection)
			chain = frappe.cache.get_value(jobs.lock_key(connection.name))
			self.assertTrue(chain)
			self.assertEqual(jobs.queue_masters(connection, 1, chain=chain), {"queued": True})
			self.assertEqual(jobs.queue_masters(connection, 1, chain="other-chain"), {"queued": False})
		finally:
			frappe.cache.delete_value(jobs.lock_key(connection.name))
