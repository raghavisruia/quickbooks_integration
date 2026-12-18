"""QBO Vendor and TaxAgency to ERPNext Supplier (SPEC 6.1, P3-S02, P3-S03)."""

import frappe
from frappe import _

from quickbooks_integration.engine.mapper import (
	UNCHANGED,
	Outcome,
	active,
	free_name,
	held_elsewhere,
	ref_value,
	shared_by_name,
	upsert,
)
from quickbooks_integration.mappers.masters.party_links import masked, sync_addresses, sync_contact


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	values = supplier_values(ctx, record)
	tax_id = record.get("TaxIdentifier")
	if tax_id and not masked(tax_id):
		values["tax_id"] = tax_id
	name = ctx.lookup("Vendor", record["Id"])
	if name:
		# Keep the name that the first run gave.
		values["supplier_name"] = frappe.db.get_value("Supplier", name, "supplier_name")
	else:
		# A shared supplier (D3) must use the currency of the record: ERPNext keeps one party account
		# currency for each company, and two realms of two regions differ (phase 8).
		name = shared_by_name(
			ctx,
			"Supplier",
			"supplier_name",
			record["DisplayName"],
			{"default_currency": values.get("default_currency") or ctx.currency},
		)
		if not name and frappe.db.exists("Supplier", {"supplier_name": record["DisplayName"]}):
			# Another record holds that supplier, for example the tax agency of the same name.
			# Supplier names are document names here, so this vendor gets its own name.
			values["supplier_name"] = free_name(
				"Supplier", "supplier_name", _("{0} (Vendor)").format(record["DisplayName"]), record["Id"]
			)
	if held_elsewhere(ctx, "Supplier", name):
		# A shared party (D3) keeps what the first realm gave it.
		return Outcome(UNCHANGED, "Supplier", name)
	outcome = upsert("Supplier", name, values, fill_only=supplier_fill(ctx, record))
	sync_addresses(ctx, record, "Supplier", outcome.name)
	sync_contact(ctx, record, "Supplier", outcome.name)
	return outcome


def inbound_tax_agency(ctx, record: dict, records: list[dict]) -> Outcome:
	"""A tax agency is the supplier that receives the tax."""
	values = supplier_values(ctx, record)
	name = ctx.lookup("TaxAgency", record["Id"]) or shared_by_name(
		ctx, "Supplier", "supplier_name", record["DisplayName"]
	)
	if not name:
		values["supplier_name"] = free_name("Supplier", "supplier_name", record["DisplayName"], record["Id"])
	return upsert("Supplier", name, values, fill_only=supplier_fill(ctx, record))


def supplier_values(ctx, record: dict) -> dict:
	values = {
		"supplier_name": record["DisplayName"],
		"payment_terms": ctx.require("Term", record.get("TermRef")),
		"disabled": 0 if active(record) else 1,
		**supplier_extras(record),
	}
	if ref_value(record.get("CurrencyRef")):
		values["default_currency"] = ref_value(record.get("CurrencyRef"))
	return values


def supplier_fill(ctx, record: dict) -> dict:
	"""ERPNext-only fields and defaults: never over a value that a user set (F31)."""
	return {
		"supplier_type": "Company"
		if record.get("CompanyName") or not record.get("GivenName")
		else "Individual",
		"supplier_group": ctx.connection.default_supplier_group
		or frappe.db.get_value("Supplier Group", {"is_group": 0}, order_by="lft asc"),
		"default_currency": ctx.currency,
	}


# QBO vendor fields that USA Compliance can hold, when it is installed (18 December 2026 audit).
USA_COMPLIANCE_FIELDS = {
	"us_report_1099": lambda r: 1 if r.get("Vendor1099") else 0,
	# ERPNext's US regional field.
	"irs_1099": lambda r: 1 if r.get("Vendor1099") else 0,
	"us_legal_name": lambda r: r.get("PrintOnCheckName"),
	"us_business_name": lambda r: r.get("CompanyName"),
}


def supplier_extras(record: dict) -> dict:
	"""QBO fields that were lost before. A USA Compliance field is used only when it exists."""
	extras = {}
	if web := (record.get("WebAddr") or {}).get("URI"):
		extras["website"] = web[:140]
	if record.get("AcctNum"):
		extras["qbo_vendor_account_number"] = record["AcctNum"]
	meta = frappe.get_meta("Supplier")
	for field, value_of in USA_COMPLIANCE_FIELDS.items():
		if meta.has_field(field):
			value = value_of(record)
			if value not in (None, ""):
				extras[field] = value
	return {k: v for k, v in extras.items() if meta.has_field(k)}
