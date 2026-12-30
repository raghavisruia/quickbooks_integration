"""Supplier tax IDs from the QuickBooks Vendor Contact List (18 December 2026).

The QBO API masks each tax ID and shows only the last four digits. The Vendor Contact List report
in QuickBooks shows the full ID, and the user can export it. The import matches each row to the
supplier by the QuickBooks vendor name, checks the last four digits against the masked API value,
and fills the supplier's tax ID. It never writes a tax ID to a log, and it never replaces a tax ID
that ERPNext already has with a different one.
"""

import csv
import io
import json
import re

import frappe
from frappe import _

# The Vendor Contact List opens with these system report ids in every QuickBooks company.
REPORT_URL = (
	"https://qbo.intuit.com/app/report/builder?rptId=sbg%3A377ec128-023c-4a0e-b5c8-ed54a0646664&type=system"
)


def _connection(connection: str):
	doc = frappe.get_doc("QuickBooks Connection", connection)
	doc.check_permission("write")
	return doc


def _digits(value: str | None) -> str:
	return re.sub(r"\D", "", value or "")


def _mask(value: str | None) -> str:
	digits = _digits(value)
	return f"•••{digits[-4:]}" if digits else ""


@frappe.whitelist()
def tax_id_status(connection: str) -> dict:
	"""The suppliers that have a tax ID in QuickBooks, and whether ERPNext has it yet."""
	doc = _connection(connection)
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.query import query_all

	vendors = [v for v in query_all(QuickBooksClient(doc), "Vendor") if v.get("TaxIdentifier")]
	rows = []
	for vendor in vendors:
		supplier = _supplier_of(connection, vendor["Id"])
		current = frappe.db.get_value("Supplier", supplier, "tax_id") if supplier else None
		rows.append(
			{
				"vendor": vendor.get("DisplayName"),
				"supplier": supplier,
				"last4": _digits(vendor["TaxIdentifier"])[-4:],
				"in_erpnext": bool(current),
			}
		)
	return {"rows": rows, "report_url": REPORT_URL, "missing": sum(1 for r in rows if not r["in_erpnext"])}


def _supplier_of(connection: str, vendor_id: str) -> str | None:
	return frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": connection, "qbo_entity": "Vendor", "qbo_id": str(vendor_id)},
		"document_name",
	)


def read_rows(content: bytes | str, filename: str) -> list[dict]:
	"""Vendor name and tax ID of each row of a CSV or Excel export. QuickBooks puts the company
	name and the report title above the header row, so the reader looks for the header."""
	table = read_table(content, filename)
	header_at, vendor_col, tax_col = None, None, None
	for index, row in enumerate(table):
		cells = [str(c or "").strip().lower() for c in row]
		if "tax id" in cells and ("vendor" in cells or "supplier" in cells):
			header_at = index
			vendor_col = cells.index("vendor") if "vendor" in cells else cells.index("supplier")
			tax_col = cells.index("tax id")
			break
	if header_at is None:
		frappe.throw(
			_(
				"The file has no columns named Vendor and Tax ID. Add the Tax ID column to the report, then export it again."
			),
			title=_("Columns Missing"),
		)
	rows = []
	for row in table[header_at + 1 :]:
		if len(row) <= max(vendor_col, tax_col):
			continue
		vendor, tax_id = str(row[vendor_col] or "").strip(), str(row[tax_col] or "").strip()
		if vendor and tax_id:
			rows.append({"vendor": vendor, "tax_id": tax_id})
	return rows


XLSX_MAGIC = b"PK\x03\x04"
XLS_MAGIC = b"\xd0\xcf\x11\xe0"


