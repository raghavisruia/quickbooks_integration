"""QBO CustomerType to ERPNext Customer Group (SPEC 6.1)."""

import frappe

from quickbooks_migrate_sync.engine.mapper import Outcome, upsert


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	name = ctx.lookup("CustomerType", record["Id"]) or frappe.db.exists("Customer Group", record["Name"])
	values = {"customer_group_name": record["Name"], "parent_customer_group": root_customer_group()}
	if name:
		values.pop("parent_customer_group")
	return upsert("Customer Group", name, values)


def root_customer_group() -> str:
	return frappe.db.get_value("Customer Group", {"is_group": 1, "parent_customer_group": ("is", "not set")})
