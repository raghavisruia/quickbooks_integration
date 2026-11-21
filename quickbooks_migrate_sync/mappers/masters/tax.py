"""QBO TaxRate and TaxCode (SPEC 6.1, D35, P3-S07).

A tax rate becomes a tax account. A tax code becomes a Tax Map row. The region module builds
the tax templates. A code that the module cannot map stays "Needs Mapping" for the Mapping step.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_migrate_sync.engine.mapper import (
	UNCHANGED,
	Outcome,
	active,
	free_name,
	ref_value,
	shared_by_name,
	upsert,
)
from quickbooks_migrate_sync.regions.templates import build_templates
from quickbooks_migrate_sync.setup.taxes import upsert_tax_map

PAYABLE_SUB_TYPES = ("GlobalTaxPayable", "SalesTaxPayable")


def inbound_tax_rate(ctx, record: dict, records: list[dict]) -> Outcome:
	"""A rate posts to the QBO tax payable account of its agency, so R2 compares one account.

	Several rates share that account, and the Account row of the record map holds it, so the
	rate's own row keeps no document. Only a realm with no payable account gets a rate account.
	"""
	payable = payable_account(ctx, record)
	if payable:
		return Outcome(UNCHANGED, reason=_("Posts to {0}.").format(payable))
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
	"""The ERPNext account that a QBO tax rate posts to."""
	rate = next((r for r in ctx.data.get("TaxRate", []) if r["Id"] == rate_id), None)
	return (payable_account(ctx, rate, wait=False) if rate else None) or ctx.lookup("TaxRate", rate_id)


def payable_account(ctx, rate: dict, wait: bool = True) -> str | None:
	"""The mapped QBO payable account named after the rate's agency, else the realm's only one."""
	accounts = [a for a in ctx.data.get("Account", []) if a.get("AccountSubType") in PAYABLE_SUB_TYPES]
	agency_id = ref_value(rate.get("AgencyRef"))
	agency = next((a for a in ctx.data.get("TaxAgency", []) if a["Id"] == agency_id), {})
	# QBO names the account "<agency> Payable" in English, whatever the site language.
	named = [
		a for a in accounts if agency.get("DisplayName") and a["Name"] == f"{agency['DisplayName']} Payable"
	]
	match = named or (accounts if len(accounts) == 1 else [])
	# A payable account that exists in QBO but is not mapped yet makes the rate wait for it.
	if not match:
		return None
	# The rate waits for a payable account that is not mapped yet. A template only looks it up,
	# so its code stays "Needs Mapping" until the account exists.
	return ctx.require("Account", match[0]["Id"]) if wait else ctx.lookup("Account", match[0]["Id"])


def inbound_tax_code(ctx, record: dict, records: list[dict]) -> Outcome:
	rates = {r["Id"]: r for r in ctx.data.get("TaxRate", [])}
	row = upsert_tax_map(ctx.connection.name, record, rates)
	doc = frappe.get_doc("QuickBooks Tax Map", row["name"])
	before = (doc.status, doc.sales_template, doc.purchase_template)
	if doc.status == "Needs Mapping":
		build_templates(ctx, doc, record)
	action = "unchanged" if (doc.status, doc.sales_template, doc.purchase_template) == before else "updated"
	return Outcome(action, "QuickBooks Tax Map", doc.name)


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
