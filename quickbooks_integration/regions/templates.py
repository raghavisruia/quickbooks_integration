"""Tax templates from a QBO tax code (SPEC 7.6, D35).

A region module that builds templates (US, GB, CA, AU) builds a sales template (and a purchase
template when the code has purchase rates) with one row for each rate: a CA code with two rates
gets two rows. A code with no rate (zero-rated or exempt) is mapped with no template, because it
posts no tax. The Generic module builds nothing: the user maps each code in the Mapping step.
"""

import frappe
from frappe.utils import flt

from quickbooks_integration.engine.mapper import mark_inbound, ref_value

SIDES = (
	("SalesTaxRateList", "Sales Taxes and Charges Template", "sales_template"),
	("PurchaseTaxRateList", "Purchase Taxes and Charges Template", "purchase_template"),
)


def build_templates(ctx, tax_map, code: dict) -> bool:
	"""Build the templates and mark the row Mapped. Return False when the module cannot map it."""
	from quickbooks_integration.mappers.masters.tax import rate_account
	from quickbooks_integration.regions.base import region_of

	if not region_of(ctx.connection).builds_templates:
		return False
	rates = {r["Id"]: r for r in ctx.data.get("TaxRate", [])}
	built, accounts = {}, {}
	for key, doctype, field in SIDES:
		details = (code.get(key) or {}).get("TaxRateDetail") or []
		if not details:
			continue
		rows = []
		for detail in details:
			rate_id = ref_value(detail.get("TaxRateRef"))
			account = rate_account(ctx, rate_id)
			if not account:
				return False
			accounts[rate_id] = account
			rate = rates.get(rate_id, {})
			rows.append(
				{
					"charge_type": "On Net Total",
					"account_head": account,
					"rate": flt(rate.get("RateValue")),
					"description": rate.get("Name") or account,
				}
			)
		built[field] = template(ctx, doctype, code["Name"], rows, other_titles(code, tax_map))
	has_rates = any((code.get(key) or {}).get("TaxRateDetail") for key, _doctype, _field in SIDES)
	if not built and has_rates:
		return False
	tax_map.update(built)
	# The account of each rate, so an imported tax line posts where QBO posts it (phase 5).
	stored = frappe.parse_json(tax_map.qbo_rates or "[]")
	for rate in stored:
		rate["account"] = accounts.get(rate["id"], rate.get("account"))
	tax_map.qbo_rates = frappe.as_json(stored)
	tax_map.status = "Mapped"
	tax_map.flags.qbo_tax_sync = True
	tax_map.save(ignore_permissions=True)
	return True


def other_titles(code: dict, tax_map) -> list[str]:
	"""The titles for a code whose name another template has (OI-17): the name with the total rate,
	then the name with the QuickBooks code ID (two codes can share a name and a rate)."""
	return [f"{code['Name']} {flt(tax_map.rate_percent):g}%", f"{code['Name']} {code['Id']}"]


def template(ctx, doctype: str, title: str, rows: list[dict], others: list[str] | None = None) -> str:
	"""A template with this title and the same rows is reused. A template with other rows (a
	user's own, or a changed QBO rate) is not changed: the code gets a new template, named with its
	rate or its code ID (never "(QuickBooks)", OI-17)."""
	from quickbooks_integration.engine.mapper import child_tables_differ, free_name
	from quickbooks_integration.integrations import taxjar

	# With TaxJar on, a QuickBooks sales template on a new document adds its rows next to the TaxJar
	# row, and TaxJar taxes them as a charge: the tax counts twice (OI-20). Imported documents keep
	# their rows, and a link to a disabled template stays valid.
	off = doctype == "Sales Taxes and Charges Template" and taxjar.calculates(ctx.company)
	for name in frappe.get_all(
		doctype, filters={"company": ctx.company, "title": ("like", f"{title}%")}, pluck="name"
	):
		doc = frappe.get_doc(doctype, name)
		if doc.title.startswith(title) and not child_tables_differ(doc, {"taxes": rows}):
			# ERPNext refuses a disabled default template.
			if off and not doc.disabled and not doc.is_default:
				doc.db_set("disabled", 1)
			return name
	taken = lambda t: frappe.db.exists(doctype, {"company": ctx.company, "title": t})  # noqa: E731
	title = next((t for t in [title, *(others or [])] if not taken(t)), None) or free_name(
		doctype, "title", title, title, {"company": ctx.company}
	)
	doc = frappe.get_doc(
		{"doctype": doctype, "title": title, "company": ctx.company, "taxes": rows, "disabled": int(off)}
	)
	mark_inbound(doc)
	doc.insert()
	return doc.name
