"""Tax templates from a QBO tax code (SPEC 7.6, D35).

The US module builds a sales template (and a purchase template when the code has purchase
rates) with one row for each rate. The other regions come in phase 8, so their codes stay
"Needs Mapping" and the user maps them in the Mapping step.
"""

import frappe
from frappe.utils import flt

from quickbooks_migrate_sync.engine.mapper import mark_inbound, ref_value

SIDES = (
	("SalesTaxRateList", "Sales Taxes and Charges Template", "sales_template"),
	("PurchaseTaxRateList", "Purchase Taxes and Charges Template", "purchase_template"),
)
TEMPLATE_REGIONS = ("US",)


def build_templates(ctx, tax_map, code: dict) -> bool:
	"""Build the templates and mark the row Mapped. Return False when the module cannot map it."""
	from quickbooks_migrate_sync.mappers.masters.tax import rate_account

	if ctx.connection.region_module not in TEMPLATE_REGIONS:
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
		built[field] = template(ctx, doctype, code["Name"], rows)
	if not built:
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


def template(ctx, doctype: str, title: str, rows: list[dict]) -> str:
	"""A template with this title and the same rows is reused. A template with other rows (a
	user's own, or a changed QBO rate) is not changed: the code gets a new template."""
	from quickbooks_migrate_sync.engine.mapper import child_tables_differ, free_name

	for name in frappe.get_all(
		doctype, filters={"company": ctx.company, "title": ("like", f"{title}%")}, pluck="name"
	):
		doc = frappe.get_doc(doctype, name)
		if doc.title.startswith(title) and not child_tables_differ(doc, {"taxes": rows}):
			return name
	title = free_name(doctype, "title", title, title, {"company": ctx.company})
	doc = frappe.get_doc({"doctype": doctype, "title": title, "company": ctx.company, "taxes": rows})
	mark_inbound(doc)
	doc.insert()
	return doc.name
