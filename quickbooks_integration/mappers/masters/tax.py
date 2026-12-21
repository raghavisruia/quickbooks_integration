"""QBO TaxRate and TaxCode (SPEC 6.1, D35, P3-S07).

A tax rate becomes a tax account. A tax code becomes a Tax Map row. The region module builds
the tax templates. A code that the module cannot map stays "Needs Mapping" for the Mapping step.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.engine.mapper import (
	UNCHANGED,
	Outcome,
	active,
	free_name,
	ref_value,
	shared_by_name,
	upsert,
)
from quickbooks_integration.regions.templates import build_templates
from quickbooks_integration.setup.taxes import upsert_tax_map

PAYABLE_SUB_TYPES = ("GlobalTaxPayable", "SalesTaxPayable")


def inbound_tax_rate(ctx, record: dict, records: list[dict]) -> Outcome:
	"""A rate posts to the QBO tax payable account of its agency, so R2 compares one account.

	Several rates share that account, and the Account row of the record map holds it, so the
	rate's own row keeps no document. Only a realm with no payable account gets a rate account.
	A realm with payable accounts where no account is found for the agency gets no account here:
	the tax step asks the user (OI-18). A rate account that an earlier run made stays.
	"""
	payable = payable_account(ctx, record)
	if payable:
		return Outcome(UNCHANGED, reason=_("Posts to {0}.").format(payable))
	if payable_records(ctx) and not ctx.lookup("TaxRate", record["Id"]):
		return Outcome(
			UNCHANGED,
			reason=_("ERPNext did not find the payable account of its agency, so choose it on the Taxes step."),
		)
	values = {
		"account_name": record["Name"],
		"company": ctx.company,
		"parent_account": tax_group(ctx),
		"root_type": "Liability",
		"account_type": "Tax",
		"tax_rate": flt(record.get("RateValue")),
		"account_currency": ctx.currency,
		"disabled": 0 if active(record) else 1,
	}
	name = ctx.lookup("TaxRate", record["Id"]) or shared_by_name(
		ctx,
		"Account",
		"account_name",
		record["Name"],
		{"company": ctx.company, "account_type": "Tax", "is_group": 0},
	)
	if name:
		# A linked account keeps its name, also one that a first run made free.
		values["account_name"] = frappe.db.get_value("Account", name, "account_name")
	else:
		# Only a new account gets a free name.
		values["account_name"] = free_name(
			"Account", "account_name", record["Name"], record["Id"], {"company": ctx.company}
		)
	return upsert("Account", name, values)


def rate_account(ctx, rate_id: str) -> str | None:
	"""The ERPNext account that a QBO tax rate posts to. The user's choice on the Taxes step wins."""
	rate = next((r for r in ctx.data.get("TaxRate", []) if r["Id"] == rate_id), None)
	chosen = chosen_account(ctx, rate) if rate else None
	return (
		chosen or (payable_account(ctx, rate, wait=False) if rate else None) or ctx.lookup("TaxRate", rate_id)
	)


def chosen_account(ctx, rate: dict) -> str | None:
	"""The account the user chose for the rate's agency on the Taxes step (OI-18), if any."""
	agency_id = ref_value(rate.get("AgencyRef"))
	if not agency_id or not ctx.connection:
		return None
	value = frappe.db.get_value(
		"QuickBooks Tax Decision",
		{"connection": ctx.connection.name, "issue_key": f"agency:{agency_id}", "choice": "use"},
		"value",
	)
	account = frappe.parse_json(value or "{}").get("account") if value else None
	return account if account and frappe.db.exists("Account", account) else None


def payable_records(ctx) -> list[dict]:
	return [a for a in ctx.data.get("Account", []) if a.get("AccountSubType") in PAYABLE_SUB_TYPES]


def payable_account(ctx, rate: dict, wait: bool = True) -> str | None:
	"""The mapped QBO payable account of the rate's agency: named "<agency> Payable", else the one
	the ledger names (setup/tax_ledger.py), else the realm's only one."""
	accounts = payable_records(ctx)
	agency_id = ref_value(rate.get("AgencyRef"))
	agency = next((a for a in ctx.data.get("TaxAgency", []) if a["Id"] == agency_id), {})
	# QBO names the account "<agency> Payable" in English, whatever the site language.
	named = [
		a for a in accounts if agency.get("DisplayName") and a["Name"] == f"{agency['DisplayName']} Payable"
	]
	ledger_id = (ctx.data.get("LedgerTaxAccounts") or {}).get(rate.get("Id"))
	ledger = [a for a in accounts if a["Id"] == ledger_id]
	match = named or ledger or (accounts if len(accounts) == 1 else [])
	# A payable account that exists in QBO but is not mapped yet makes the rate wait for it.
	if not match:
		return None
	# The rate waits for a payable account that is not mapped yet. A template only looks it up,
	# so its code stays "Needs Mapping" until the account exists.
	return ctx.require("Account", match[0]["Id"]) if wait else ctx.lookup("Account", match[0]["Id"])


def inbound_tax_code(ctx, record: dict, records: list[dict]) -> Outcome:
	rates = {r["Id"]: r for r in ctx.data.get("TaxRate", [])}
	agencies = {a["Id"]: a for a in ctx.data.get("TaxAgency", [])}
	row = upsert_tax_map(ctx.connection.name, record, rates, agencies)
	doc = frappe.get_doc("QuickBooks Tax Map", row["name"])
	before = (doc.status, doc.sales_template, doc.purchase_template)
	if doc.status == "Needs Mapping":
		build_templates(ctx, doc, record)
	note_agency_accounts(ctx, doc, rates)
	action = "unchanged" if (doc.status, doc.sales_template, doc.purchase_template) == before else "updated"
	return Outcome(action, "QuickBooks Tax Map", doc.name)


def note_agency_accounts(ctx, doc, rates: dict) -> None:
	"""Keep on each rate the payable account of its agency, so the Taxes step can show an agency
	whose rates post elsewhere (OI-18). Only this field changes; the row keeps its status."""
	stored = frappe.parse_json(doc.qbo_rates or "[]")
	for rate in stored:
		record = rates.get(rate["id"])
		rate["agency_account"] = payable_account(ctx, record, wait=False) if record else None
	frappe.db.set_value(
		"QuickBooks Tax Map", doc.name, "qbo_rates", frappe.as_json(stored), update_modified=False
	)


def tax_group(ctx) -> str:
	"""The Duties and Taxes group of the chart, else the liability root."""
	return frappe.db.get_value(
		"Account", {"company": ctx.company, "account_type": "Tax", "is_group": 1}, order_by="lft asc"
	) or frappe.db.get_value(
		"Account",
		{
			"company": ctx.company,
			"root_type": "Liability",
			"is_group": 1,
			"parent_account": ("is", "not set"),
		},
	)
