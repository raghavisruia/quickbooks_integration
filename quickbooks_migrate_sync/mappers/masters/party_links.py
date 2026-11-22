"""Addresses and contacts of a QBO party (SPEC 6.1, P3-S02). Each is linked to the ERPNext party."""

import frappe

from quickbooks_migrate_sync.engine.mapper import upsert

ADDRESS_TYPES = (("BillAddr", "Billing"), ("ShipAddr", "Shipping"))


def sync_addresses(ctx, record: dict, doctype: str, party: str) -> None:
	for key, address_type in ADDRESS_TYPES:
		addr = record.get(key)
		if not addr or not (addr.get("Line1") or addr.get("City")):
			continue
		values = {
			"address_title": record.get("DisplayName") or party,
			"address_type": address_type,
			"address_line1": addr.get("Line1") or addr.get("City"),
			"address_line2": " ".join(line for line in (addr.get("Line2"), addr.get("Line3")) if line)
			or None,
			"city": addr.get("City") or addr.get("Line1"),
			"state": addr.get("CountrySubDivisionCode"),
			"pincode": addr.get("PostalCode"),
			"country": country(ctx, addr.get("Country")),
		}
		name = linked(doctype, party, "Address", {"address_type": address_type})
		# An existing address keeps all its links. A new one links this party.
		tables = None if name else {"links": [{"link_doctype": doctype, "link_name": party}]}
		upsert("Address", name, values, tables)


def sync_contact(ctx, record: dict, doctype: str, party: str) -> None:
	email = (record.get("PrimaryEmailAddr") or {}).get("Address")
	if email and not frappe.utils.validate_email_address(email.strip()):
		# QBO keeps any text there (a "`" in the CA sandbox, phase 8); ERPNext refuses it.
		email = None
	phone = (record.get("PrimaryPhone") or {}).get("FreeFormNumber")
	mobile = (record.get("Mobile") or {}).get("FreeFormNumber")
	if not (email or phone or mobile):
		return
	values = {
		"first_name": record.get("GivenName") or record.get("DisplayName") or party,
		"last_name": record.get("FamilyName"),
		"is_primary_contact": 1,
	}
	name = linked(doctype, party, "Contact")
	tables = {
		"email_ids": [{"email_id": email, "is_primary": 1}] if email else [],
		"phone_nos": [{"phone": phone, "is_primary_phone": 1}] * bool(phone)
		+ [{"phone": mobile, "is_primary_mobile_no": 1}] * bool(mobile),
	}
	if not name:
		# An existing contact keeps all its links. A new one links this party.
		tables["links"] = [{"link_doctype": doctype, "link_name": party}]
	upsert("Contact", name, values, tables)


def linked(doctype: str, party: str, parenttype: str, filters: dict | None = None) -> str | None:
	"""The Address or Contact of this party that an earlier run made."""
	names = frappe.get_all(
		"Dynamic Link",
		filters={"link_doctype": doctype, "link_name": party, "parenttype": parenttype},
		pluck="parent",
	)
	if not names:
		return None
	matches = frappe.get_all(
		parenttype, filters={"name": ("in", names), **(filters or {})}, pluck="name", limit=1
	)
	return matches[0] if matches else None


def country(ctx, value: str | None) -> str:
	"""QBO sends a name or a code, often none. The company country is the fallback."""
	if value:
		name = frappe.db.exists("Country", value) or frappe.db.get_value("Country", {"code": value.lower()})
		if name:
			return name
	return frappe.db.get_value("Company", ctx.company, "country")


def masked(tax_id: str | None) -> bool:
	"""QBO masks every tax ID in the API, for example XXX-XX-1234 (P3-S03)."""
	return bool(tax_id) and ("X" in tax_id.upper() or "*" in tax_id)
