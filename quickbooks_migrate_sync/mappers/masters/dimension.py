"""QBO Class and Department to the target that the connection selects (D26, P3-S06).

The default for a class is a Cost Center. The default for a department (location) is an
Accounting Dimension value. A Project target makes a Project.
"""

import frappe
from frappe import _

from quickbooks_migrate_sync.engine.mapper import (
	EXCLUDED,
	UNCHANGED,
	Outcome,
	active,
	free_name,
	shared_by_name,
	upsert,
)

TARGET_FIELDS = {
	"Class": ("class_target", "Cost Center"),
	"Department": ("location_target", "Accounting Dimension"),
}


def sort_records(records: list[dict]) -> list[dict]:
	return sorted(records, key=lambda r: len(r.get("FullyQualifiedName") or r.get("Name") or ""))


def inbound_class(ctx, record: dict, records: list[dict]) -> Outcome:
	return inbound(ctx, "Class", record, records)


def inbound_department(ctx, record: dict, records: list[dict]) -> Outcome:
	return inbound(ctx, "Department", record, records)


def inbound(ctx, entity: str, record: dict, records: list[dict]) -> Outcome:
	field, default = TARGET_FIELDS[entity]
	target = ctx.connection.get(field) or default
	if target == "Cost Center":
		return cost_center(ctx, entity, record, records)
	if target == "Project":
		values = {
			"project_name": record["Name"],
			"company": ctx.company,
			"status": "Open" if active(record) else "Cancelled",
		}
		return upsert("Project", ctx.lookup(entity, record["Id"]), values)
	return dimension_value(ctx, entity, record)


def cost_center(ctx, entity: str, record: dict, records: list[dict]) -> Outcome:
	has_children = any((r.get("ParentRef") or {}).get("value") == record["Id"] for r in records)
	values = {
		"cost_center_name": record["Name"],
		"company": ctx.company,
		"parent_cost_center": ctx.require(entity, record.get("ParentRef")) or root_cost_center(ctx.company),
		"is_group": 1 if has_children else 0,
		"disabled": 0 if active(record) else 1,
	}
	name = ctx.lookup(entity, record["Id"]) or shared_by_name(
		ctx,
		"Cost Center",
		"cost_center_name",
		record["Name"],
		{"company": ctx.company, "is_group": values["is_group"]},
	)
	if not name:
		values["cost_center_name"] = free_name(
			"Cost Center", "cost_center_name", record["Name"], record["Id"], {"company": ctx.company}
		)
	return upsert("Cost Center", name, values)


def root_cost_center(company: str) -> str:
	return frappe.db.get_value(
		"Cost Center", {"company": company, "is_group": 1, "parent_cost_center": ("is", "not set")}
	)


def dimension_value(ctx, entity: str, record: dict) -> Outcome:
	"""A value of the one enabled Accounting Dimension. With none or several, the record waits."""
	dimensions = frappe.get_all("Accounting Dimension", filters={"disabled": 0}, pluck="document_type")
	if len(dimensions) != 1:
		return Outcome(
			EXCLUDED,
			reason=_(
				"The site needs exactly one Accounting Dimension for locations, so add one or map locations to Cost Center."
			),
		)
	doctype = dimensions[0]
	name = ctx.lookup(entity, record["Id"]) or shared_by_name(ctx, doctype, "name", record["Name"])
	if name:
		return Outcome(UNCHANGED, doctype, name)
	title_field = frappe.get_meta(doctype).get_title_field() or "name"
	return upsert(doctype, None, {title_field: record["Name"]})
