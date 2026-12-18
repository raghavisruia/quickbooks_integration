"""QBO Customer to ERPNext Customer, or Project for IsProject (SPEC 6.1, P3-S02, P3-S04)."""

import frappe

from quickbooks_integration.engine.mapper import (
	UNCHANGED,
	Outcome,
	active,
	held_elsewhere,
	mark_inbound,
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
		**party_extras(record, qbo_sales_tax(ctx)),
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
	apply_taxjar_exemption(outcome.name, taxjar_exemption(record, qbo_sales_tax(ctx)))
	return outcome


def qbo_sales_tax(ctx) -> bool:
	"""QBO's Taxable flag means something only when QBO's own sales tax is on. With it off, QBO
	reports every customer as not taxable (mock cycle, Mould, 55 of 55)."""
	from quickbooks_integration.setup.profile import enabled_features

	return bool(enabled_features(ctx.connection).get("sales_tax", True))


def party_extras(record: dict, sales_tax: bool = True) -> dict:
	"""QBO fields that were lost before: the website and the notes (18 December 2026 audit)."""
	extras = {}
	if web := (record.get("WebAddr") or {}).get("URI"):
		extras["website"] = web[:140]
	if notes := record.get("Notes"):
		extras["customer_details"] = notes
	# ERPNext's US regional field (also used by TaxJar). QBO sends Taxable for US companies.
	if sales_tax and "Taxable" in record and frappe.get_meta("Customer").has_field("exempt_from_sales_tax"):
		extras["exempt_from_sales_tax"] = 0 if record.get("Taxable") else 1
	# The resale number goes to the USA Compliance field, which holds the sales tax data of the
	# region (owner decision of 18 December 2026). Without that app the number stays in QBO.
	if (resale := record.get("ResaleNum")) and frappe.get_meta("Customer").has_field("us_resale_number"):
		extras["us_resale_number"] = resale[:140]
	return extras


def taxjar_exemption(record: dict, sales_tax: bool = True) -> dict:
	"""Interim (owner decision of 18 December 2026): TaxJar hides ERPNext's exempt_from_sales_tax
	and reads only its own exemption type, so a customer that QBO does not tax gets one: Wholesale
	with a resale number, else Other. Only when QBO's sales tax is on. This moves to USA Compliance
	when that app owns the sales tax exemptions."""
	if not sales_tax or "Taxable" not in record or record.get("Taxable"):
		return {}
	if not frappe.get_meta("Customer").has_field("taxjar_exemption_type"):
		return {}
	return {"taxjar_exemption_type": "Wholesale" if record.get("ResaleNum") else "Other"}


def taxjar_regions() -> list[tuple]:
	"""Every region of TaxJar's exemption dialog ("Select all"). A customer that QBO does not tax
	is exempt everywhere, as TaxJar's own upgrade patch maps ERPNext's exempt checkbox."""
	from taxjar_integration.taxjar_integration.taxjar_integration import CA_PROVINCE_NAMES, US_STATE_NAMES

	return [("US", code) for code in US_STATE_NAMES] + [("CA", code) for code in CA_PROVINCE_NAMES]


def apply_taxjar_exemption(customer: str, exemption: dict) -> None:
	"""Set the TaxJar exemption with every region, after the customer is saved, and only when the
	customer has no exemption type yet: a type that a user set stays."""
	if not exemption or frappe.db.get_value("Customer", customer, "taxjar_exemption_type"):
		return
	doc = frappe.get_doc("Customer", customer)
	doc.taxjar_exemption_type = exemption["taxjar_exemption_type"]
	doc.set("taxjar_exempt_regions", [{"country": c, "state": s} for c, s in taxjar_regions()])
	mark_inbound(doc)
	doc.save(ignore_permissions=True)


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
