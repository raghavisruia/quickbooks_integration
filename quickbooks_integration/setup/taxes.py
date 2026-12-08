"""Tax Map rows for the QBO tax codes of a connection. Phase 3 maps them to templates."""

import json

import frappe
from frappe.utils import flt, now_datetime

from quickbooks_integration.api.query import query_all

TEMPLATE_SIDES = (
	("Sales Taxes and Charges Template", "sales_template"),
	("Purchase Taxes and Charges Template", "purchase_template"),
)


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
	from quickbooks_integration.api.batch import read_lists

	lists = read_lists(client, ("TaxRate", "TaxCode"))
	rates = {r["Id"]: r for r in lists["TaxRate"]}
	codes = lists["TaxCode"]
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
		# A reload keeps the account of each rate that the template builder stored (phase 5).
		accounts = {(r["id"], r["side"]): r.get("account") for r in json.loads(doc.qbo_rates or "[]")}
		new_rates = json.loads(values["qbo_rates"])
		for rate in new_rates:
			if accounts.get((rate["id"], rate["side"])):
				rate["account"] = accounts[(rate["id"], rate["side"])]
		values["qbo_rates"] = json.dumps(new_rates)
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


def load_and_map(connection, client) -> None:
	"""The tax mapping step: read the rates and codes, make the tax accounts, and map each code.

	The region module builds the templates of each code it can map (US in this phase). The
	other codes stay "Needs Mapping" for the user (P3-S07).
	"""
	from quickbooks_integration.engine.mapper import MapperContext
	from quickbooks_integration.engine.registry import registry
	from quickbooks_integration.migrate.masters import run_entity

	# The rates post to the QBO tax payable accounts, so the accounts and agencies come first.
	entities = ("Account", "TaxAgency", "TaxRate", "TaxCode")
	from quickbooks_integration.api.batch import read_lists

	data = read_lists(client, entities)
	ctx = MapperContext.for_connection(connection)
	ctx.data = data
	# No write on the connection row here: a write after the QuickBooks calls can meet MariaDB
	# error 1020. The completed TaxCode Sync Run is the "loaded" marker (wizard.tax_codes_loaded).
	# Path 2 maps the accounts and agencies after the match decision, in the masters step. A rate
	# whose payable account is not mapped yet waits, and its code stays for the user (B2).
	for entity in entities if ctx.match_by_name else ("TaxRate", "TaxCode"):
		run_entity(ctx, registry.get(entity), data[entity])
	if ctx.match_by_name:
		clear_unmapped_defaults(connection)
	# A production connection made from a test company takes the mapping of the codes with the
	# same name (Set up production).
	from quickbooks_integration.setup.finish import copy_tax_maps

	copy_tax_maps(connection)


def clear_unmapped_defaults(connection) -> None:
	"""Path 1: the new company gets the standard ERPNext tax templates of its country, and one of
	them ("US ST 6%") is the default. No QBO tax code maps to it, so each document with the
	default tax would wait in review (D21), and a bill would get a tax that QBO does not have.
	A template that a Tax Map row uses stays the default."""
	for doctype, field in TEMPLATE_SIDES:
		mapped = frappe.get_all(
			"QuickBooks Tax Map", filters={"connection": connection.name}, pluck=field, distinct=True
		)
		for name in frappe.get_all(
			doctype, filters={"company": connection.company, "is_default": 1}, pluck="name"
		):
			if name not in mapped:
				frappe.db.set_value(doctype, name, "is_default", 0)


def tax_codes_loaded(connection):
	"""When the tax codes were last loaded: the marker field, or the last completed TaxCode run."""
	return connection.tax_codes_loaded_on or frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection.name, "step": "masters:TaxCode", "status": "Completed"},
		"ended_at",
		order_by="creation desc",
	)


def tax_map_rows(connection_name: str) -> list[dict]:
	return frappe.get_all(
		"QuickBooks Tax Map",
		filters={"connection": connection_name},
		fields=[
			"name",
			"qbo_tax_code_id",
			"qbo_tax_code_name",
			"rate_percent",
			"tax_type",
			"status",
			"sales_template",
			"purchase_template",
			"item_tax_template",
			"tax_account",
		],
		order_by="qbo_tax_code_name asc",
	)
