"""Custom fields on each synced transaction DocType. Made in code, never as fixtures."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields, delete_custom_fields

# The ERPNext documents that a QBO transaction can become (SPEC section 6.2).
SYNCED_DOCTYPES = (
	"Sales Invoice",
	"Payment Entry",
	"Quotation",
	"Purchase Invoice",
	"Purchase Order",
	"Journal Entry",
	"Stock Reconciliation",
)

FIELD_NAMES = (
	"qbo_section",
	"qbo_connection",
	"qbo_id",
	"qbo_doc_number",
	"qbo_column",
	"qbo_sync_status",
	"qbo_sync_reason",
	"qbo_last_synced",
)

READ_ONLY = {"read_only": 1, "no_copy": 1, "allow_on_submit": 1}


def get_custom_fields() -> dict:
	fields = [
		{
			"fieldname": "qbo_section",
			"fieldtype": "Section Break",
			"label": "QuickBooks",
			# Folded: the sidebar row shows the status (Phase 12, W10). An empty rule replaces the old
			# one on the sites that have the field already (round 3).
			"collapsible": 1,
			"collapsible_depends_on": "",
			"depends_on": "eval:doc.qbo_connection || doc.qbo_sync_status",
		},
		{
			"fieldname": "qbo_connection",
			"fieldtype": "Link",
			"label": "QuickBooks Connection",
			"options": "QuickBooks Connection",
			"search_index": 1,
			**READ_ONLY,
		},
		# The opening steps and the sync find their documents by these keys.
		{
			"fieldname": "qbo_id",
			"fieldtype": "Data",
			"label": "QuickBooks ID",
			"search_index": 1,
			**READ_ONLY,
		},
		{
			"fieldname": "qbo_doc_number",
			"fieldtype": "Data",
			"label": "QuickBooks Document Number",
			**READ_ONLY,
		},
		{"fieldname": "qbo_column", "fieldtype": "Column Break"},
		{"fieldname": "qbo_sync_status", "fieldtype": "Data", "label": "QuickBooks Sync Status", **READ_ONLY},
		{
			"fieldname": "qbo_sync_reason",
			"fieldtype": "Small Text",
			"label": "QuickBooks Sync Reason",
			**READ_ONLY,
		},
		{
			"fieldname": "qbo_last_synced",
			"fieldtype": "Datetime",
			"label": "QuickBooks Last Synced",
			**READ_ONLY,
		},
	]
	for index, field in enumerate(fields):
		field["insert_after"] = fields[index - 1]["fieldname"] if index else None
	result = {doctype: [dict(field) for field in fields] for doctype in SYNCED_DOCTYPES}
	result.update(MASTER_FIELDS)
	return result


# A QBO sub-customer keeps its parent (SPEC 6.1). ERPNext Customer has no parent field.
MASTER_FIELDS = {
	"Customer": [
		{
			"fieldname": "qbo_parent_customer",
			"fieldtype": "Link",
			"label": "QuickBooks Parent Customer",
			"options": "Customer",
			"insert_after": "customer_group",
			"no_copy": 1,
		}
	]
}


def make_custom_fields() -> None:
	create_custom_fields(get_custom_fields(), ignore_validate=True)


def remove_custom_fields() -> None:
	delete_custom_fields(get_custom_fields())


def custom_fields_exist() -> bool:
	for doctype in SYNCED_DOCTYPES:
		present = frappe.get_all(
			"Custom Field", filters={"dt": doctype, "fieldname": ["in", FIELD_NAMES]}, pluck="fieldname"
		)
		if set(present) != set(FIELD_NAMES):
			return False
	for doctype, fields in MASTER_FIELDS.items():
		for field in fields:
			if not frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]}):
				return False
	return True
