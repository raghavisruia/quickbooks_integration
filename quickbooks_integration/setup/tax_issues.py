"""What the Taxes step shows (design of 20 Dec 2026, OI-17 and OI-18).

- Review: the items that need a choice. Repeated Names (two codes with one name),
  Agency Accounts (an agency whose rates do not post to its QuickBooks payable account), Older Tax
  Accounts (QuickBooks tax accounts that no code uses). Each item keeps the user's choice.
- Successfully Imported: each code with the parts of its rate and its template, grouped by state.

Every rule reads the shape of the data: the suffix of a rate name gives its kind (State, County,
City, District), the state rate names the group. No rule knows one client's data.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from quickbooks_integration.engine import record_map
from quickbooks_integration.setup.tax_agencies import (
	account_choices,
	account_label,
	agency_items,
	rate_account_of,
)

KINDS = (("State", "state"), ("County", "county"), ("City", "city"), ("District", "district"))
TEMPLATE_FIELDS = (
	("sales_template", "Sales Taxes and Charges Template"),
	("purchase_template", "Purchase Taxes and Charges Template"),
)


def rate_kind(name: str | None) -> str:
	"""The kind of a rate from the last word of its QuickBooks name. Any other name is a district:
	QuickBooks names a special district or a transit tax in many ways."""
	last = (name or "").strip().split(" ")[-1].lower()
	return next((kind for word, kind in KINDS if word.lower() == last), "district")


def state_label(rates: list[dict], code_name: str) -> str:
	"""The state of a code: its state rate without the word "State", else the code name up to "-"."""
	state = next((r["name"] for r in rates if rate_kind(r.get("name")) == "state"), None)
	if state:
		return state.rsplit(" ", 1)[0]
	return (code_name or "").split("-")[0].strip() or _("Other")


def map_rows(connection) -> list[dict]:
	rows = frappe.get_all(
		"QuickBooks Tax Map",
		filters={"connection": connection.name},
		fields=[
			"name",
			"qbo_tax_code_id",
			"qbo_tax_code_name",
			"rate_percent",
			"tax_type",
			"status",
			"qbo_rates",
			"sales_template",
			"purchase_template",
		],
		order_by="qbo_tax_code_name asc, qbo_tax_code_id asc",
	)
	for row in rows:
		row.rates = json.loads(row.qbo_rates or "[]")
		row.sales_rates = [r for r in row.rates if r.get("side") != "Purchase"] or row.rates
	return rows


def decisions(connection) -> dict:
	return {
		d.issue_key: d
		for d in frappe.get_all(
			"QuickBooks Tax Decision",
			filters={"connection": connection.name},
			fields=["name", "issue_key", "issue_type", "choice", "done_title", "done_text", "value"],
		)
	}


def done_of(decision) -> dict | None:
	return (
		{"choice": decision.choice, "title": decision.done_title, "text": decision.done_text}
		if decision
		else None
	)


def template_title(name: str | None) -> str | None:
	"""The title the user knows a template by (its name carries the company abbreviation)."""
	if not name:
		return None
	for _field, doctype in TEMPLATE_FIELDS:
		title = frappe.db.get_value(doctype, name, "title")
		if title:
			return title
	return name


def pct(value) -> str:
	return f"{flt(value, 4):g}%"


# ------------------------------------------------------------ Repeated Names


def repeated_names(rows: list[dict], made: dict) -> list[dict]:
	by_name: dict[str, list] = {}
	for row in rows:
		if row.status != "Ignored" and row.qbo_tax_code_name:
			by_name.setdefault(row.qbo_tax_code_name, []).append(row)
	items = []
	for name, codes in by_name.items():
		if len(codes) < 2:
			continue
		same_rate = len({flt(c.rate_percent, 4) for c in codes}) == 1
		items.append(
			{
				"key": f"name:{name}",
				"name": name,
				"same_rate": same_rate,
				"codes": [
					{
						"tax_map": c.name,
						"code_id": c.qbo_tax_code_id,
						"rate": pct(c.rate_percent),
						"parts": ", ".join(f"{r.get('name')} {pct(r.get('rate'))}" for r in c.sales_rates),
						"template": template_title(c.sales_template or c.purchase_template),
						"suggested": f"{name} {c.qbo_tax_code_id}"
						if same_rate
						else f"{name} {pct(c.rate_percent)}",
					}
					for c in codes
				],
				"done": done_of(made.get(f"name:{name}")),
			}
		)
	return items


# ------------------------------------------------------------ Older Tax Accounts


def older_accounts(connection, rows: list[dict]) -> list[dict]:
	"""QuickBooks tax accounts that no code posts to now. Older documents can still post to them."""
	used = {r.get("account") for row in rows for r in row.rates} | {
		r.get("agency_account") for row in rows for r in row.rates
	}
	mapped = frappe.get_all(
		"QuickBooks Record Map",
		filters={"connection": connection.name, "qbo_entity": "Account", "document_type": "Account"},
		pluck="document_name",
	)
	accounts = frappe.get_all(
		"Account",
		filters={
			"name": ("in", mapped or [""]),
			"account_type": "Tax",
			"is_group": 0,
			"company": connection.company,
		},
		fields=["name", "account_name", "account_number", "freeze_account"],
		order_by="account_number asc, account_name asc",
	)
	out = []
	for account in accounts:
		if account.name in used:
			continue
		entries = frappe.db.count("GL Entry", {"account": account.name, "is_cancelled": 0})
		label = (
			f"{account.account_number} {account.account_name}"
			if account.account_number
			else account.account_name
		)
		out.append(
			{
				"account": account.name,
				"label": label,
				"entries": cint(entries),
				"closed": account.freeze_account == "Yes",
			}
		)
	return out


# ------------------------------------------------------------ the view


def tax_review(connection) -> dict:
	"""Everything the Taxes step shows."""
	from quickbooks_integration.setup.tax_cards import code_card, state_groups

	rows = map_rows(connection)
	made = decisions(connection)
	repeated = repeated_names(rows, made)
	agencies = agency_items(connection, rows, made)
	older = older_accounts(connection, rows) if connection.company else []
	older_item = {"key": "older", "accounts": older, "done": done_of(made.get("older"))} if older else None
	open_codes = {c["tax_map"] for item in repeated if not item["done"] for c in item["codes"]}
	# A code that waits for an agency account is part of that agency's item, not a second item.
	waiting = {r.name for r in rows for rate in r.rates if rate.get("agency_id") and not rate.get("account")}
	unmapped = [code_card(r, {}) for r in rows if r.status == "Needs Mapping" and r.name not in waiting]
	pending = sum(1 for i in repeated + agencies if not i["done"]) + (
		1 if older_item and not older_item["done"] else 0
	)
	states = {state_label(r.sales_rates, r.qbo_tax_code_name) for r in rows if r.rates}
	# The codes that an open card holds. No Action shows and counts only the other codes, so the two
	# views never show one code twice (owner, 21 Dec 2026).
	held = (
		open_codes
		| {c for item in agencies if not item["done"] for c in item["code_names"]}
		| {r.name for r in rows if r.status == "Needs Mapping"}
	)
	no_action = [r for r in rows if r.name not in held]
	return {
		"repeated": repeated,
		"agencies": agencies,
		"older": older_item,
		"unmapped": unmapped,
		"checks": other_checks(rows, repeated, agencies),
		"groups": state_groups(no_action, open_codes),
		"counts": {
			"codes": len(rows),
			"states": len(states),
			"no_tax": sum(1 for r in rows if not r.rates or not flt(r.rate_percent)),
			"imported": sum(
				1 for r in rows if r.status == "Mapped" and (r.sales_template or r.purchase_template)
			),
			"pending": pending + len(unmapped),
			"no_action": len(no_action),
		},
		"account_choices": account_choices(connection.company) if connection.company and agencies else [],
		# ERPNext adds " - <abbr>" to a template name: the rename cards show it after the input.
		"abbr": frappe.get_cached_value("Company", connection.company, "abbr") if connection.company else "",
	}


def other_checks(rows: list[dict], repeated: list, agencies: list) -> list[str]:
	"""The checks that found nothing to fix, in plain words."""
	checks = []
	if all(r.status != "Needs Mapping" for r in rows):
		checks.append(_("Each tax code has an ERPNext template."))
	if all(r.purchase_template for r in rows if r.tax_type in ("Purchase", "Both") and r.status == "Mapped"):
		checks.append(_("Each code that has purchase rates has a purchase template."))
	if not repeated:
		checks.append(_("Each tax code has a name of its own."))
	if not agencies:
		checks.append(_("Each tax posts to the payable account of its agency, as in QuickBooks."))
	return checks
