"""The Agency Accounts item of the Taxes step (design of 20 Dec 2026, OI-18): an agency whose rates
do not post to its QuickBooks payable account, and the accounts the user can pick instead."""

import frappe

from quickbooks_integration.engine import record_map


def done_of(decision) -> dict | None:
	return (
		{"choice": decision.choice, "title": decision.done_title, "text": decision.done_text}
		if decision
		else None
	)


def agency_items(connection, rows: list[dict], made: dict) -> list[dict]:
	"""An agency is an item when one of its rates has no account, or posts to an account that
	ERPNext made for the rate, while QuickBooks posts the agency to one payable account."""
	agencies: dict[str, dict] = {}
	for row in rows:
		for rate in row.rates:
			agency_id = rate.get("agency_id")
			if not agency_id:
				continue
			item = agencies.setdefault(
				agency_id, {"agency": rate.get("agency") or agency_id, "rates": {}, "codes": set()}
			)
			item["rates"][rate["id"]] = rate
			item["codes"].add(row.name)
	items = []
	for agency_id, item in agencies.items():
		key = f"agency:{agency_id}"
		rate_accounts = {rid: rate_account_of(connection, rid) for rid in item["rates"]}
		missing = [r for rid, r in item["rates"].items() if not r.get("account")]
		separate = sorted({a for a in rate_accounts.values() if a})
		if not (missing or separate) and key not in made:
			continue
		suggested = next(
			(r.get("agency_account") for r in item["rates"].values() if r.get("agency_account")), None
		)
		items.append(
			{
				"key": key,
				"agency": item["agency"],
				"rates": [r.get("name") for r in item["rates"].values()],
				"codes": len(item["codes"]),
				# The tax codes of this agency: while the item waits, they are not in No Action.
				"code_names": sorted(item["codes"]),
				"current": separate,
				"current_label": ", ".join(account_label(a) for a in separate),
				"waiting": len(missing),
				"suggested": suggested,
				"suggested_label": account_label(suggested) if suggested else None,
				# Where the rates post now (after a choice: the chosen account).
				"now_label": account_label(
					next((r.get("account") for r in item["rates"].values() if r.get("account")), None)
				),
				"done": done_of(made.get(key)),
			}
		)
	return items


def rate_account_of(connection, rate_id: str) -> str | None:
	"""The account that an earlier run made for the rate itself, if any."""
	row = record_map.find(connection.name, "TaxRate", rate_id)
	return row.document_name if row and row.status != "Failed" and row.document_name else None


def account_label(name: str | None) -> str:
	"""An account as the user knows it: its number and name, without the company abbreviation."""
	if not name:
		return ""
	values = frappe.db.get_value("Account", name, ["account_name", "account_number"], as_dict=True)
	if not values:
		return name
	return f"{values.account_number} {values.account_name}" if values.account_number else values.account_name


def account_choices(company: str) -> list[dict]:
	"""The liability accounts a tax can post to: the tax accounts and the QuickBooks payable ones."""
	return [
		{
			"value": a.name,
			"label": f"{a.account_number} {a.account_name}" if a.account_number else a.account_name,
		}
		for a in frappe.get_all(
			"Account",
			filters={
				"company": company,
				"root_type": "Liability",
				"is_group": 0,
				"disabled": 0,
				"account_type": ("in", ("Tax", "")),
			},
			fields=["name", "account_name", "account_number"],
			order_by="account_name asc",
		)
	]
