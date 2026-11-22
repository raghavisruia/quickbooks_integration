"""QBO Vendor and TaxAgency to ERPNext Supplier (SPEC 6.1, P3-S02, P3-S03)."""

import frappe
from frappe import _

from quickbooks_migrate_sync.engine.mapper import (
	UNCHANGED,
	Outcome,
	active,
	free_name,
	held_elsewhere,
	ref_value,
	shared_by_name,
	upsert,
)
from quickbooks_migrate_sync.mappers.masters.party_links import masked, sync_addresses, sync_contact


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
			{"default_currency": values["default_currency"]},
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
	outcome = upsert("Supplier", name, values)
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
	return upsert("Supplier", name, values)


def supplier_values(ctx, record: dict) -> dict:
	return {
		"supplier_name": record["DisplayName"],
		"supplier_type": "Company"
		if record.get("CompanyName") or not record.get("GivenName")
		else "Individual",
		"supplier_group": ctx.connection.default_supplier_group
		or frappe.db.get_value("Supplier Group", {"is_group": 0}, order_by="lft asc"),
		"default_currency": ref_value(record.get("CurrencyRef")) or ctx.currency,
		"payment_terms": ctx.require("Term", record.get("TermRef")),
		"disabled": 0 if active(record) else 1,
	}
