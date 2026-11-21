"""Tax Map rows for the QBO tax codes of a connection. Phase 3 maps them to templates."""

import json

import frappe
from frappe.utils import flt, now_datetime

from quickbooks_migrate_sync.api.query import query_all


def rate_rows(rate_list: dict | None, rates: dict, side: str) -> list[dict]:
	rows = []
	for detail in (rate_list or {}).get("TaxRateDetail", []):
		rate_id = detail["TaxRateRef"]["value"]
		rate = rates.get(rate_id, {})
		rows.append(
			{
				"id": rate_id,
				"name": rate.get("Name"),
				"rate": flt(rate.get("RateValue")),
				"type": detail.get("TaxTypeApplicable"),
				"side": side,
			}
		)
	return rows


def sync_tax_maps(connection, client) -> list[dict]:
	"""Create one Tax Map row for each QBO tax code. Existing rows keep their mapping."""
	rates = {r["Id"]: r for r in query_all(client, "TaxRate")}
	codes = query_all(client, "TaxCode")
	rows = [upsert_tax_map(connection.name, code, rates) for code in codes]
	# The marker tells "loaded, no codes" apart from "not loaded".
	connection.db_set("tax_codes_loaded_on", now_datetime())
	return rows


def upsert_tax_map(connection_name: str, code: dict, rates: dict) -> dict:
	sales_rows = rate_rows(code.get("SalesTaxRateList"), rates, "Sales")
	purchase_rows = rate_rows(code.get("PurchaseTaxRateList"), rates, "Purchase")
	tax_type = "Both" if sales_rows and purchase_rows else ("Purchase" if purchase_rows else "Sales")
	values = {
		"qbo_tax_code_name": code.get("Name"),
		"rate_percent": sum(r["rate"] for r in (sales_rows or purchase_rows)),
		"qbo_rates": json.dumps(sales_rows + purchase_rows),
		"tax_type": tax_type,
	}
	name = frappe.db.get_value(
		"QuickBooks Tax Map", {"connection": connection_name, "qbo_tax_code_id": code["Id"]}
	)
	if name:
		doc = frappe.get_doc("QuickBooks Tax Map", name)
		doc.update(values)
		# A code that now applies to another side needs its mapping again, not a failed reload.
		if doc.status == "Mapped" and not doc.templates_complete():
			doc.status = "Needs Mapping"
		doc.flags.qbo_tax_sync = True
		doc.save()
	else:
		doc = frappe.get_doc(
			{
				"doctype": "QuickBooks Tax Map",
				"connection": connection_name,
				"qbo_tax_code_id": code["Id"],
				**values,
			}
		)
		doc.flags.qbo_tax_sync = True
		doc.insert()
	return {
		"name": doc.name,
		"qbo_tax_code_id": code["Id"],
		"qbo_tax_code_name": doc.qbo_tax_code_name,
		"status": doc.status,
	}
