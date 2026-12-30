"""The transaction tax of an imported QBO record (D21, D35).

Each QBO tax line becomes an "Actual" row on the account that QBO posts the rate to, so ERPNext
keeps the QBO tax amount. The account of a rate comes from its Tax Map row (the app keeps it when
it builds the template), else from the template row with the rate's name, else from a template
with one row. A code with no mapping, or a rate with no account, holds the document in review.
"""

import frappe
from frappe import _

from quickbooks_integration.engine.mapper import ref_value
from quickbooks_integration.mappers.transactions.base import (
	TAX_NOT_MAPPED,
	ReviewNeeded,
	default_cost_center,
	money,
)

TEMPLATES = {
	"Sales": ("sales_template", "Sales Taxes and Charges Template"),
	"Purchase": ("purchase_template", "Purchase Taxes and Charges Template"),
}


def tax_map_of(ctx, code: str | None):
	return frappe.db.get_value(
		"QuickBooks Tax Map",
		{"connection": ctx.connection.name, "qbo_tax_code_id": code},
		["name", "status", "sales_template", "purchase_template", "qbo_rates", "qbo_tax_code_name"],
		as_dict=True,
	)


def rate_accounts(tax_map, side: str) -> dict:
	"""QBO rate id to ERPNext account, for the rates of one side."""
	field, doctype = TEMPLATES[side]
	rates = [r for r in frappe.parse_json((tax_map or {}).get("qbo_rates") or "[]") if r.get("side") == side]
	accounts = {r["id"]: r["account"] for r in rates if r.get("account")}
	template = tax_map and tax_map.get(field)
	if template and len(accounts) < len(rates):
		rows = frappe.get_all(
			"Sales Taxes and Charges" if side == "Sales" else "Purchase Taxes and Charges",
			filters={"parent": template, "parenttype": doctype},
			fields=["account_head", "description"],
		)
		for rate in rates:
			named = [row.account_head for row in rows if row.description == rate.get("name")]
			if rate["id"] not in accounts and (named or (len(rows) == 1 and len(rates) == 1)):
				accounts[rate["id"]] = (named or [rows[0].account_head])[0]
	return accounts


def rate_name(maps: list, rate_id: str | None) -> str:
	"""The name of a QBO tax rate from the Tax Map rows, so a summary does not show its raw id."""
	for tax_map in maps:
		for rate in frappe.parse_json((tax_map or {}).get("qbo_rates") or "[]"):
			if str(rate.get("id")) == str(rate_id) and rate.get("name"):
				return rate["name"]
	return rate_id or ""


def tax_lines(record: dict) -> list[dict]:
	return [
		line for line in (record.get("TxnTaxDetail") or {}).get("TaxLine") or [] if money(line.get("Amount"))
	]


def tax_rows(ctx, record: dict, side: str = "Sales") -> tuple[str | None, list[dict]]:
	"""(template, tax rows) of a QBO transaction tax. A US record has one code for the document; a
	GB, CA, AU, or Generic record has a code on each line (SPEC 7.6), so its codes come from its
	lines. Each code must be mapped (D21); the accounts of the rates come from those codes."""
	lines = tax_lines(record)
	if not lines:
		return None, []
	codes = record_codes(record)
	field = TEMPLATES[side][0]
	maps = []
	for code in codes:
		tax_map = tax_map_of(ctx, code)
		if not tax_map or tax_map.status != "Mapped":
			raise ReviewNeeded(
				TAX_NOT_MAPPED,
				_("The QuickBooks tax code {0} has no mapping, so map it in the Map taxes step.").format(
					(tax_map or {}).get("qbo_tax_code_name") or code
				),
				detail={"tax_code": code},
			)
		maps.append(tax_map)
	accounts = {}
	for tax_map in maps:
		accounts.update(rate_accounts(tax_map, side))
	templates = {m.get(field) for m in maps if m.get(field)}
	rows = []
	for line in lines:
		rate_id = ref_value((line.get("TaxLineDetail") or {}).get("TaxRateRef"))
		if not accounts.get(rate_id):
			raise ReviewNeeded(
				TAX_NOT_MAPPED,
				_(
					"The QuickBooks tax rate {0} has no account in its template, so add a row for it to the template, then try again."
				).format(rate_name(maps, rate_id)),
			)
		rows.append(
			{
				"charge_type": "Actual",
				"account_head": accounts[rate_id],
				"description": (line.get("TaxLineDetail") or {}).get("TaxRateRef", {}).get("name")
				or accounts[rate_id],
				"tax_amount": money(line.get("Amount")),
				"cost_center": default_cost_center(ctx),
			}
		)
	template = templates.pop() if len(templates) == 1 else None
	# ERPNext refuses a document that names a disabled template (OI-20 disables them with TaxJar on).
	# The rows hold the QBO tax, so the document needs no template.
	if template and frappe.db.get_value(TEMPLATES[side][1], template, "disabled"):
		template = None
	return template, rows


def record_codes(record: dict) -> list[str]:
	"""The tax codes of a record: its document code (US), else the code of each line."""
	code = ref_value((record.get("TxnTaxDetail") or {}).get("TxnTaxCodeRef"))
	if code:
		return [code]
	found = []
	lines = []
	for line in record.get("Line") or []:
		lines.append(line)
		# A bundle line holds its lines in GroupLineDetail (round 2 of phase 8).
		lines += (line.get("GroupLineDetail") or {}).get("Line") or []
	for line in lines:
		detail = line.get(line.get("DetailType") or "") or {}
		value = ref_value(detail.get("TaxCodeRef"))
		if value and value not in ("TAX", "NON") and value not in found:
			found.append(value)
	return found


def review_tax(ctx, record: dict, side: str = "Sales") -> list[tuple[str, float]]:
	"""(account, amount) of each tax line for a review item, also when the code is not mapped."""
	accounts = {}
	for code in record_codes(record):
		tax_map = tax_map_of(ctx, code)
		if tax_map:
			accounts.update(rate_accounts(tax_map, side))
	result = []
	for line in tax_lines(record):
		account = accounts.get(ref_value((line.get("TaxLineDetail") or {}).get("TaxRateRef")))
		if account:
			result.append((account, money(line.get("Amount"))))
	return result
