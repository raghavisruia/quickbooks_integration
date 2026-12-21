"""The tax code cards of "Successfully Imported" on the Taxes step (design of 20 Dec 2026): each
code with the parts of its rate, its template and its use, grouped by state."""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.setup.tax_issues import rate_kind, state_label


def usage(rows: list[dict]) -> dict:
	templates = [r.sales_template for r in rows if r.sales_template]
	if not templates:
		return {}
	counts = frappe.get_all(
		"Sales Invoice",
		filters={"taxes_and_charges": ("in", templates), "docstatus": 1},
		fields=["taxes_and_charges", {"COUNT": "*", "as": "n"}],
		group_by="taxes_and_charges",
	)
	return {c.taxes_and_charges: c.n for c in counts}


def code_card(row, used: dict) -> dict:
	template = row.sales_template or row.purchase_template
	n = used.get(row.sales_template, 0)
	rows_text = (
		_("No tax row")
		if not row.sales_rates
		else _("1 tax row")
		if len(row.sales_rates) == 1
		else _("{0} tax rows").format(len(row.sales_rates))
	)
	used_text = (
		_("Not used yet")
		if not n
		else _("Used on 1 invoice")
		if n == 1
		else _("Used on {0} invoices").format(n)
	)
	return {
		"tax_map": row.name,
		"name": row.qbo_tax_code_name or row.qbo_tax_code_id,
		"rate": flt(row.rate_percent),
		"status": row.status,
		"tax_type": row.tax_type,
		"sales_template": row.sales_template,
		"purchase_template": row.purchase_template,
		"template": template,
		"parts": [
			{"label": r.get("name"), "kind": rate_kind(r.get("name")), "pct": flt(r.get("rate"))}
			for r in row.sales_rates
			if flt(r.get("rate"))
		],
		"line": f"{rows_text} · {used_text}" if template else _("No template yet"),
	}


def state_groups(rows: list[dict], open_keys: set) -> list[dict]:
	used = usage(rows)
	groups: dict[str, dict] = {}
	for row in rows:
		label = state_label(row.sales_rates, row.qbo_tax_code_name) if row.rates else _("No Tax")
		group = groups.setdefault(label, {"label": label, "cards": [], "open": 0})
		group["cards"].append(code_card(row, used))
		if row.name in open_keys:
			group["open"] += 1
	for group in groups.values():
		# No "Ready" on a state (owner, 21 Dec 2026): only a state with codes to review says so.
		group["aside"] = (
			""
			if not group["open"]
			else _("1 to review")
			if group["open"] == 1
			else _("{0} to review").format(group["open"])
		)
	return sorted(groups.values(), key=lambda g: (g["label"] == _("No Tax"), g["label"]))
