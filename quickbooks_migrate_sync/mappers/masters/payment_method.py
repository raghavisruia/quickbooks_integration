"""QBO PaymentMethod to ERPNext Mode of Payment (SPEC 6.1, P3-S06).

A Mode of Payment is shared by all companies, so two connections can map to one document (P3-S12).
"""

import frappe

from quickbooks_migrate_sync.engine.mapper import Outcome, active, upsert


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	name = ctx.lookup("PaymentMethod", record["Id"]) or frappe.db.exists("Mode of Payment", record["Name"])
	values = {
		"mode_of_payment": record["Name"],
		"type": mode_type(record),
		"enabled": 1 if active(record) else 0,
	}
	if name:
		# A shared document keeps the type a user or another connection gave it.
		values.pop("type")
	return upsert("Mode of Payment", name, values)


def mode_type(record: dict) -> str:
	if record.get("Type") == "CREDIT_CARD":
		return "Bank"
	return "Cash" if "cash" in (record.get("Name") or "").lower() else "General"
