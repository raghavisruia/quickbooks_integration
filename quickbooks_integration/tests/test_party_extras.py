"""The resale number of a QBO customer goes to the USA Compliance field (mock cycle, 18 Dec 2026)."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.mappers.masters import customer


class TestResaleNumber(IntegrationTestCase):
	def extras(self, record: dict, has_field: bool) -> dict:
		meta = mock.Mock()
		meta.has_field.side_effect = lambda f: has_field if f == "us_resale_number" else False
		with mock.patch.object(frappe, "get_meta", return_value=meta):
			return customer.party_extras(record)

	def test_the_number_fills_the_usa_compliance_field(self):
		self.assertEqual(self.extras({"ResaleNum": "RS-0003"}, True).get("us_resale_number"), "RS-0003")

	def test_without_usa_compliance_the_number_is_left_out(self):
		self.assertNotIn("us_resale_number", self.extras({"ResaleNum": "RS-0003"}, False))

	def test_a_customer_with_no_number_sets_nothing(self):
		self.assertNotIn("us_resale_number", self.extras({}, True))


class TestTaxJarExemption(IntegrationTestCase):
	"""Interim: a customer that QBO does not tax gets a TaxJar exemption type (18 Dec 2026)."""

	def exemption(self, record: dict, has_field: bool = True) -> dict:
		meta = mock.Mock()
		meta.has_field.side_effect = lambda f: has_field if f == "taxjar_exemption_type" else False
		with mock.patch.object(frappe, "get_meta", return_value=meta):
			return customer.taxjar_exemption(record)

	def test_a_reseller_is_wholesale(self):
		self.assertEqual(self.exemption({"Taxable": False, "ResaleNum": "RS-1"}), {"taxjar_exemption_type": "Wholesale"})

	def test_an_exempt_customer_with_no_number_is_other(self):
		self.assertEqual(self.exemption({"Taxable": False}), {"taxjar_exemption_type": "Other"})

	def test_a_taxable_customer_or_no_flag_sets_nothing(self):
		self.assertEqual(self.exemption({"Taxable": True}), {})
		self.assertEqual(self.exemption({}), {})

	def test_without_taxjar_nothing_is_set(self):
		self.assertEqual(self.exemption({"Taxable": False}, has_field=False), {})


class TestSalesTaxOff(IntegrationTestCase):
	"""With QBO's sales tax off, QBO reports every customer as not taxable (Mould, 55 of 55). The
	flag then means nothing, so no exemption is set anywhere."""

	def test_no_exemption_when_qbo_sales_tax_is_off(self):
		meta = mock.Mock()
		meta.has_field.return_value = True
		with mock.patch.object(frappe, "get_meta", return_value=meta):
			self.assertEqual(customer.taxjar_exemption({"Taxable": False}, sales_tax=False), {})
			self.assertNotIn("exempt_from_sales_tax", customer.party_extras({"Taxable": False}, sales_tax=False))
			self.assertEqual(customer.party_extras({"Taxable": False}, sales_tax=True)["exempt_from_sales_tax"], 1)

	def test_the_sales_tax_flag_comes_from_the_connection(self):
		ctx = frappe._dict(connection=frappe._dict(enabled_features='{"sales_tax": false}'))
		self.assertFalse(customer.qbo_sales_tax(ctx))
		ctx.connection.enabled_features = "{}"
		self.assertTrue(customer.qbo_sales_tax(ctx), "an older connection keeps the old behavior")


class TestRecordedElsewhere(IntegrationTestCase):
	"""A document copied from QuickBooks tells other apps that QuickBooks decided its withholding."""

	def test_mark_inbound_sets_the_flag(self):
		from quickbooks_integration.engine.mapper import mark_inbound

		doc = frappe.new_doc("Payment Entry")
		mark_inbound(doc)
		self.assertTrue(doc.flags.recorded_elsewhere)
