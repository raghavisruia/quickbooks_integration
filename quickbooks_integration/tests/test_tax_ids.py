"""Supplier tax IDs from the exported QuickBooks Vendor Contact List (18 December 2026)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup import tax_ids

EXPORT = (
	b"Mould Consulting Labs\n"
	b"Vendor Contact List\n"
	b"\n"
	b"Vendor,Phone Numbers,Email,Full name,Billing address,Account #,Tax ID\n"
	b"Apex Resin Supply,(555) 050-1002,a@example.com,Fay,926 Commerce,MCL-4402,12-3456789\n"
	b"Blue Sky Travel Agency,(555) 050-1004,b@example.com,Hana,952 Commerce,MCL-4404,\n"
)


class TestTaxIds(IntegrationTestCase):
	def test_reader_finds_the_header_below_the_report_title(self):
		rows = tax_ids.read_rows(EXPORT, "vendors.csv")
		self.assertEqual(rows, [{"vendor": "Apex Resin Supply", "tax_id": "12-3456789"}])

	def test_reader_refuses_a_file_without_the_tax_id_column(self):
		with self.assertRaises(frappe.ValidationError):
			tax_ids.read_rows(b"Vendor,Email\nA,a@example.com\n", "vendors.csv")

	def supplier(self, name, tax_id=None):
		if not frappe.db.exists("Supplier", name):
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": name,
					"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}),
				}
			).insert()
		frappe.db.set_value("Supplier", name, "tax_id", tax_id)
		return name

	def apply(self, supplier, masked, file_value):
		vendor = {"Id": "77", "DisplayName": "QA Vendor", "TaxIdentifier": masked}
		with patch.object(tax_ids, "_supplier_of", return_value=supplier):
			return tax_ids.apply_row("QBC-TEST", vendor, {"vendor": "QA Vendor", "tax_id": file_value})

	def test_matching_last_four_digits_fill_the_tax_id(self):
		name = self.supplier("QA Tax Id Match")
		result = self.apply(name, "XXXXX6789", "12-3456789")
		self.assertEqual(result["status"], "Applied")
		self.assertEqual(result["tax_id"], "•••6789")
		self.assertEqual(frappe.db.get_value("Supplier", name, "tax_id"), "12-3456789")

	def test_different_last_four_digits_are_refused(self):
		name = self.supplier("QA Tax Id Mismatch")
		result = self.apply(name, "XXXXX1111", "12-3456789")
		self.assertEqual(result["status"], "Mismatch")
		self.assertFalse(frappe.db.get_value("Supplier", name, "tax_id"))

	def test_a_different_existing_tax_id_is_kept(self):
		name = self.supplier("QA Tax Id Keep", "98-7654321")
		result = self.apply(name, "XXXXX6789", "12-3456789")
		self.assertEqual(result["status"], "Kept")
		self.assertEqual(frappe.db.get_value("Supplier", name, "tax_id"), "98-7654321")

	def test_the_us_tax_tab_keeps_the_tax_id_encrypted(self):
		"""With USA Compliance, the tax ID goes to the US Tax tab as a W-9 with its TIN type. The TIN
		field is a Password field: a direct write stored the full ID as plain text in the column."""
		if "usa_compliance" not in frappe.get_installed_apps():
			self.skipTest("USA Compliance is not installed")
		from frappe.utils.password import get_decrypted_password

		name = self.supplier("QA Tax Id US Tab")
		self.assertEqual(self.apply(name, "XXXXX6789", "12-3456789")["status"], "Applied")
		stored = frappe.db.get_value("Supplier", name, ["us_tin", "us_tin_type", "us_form"], as_dict=True)
		self.assertNotIn("3456789", stored.us_tin or "", "the column holds no plain tax ID")
		self.assertEqual(get_decrypted_password("Supplier", name, "us_tin"), "12-3456789")
		self.assertEqual((stored.us_tin_type, stored.us_form), ("EIN", "W-9"))


class TestTaxIdStep(IntegrationTestCase):
	"""The tax ID row of the last setup screen (owner decision of 18 December 2026)."""

	def connection(self, count):
		report = [{"key": "masked_tax_ids", "severity": "warning", "count": count}]
		return frappe._dict(name="QBC-TAXSTEP", readiness_report=json.dumps(report))

	def setUp(self):
		super().setUp()
		frappe.db.set_default(tax_ids.STEP_KEY.format("QBC-TAXSTEP"), "")

	def test_the_row_shows_the_count_until_the_user_acts(self):
		self.assertEqual(tax_ids.step_view(self.connection(37)), {"count": 37, "state": None})
		tax_ids.set_step("QBC-TAXSTEP", "skipped")
		self.assertEqual(tax_ids.step_view(self.connection(37))["state"], "skipped")

	def test_no_masked_tax_ids_means_no_row(self):
		self.assertIsNone(tax_ids.step_view(self.connection(0)))


class TestReadAnyFile(IntegrationTestCase):
	"""The upload can be CSV or Excel, as text or bytes, with any name (mock cycle, 18 Dec 2026:
	Frappe gave the CSV as text and the reader failed)."""

	TABLE = [
		["Test Co"],
		["Vendor Contact List"],
		[],
		["Vendor", "Company", "Tax ID", "Track 1099"],
		["Acme Supply", "Acme Supply", "12-3456789", "Yes"],
		["Beta Parts", "", "98-7654321", "No"],
	]

	def csv_text(self) -> str:
		import csv
		import io

		out = io.StringIO()
		csv.writer(out).writerows(self.TABLE)
		return out.getvalue()

	def expected(self):
		return [{"vendor": "Acme Supply", "tax_id": "12-3456789"}, {"vendor": "Beta Parts", "tax_id": "98-7654321"}]

	def test_csv_as_text(self):
		self.assertEqual(tax_ids.read_rows(self.csv_text(), "list.csv"), self.expected())

	def test_csv_as_bytes_with_a_byte_order_mark(self):
		self.assertEqual(tax_ids.read_rows(("﻿" + self.csv_text()).encode(), "list.csv"), self.expected())

	def test_excel_even_with_a_wrong_name(self):
		from frappe.utils.xlsxutils import make_xlsx

		content = make_xlsx(self.TABLE, "Vendors").getvalue()
		self.assertEqual(tax_ids.read_rows(content, "list.csv"), self.expected())
