"""QBO Employee to ERPNext Employee, with no payroll fields (SPEC 6.1, D12, P3-S02)."""

import frappe
from frappe.utils import getdate

from quickbooks_integration.engine.mapper import Outcome, active, upsert
from quickbooks_integration.mappers.masters.party_links import sync_addresses

UNKNOWN_GENDER = "Prefer not to say"


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	values = {
		"first_name": record.get("GivenName") or record["DisplayName"],
		"last_name": record.get("FamilyName"),
		"employee_name": record["DisplayName"],
		"company": ctx.company,
		"status": "Active" if active(record) else "Inactive",
	}
	if record.get("Gender"):
		values["gender"] = gender(record)
	if record.get("HiredDate"):
		values["date_of_joining"] = getdate(record["HiredDate"])
	# Defaults for what QBO leaves out: never over a value that a user set (F31).
	fill_only = {
		"gender": UNKNOWN_GENDER,
		"date_of_joining": getdate(ctx.connection.opening_date or ctx.connection.cutover_date),
	}
	if record.get("BirthDate"):
		values["date_of_birth"] = getdate(record["BirthDate"])
	name = ctx.lookup("Employee", record["Id"])
	# QBO often has no birth date. ERPNext requires one, so a row without it skips that rule
	# on insert and on each later update.
	no_birth_date = not values.get("date_of_birth") and not (
		name and frappe.db.get_value("Employee", name, "date_of_birth")
	)
	outcome = upsert("Employee", name, values, ignore_mandatory=no_birth_date, fill_only=fill_only)
	sync_addresses(ctx, {**record, "BillAddr": record.get("PrimaryAddr")}, "Employee", outcome.name)
	return outcome


def gender(record: dict) -> str:
	value = (record.get("Gender") or "").title()
	return value if value and frappe.db.exists("Gender", value) else UNKNOWN_GENDER
