"""QBO Customer to ERPNext Customer, or Project for IsProject (SPEC 6.1, P3-S02, P3-S04)."""

import frappe

from quickbooks_integration.engine.mapper import (
	UNCHANGED,
	Outcome,
	active,
	held_elsewhere,
	ref_value,
	shared_by_name,
	upsert,
)
from quickbooks_integration.mappers.masters.party_links import sync_addresses, sync_contact


def sort_records(records: list[dict]) -> list[dict]:
	"""A parent comes before its sub-customers, and projects come last."""
	return sorted(records, key=lambda r: (bool(r.get("IsProject")), int(r.get("Level") or 0)))


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	if record.get("IsProject"):
		return project(ctx, record)
	values = {
		"customer_name": record["DisplayName"],
		"payment_terms": ctx.require("Term", record.get("SalesTermRef")),
		"qbo_parent_customer": ctx.require("Customer", record.get("ParentRef")),
		"disabled": 0 if active(record) else 1,
		**party_extras(record),
	}
	if record.get("CustomerTypeRef"):
		values["customer_group"] = ctx.require("CustomerType", record.get("CustomerTypeRef"))
	if ref_value(record.get("CurrencyRef")):
		values["default_currency"] = ref_value(record.get("CurrencyRef"))
	# ERPNext-only fields and defaults: never over a value that a user set (F31).
	fill_only = {
		"customer_type": "Company" if record.get("CompanyName") else "Individual",
		"customer_group": default_group(ctx),
		"territory": default_territory(),
		"default_currency": ctx.currency,
	}
	# A shared customer (D3) must use the currency of the record: ERPNext keeps one party
	# account currency for each company, and two realms of two regions differ (phase 8).
	name = ctx.lookup("Customer", record["Id"]) or shared_by_name(
		ctx,
		"Customer",
		"customer_name",
		record["DisplayName"],
		{"default_currency": values.get("default_currency") or ctx.currency},
	)
	if held_elsewhere(ctx, "Customer", name):
		# A shared party (D3) keeps what the first realm gave it.
		return Outcome(UNCHANGED, "Customer", name)
	outcome = upsert("Customer", name, values, fill_only=fill_only)
	sync_addresses(ctx, record, "Customer", outcome.name)
	sync_contact(ctx, record, "Customer", outcome.name)
	return outcome


def party_extras(record: dict) -> dict:
	"""QBO fields that were lost before: the website and the notes (18 December 2026 audit)."""
	extras = {}
	if web := (record.get("WebAddr") or {}).get("URI"):
		extras["website"] = web[:140]
	if notes := record.get("Notes"):
		extras["customer_details"] = notes
	# ERPNext's US regional field (also used by TaxJar). QBO sends Taxable for US companies.
	if "Taxable" in record and frappe.get_meta("Customer").has_field("exempt_from_sales_tax"):
		extras["exempt_from_sales_tax"] = 0 if record.get("Taxable") else 1
	return extras


def project(ctx, record: dict) -> Outcome:
	values = {
		"project_name": record["DisplayName"],
		"company": ctx.company,
		"customer": ctx.require("Customer", record.get("ParentRef")),
		"status": "Open" if active(record) else "Cancelled",
	}
	return upsert("Project", ctx.lookup("Customer", record["Id"]), values)


def default_group(ctx) -> str:
	return ctx.connection.default_customer_group or frappe.db.get_value(
		"Customer Group", {"is_group": 0}, order_by="lft asc"
	)


def default_territory() -> str:
	return frappe.db.get_value(
		"Territory", {"is_group": 1, "parent_territory": ("is", "not set")}
	) or frappe.db.get_value("Territory", {})
