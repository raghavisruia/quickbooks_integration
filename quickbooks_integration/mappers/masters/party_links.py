"""Addresses and contacts of a QBO party (SPEC 6.1, P3-S02). Each is linked to the ERPNext party."""

import re

import frappe
from frappe import _
from frappe.utils import strip_html

from quickbooks_integration.engine.mapper import upsert

ADDRESS_TYPES = (("BillAddr", "Billing"), ("ShipAddr", "Shipping"))
US = "United States"
# The QBO entity of each party doctype, for the review item of an address that the site refuses.
PARTY_ENTITIES = {"Customer": "Customer", "Supplier": "Vendor", "Employee": "Employee"}
ADDRESS_REVIEW = "Address"


def sync_addresses(ctx, record: dict, doctype: str, party: str) -> None:
	for key, address_type in ADDRESS_TYPES:
		addr = record.get(key)
		if not addr or not (addr.get("Line1") or addr.get("City")):
			continue
		place = country(ctx, addr.get("Country"))
		values = {
			"address_title": record.get("DisplayName") or party,
			"address_type": address_type,
			"address_line1": addr.get("Line1") or addr.get("City"),
			"address_line2": " ".join(line for line in (addr.get("Line2"), addr.get("Line3")) if line)
			or None,
			"city": addr.get("City") or addr.get("Line1"),
			"state": (addr.get("CountrySubDivisionCode") or "").strip() or None,
			"pincode": zip_code(addr.get("PostalCode"), place),
			"country": place,
		}
		name = linked(doctype, party, "Address", {"address_type": address_type})
		# An existing address keeps all its links. A new one links this party.
		tables = None if name else {"links": [{"link_doctype": doctype, "link_name": party}]}
		review_id = f"{PARTY_ENTITIES.get(doctype, doctype)}-{record.get('Id')}-{key}"
		# Another app can refuse an address, for example USA Compliance a state or a ZIP that it
		# cannot read. The party still moves: only the address waits in review, so the invoices of
		# the party do not fail with it.
		frappe.db.savepoint("qbo_address")
		try:
			upsert("Address", name, values, tables)
		except frappe.ValidationError as e:
			frappe.db.rollback(save_point="qbo_address")
			frappe.clear_messages()
			refuse_address(ctx, review_id, doctype, party, address_type, values, strip_html(str(e)))
			continue
		resolve_address(ctx, review_id)


def zip_code(value: str | None, place: str | None) -> str | None:
	"""A US ZIP+4 that QBO holds as 9 digits gets its dash (941051234 -> 94105-1234)."""
	text = (value or "").strip()
	if place == US and re.fullmatch(r"\d{9}", text):
		return f"{text[:5]}-{text[5:]}"
	return text or None


def refuse_address(ctx, review_id, doctype, party, address_type, values, reason) -> None:
	from quickbooks_integration.engine.review import send_to_review

	shown = ", ".join(
		v for v in (values["address_line1"], values["city"], values["state"], values["pincode"]) if v
	)
	send_to_review(
		ctx.connection.name,
		ADDRESS_REVIEW,
		review_id,
		_(
			"The {0} address of {1} did not move ({2}), so correct it in QuickBooks or add it in ERPNext."
		).format(_(address_type).lower(), party, reason.strip().rstrip(".")),
		detail={"party_type": doctype, "party": party, "address": shown},
	)


def resolve_address(ctx, review_id) -> None:
	"""An address that moves after a correction closes its review item."""
	for name in frappe.get_all(
		"QuickBooks Review Item",
		filters={
			"connection": ctx.connection.name,
			"qbo_entity": ADDRESS_REVIEW,
			"qbo_id": review_id,
			"status": "Open",
		},
		pluck="name",
	):
		frappe.db.set_value("QuickBooks Review Item", name, "status", "Resolved")


def address_problem(addr: dict) -> str | None:
	"""Why this site refuses a QBO address, read before the move. It asks the rule of each app that
	checks addresses on save: TaxJar (`validate_address`, when it serves a company) and USA
	Compliance (`us_locale.validate_address`). A QBO address with no country is a US one."""
	if not (addr.get("Line1") or addr.get("City")):
		# The move skips such an address (sync_addresses), so the site never sees it.
		return None
	place = (addr.get("Country") or "US").strip().upper()
	if place not in ("US", "USA", "UNITED STATES", "U.S.", "U.S.A."):
		return None
	state = (addr.get("CountrySubDivisionCode") or "").strip()
	zip_value = zip_code(addr.get("PostalCode"), US)
	apps = frappe.get_installed_apps()
	if "taxjar_integration" in apps:
		from taxjar_integration.taxjar_integration import taxjar_integration as taxjar

		if taxjar.taxjar_serves_any_company():
			if not state:
				return _("no state")
			if not taxjar._us_state_code(state):
				return _("state {0}").format(state)
			if not zip_value:
				return _("no ZIP")
	if "usa_compliance" in apps:
		from usa_compliance.us_locale import is_valid_zip, state_code_of

		if state and not state_code_of(state):
			return _("state {0}").format(state)
		if zip_value and not is_valid_zip(zip_value):
			return _("ZIP {0}").format(zip_value)
	return None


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
