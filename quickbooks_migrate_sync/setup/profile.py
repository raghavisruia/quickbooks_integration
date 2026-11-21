"""Read the QBO company profile into the connection (SPEC 7.5 step 1, P2-S02)."""

import json

import frappe
from frappe import _

from quickbooks_migrate_sync.api.query import query_one
from quickbooks_migrate_sync.regions import select_region_module

PROFILE_FIELDS = (
	"qbo_company_name",
	"country",
	"region_module",
	"product_level",
	"home_currency",
	"multi_currency_enabled",
	"enabled_features",
)


def read_company_profile(connection, client) -> dict:
	"""Read CompanyInfo and Preferences. Return the profile values and store them on the row."""
	info = client.get("CompanyInfo", connection.realm_id).get("CompanyInfo") or {}
	prefs = query_one(client, "Preferences") or {}
	values = build_profile(info, prefs, connection.region_module)
	check_linked_company_currency(connection, values.get("home_currency"))
	connection.db_set(values)
	return values


def check_linked_company_currency(connection, home_currency: str | None) -> None:
	"""A linked company must use the QuickBooks currency (P2-S04), also after a new profile read."""
	if not connection.company or not home_currency:
		return
	currency = frappe.db.get_value("Company", connection.company, "default_currency")
	if currency != home_currency:
		frappe.throw(
			_("{0} uses {1} and QuickBooks uses {2}, so select another company in the Company step.").format(
				connection.company, currency, home_currency
			),
			title=_("Currency Differs"),
		)


def build_profile(info: dict, prefs: dict, current_region: str | None = None) -> dict:
	"""Pure mapping from the two QBO records to the connection fields."""
	name_values = {n.get("Name"): n.get("Value") for n in info.get("NameValue") or []}
	currency = ((prefs.get("CurrencyPrefs") or {}).get("HomeCurrency") or {}).get("value")
	features = {
		"sales_tax": bool((prefs.get("TaxPrefs") or {}).get("UsingSalesTax")),
		"inventory": bool((prefs.get("ProductAndServicesPrefs") or {}).get("QuantityOnHand")),
		"item_categories": name_values.get("ItemCategoriesFeature") == "true",
		"payroll": name_values.get("PayrollFeature") == "true",
		"multi_currency": bool((prefs.get("CurrencyPrefs") or {}).get("MultiCurrencyEnabled")),
		"book_close_date": (prefs.get("AccountingInfoPrefs") or {}).get("BookCloseDate"),
		"class_tracking": bool((prefs.get("AccountingInfoPrefs") or {}).get("ClassTrackingPerTxnLine"))
		or bool((prefs.get("AccountingInfoPrefs") or {}).get("ClassTrackingPerTxn")),
		"department_tracking": bool((prefs.get("AccountingInfoPrefs") or {}).get("TrackDepartments")),
		"custom_fields": _custom_field_definitions(prefs),
		"fiscal_year_start_month": (prefs.get("AccountingInfoPrefs") or {}).get("FirstMonthOfFiscalYear"),
	}
	region = current_region if current_region == "Generic" else select_region_module(info.get("Country"))
	return {
		"qbo_company_name": info.get("CompanyName"),
		"country": info.get("Country"),
		"region_module": region,
		"product_level": name_values.get("OfferingSku"),
		"home_currency": ensure_currency(currency),
		"multi_currency_enabled": 1 if features["multi_currency"] else 0,
		"enabled_features": json.dumps(features, indent=1),
	}


def ensure_currency(code: str | None) -> str | None:
	"""Enable the currency, so a Link to it works."""
	if not code or not frappe.db.exists("Currency", code):
		return code
	if not frappe.db.get_value("Currency", code, "enabled"):
		frappe.db.set_value("Currency", code, "enabled", 1)
	return code


def _custom_field_definitions(prefs: dict) -> list[dict]:
	"""The legacy custom field switches and names from SalesFormsPrefs."""
	groups = (
		("sales", (prefs.get("SalesFormsPrefs") or {}).get("CustomField")),
		("purchase", (prefs.get("VendorAndPurchasesPrefs") or {}).get("POCustomField")),
	)
	definitions = []
	for side, fields in groups:
		for group in fields or []:
			for field in group.get("CustomField") or []:
				definitions.append(
					{
						"name": field.get("Name"),
						"type": field.get("Type"),
						"value": field.get("BooleanValue", field.get("StringValue")),
						"side": side,
					}
				)
	return definitions


def enabled_features(connection) -> dict:
	try:
		return json.loads(connection.enabled_features or "{}")
	except ValueError:
		return {}