def read_table(content: bytes | str, filename: str) -> list[list]:
	"""The rows of the upload, as lists of cells. The kind of file comes from its first bytes, not
	its name: Frappe gives a text file as str and a binary file as bytes, and a renamed file keeps
	its real format."""
	if isinstance(content, str):
		return list(csv.reader(io.StringIO(content.lstrip("\ufeff"))))
	if content.startswith(XLSX_MAGIC):
		from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

		return read_xlsx_file_from_attached_file(fcontent=content)
	if content.startswith(XLS_MAGIC):
		from frappe.utils.xlsxutils import read_xls_file_from_attached_file

		return read_xls_file_from_attached_file(content)
	for encoding in ("utf-8-sig", "cp1252"):
		try:
			return list(csv.reader(io.StringIO(content.decode(encoding))))
		except UnicodeDecodeError:
			continue
	return list(csv.reader(io.StringIO(content.decode("utf-8", errors="replace"))))


@frappe.whitelist(methods=["POST"])
def import_tax_ids(connection: str, file_url: str) -> dict:
	"""Fill the supplier tax IDs from an exported Vendor Contact List. Returns one result row for
	each file row, with the tax ID masked."""
	doc = _connection(connection)
	file = frappe.get_doc("File", {"file_url": file_url})
	rows = read_rows(file.get_content(), file.file_name or file_url)
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.query import query_all

	vendors = {v.get("DisplayName"): v for v in query_all(QuickBooksClient(doc), "Vendor")}
	results = []
	for row in rows:
		results.append(apply_row(connection, vendors.get(row["vendor"]), row))
	# The upload holds tax IDs, so it is not kept.
	frappe.delete_doc("File", file.name, ignore_permissions=True)
	applied = sum(1 for r in results if r["status"] == "Applied")
	if applied:
		set_step(connection, "imported")
	return {"results": results, "applied": applied}


# The tax ID row of the last setup screen: "imported" or "skipped" ends it (18 December 2026).
STEP_KEY = "qbo_tax_ids_step:{0}"


def set_step(connection: str, value: str) -> None:
	frappe.db.set_default(STEP_KEY.format(connection), value)


def step_view(connection) -> dict | None:
	"""For the last setup screen: the suppliers with a masked tax ID, from the data check, and
	whether the user imported or skipped them. None when there is nothing to import."""
	report = json.loads(connection.readiness_report or "[]")
	masked = next((item for item in report if item.get("key") == "masked_tax_ids"), None)
	count = (masked or {}).get("count") or 0
	if not count:
		return None
	return {"count": count, "state": frappe.db.get_default(STEP_KEY.format(connection.name)) or None}


def apply_row(connection: str, vendor: dict | None, row: dict) -> dict:
	result = {"vendor": row["vendor"], "tax_id": _mask(row["tax_id"])}
	if not vendor:
		return {**result, "status": "Not found", "note": _("No QuickBooks vendor has this name.")}
	supplier = _supplier_of(connection, vendor["Id"])
	if not supplier:
		return {**result, "status": "Not found", "note": _("This vendor is not in ERPNext yet.")}
	last4 = _digits(vendor.get("TaxIdentifier"))[-4:]
	if last4 and not _digits(row["tax_id"]).endswith(last4):
		return {
			**result,
			"status": "Mismatch",
			"note": _("The last four digits differ from QuickBooks, so the tax ID was not saved."),
		}
	current = frappe.db.get_value("Supplier", supplier, "tax_id")
	if current and _digits(current) != _digits(row["tax_id"]):
		return {
			**result,
			"status": "Kept",
			"note": _("ERPNext already has a different tax ID for {0}. Check it by hand.").format(supplier),
		}
	frappe.db.set_value("Supplier", supplier, "tax_id", row["tax_id"], update_modified=True)
	if "usa_compliance" in frappe.get_installed_apps():
		from usa_compliance.migration import save_qbo_tax_id

		# The US Tax tab keeps the TIN in a Password field, which only a document save encrypts.
		save_qbo_tax_id(supplier, {**vendor, "TaxIdentifier": row["tax_id"]})
	return {**result, "status": "Applied", "supplier": supplier}
