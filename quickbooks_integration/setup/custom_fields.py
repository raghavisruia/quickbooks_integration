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
	"Stock Entry",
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

# print_hide: the standard print format prints each field with a value, and a customer has no use
# for a QuickBooks ID or sync status on an invoice.
READ_ONLY = {"read_only": 1, "no_copy": 1, "allow_on_submit": 1, "print_hide": 1}
# The status, the reason, and the time are hidden on the form. The sidebar row shows the status in
# one place, from the record map, with the reason on hover (W10). Hidden fields stay in the list
# filters and in reports.
STATUS_COPY = {**READ_ONLY, "hidden": 1}


def get_custom_fields() -> dict:
	fields = [
		{
			"fieldname": "qbo_section",
			# A tab of its own after the document's tabs: the IDs are for look-up, and the sidebar
			# row shows the status (Phase 12, W10). Frappe moves a custom Section Break forward to
			# the next Section Break, also past a Tab Break, so a section cannot end the last tab.
			"fieldtype": "Tab Break",
			"label": "QuickBooks",
			"collapsible": 0,
			"collapsible_depends_on": "",
			"depends_on": "eval:doc.qbo_connection || doc.qbo_sync_status",
			"print_hide": 1,
		},
		{
			"fieldname": "qbo_connection",
			"fieldtype": "Link",
			# The tab is "QuickBooks", so its labels do not say it again.
			"label": "Connection",
			"options": "QuickBooks Connection",
			"search_index": 1,
			**READ_ONLY,
		},
		# The ID and the number sit in the second column, so the tab uses its width.
		{"fieldname": "qbo_column", "fieldtype": "Column Break"},
		# The opening steps and the sync find their documents by these keys. The form badge script
		# links the ID to the record in QuickBooks.
		{
			"fieldname": "qbo_id",
			"fieldtype": "Data",
			"label": "ID",
			"search_index": 1,
			**READ_ONLY,
		},
		{
			"fieldname": "qbo_doc_number",
			"fieldtype": "Data",
			"label": "Doc Number",
			**READ_ONLY,
		},
		{
			"fieldname": "qbo_sync_status",
			"fieldtype": "Data",
			"label": "QuickBooks Sync Status",
			**STATUS_COPY,
		},
		{
			"fieldname": "qbo_sync_reason",
			"fieldtype": "Small Text",
			"label": "QuickBooks Sync Reason",
			**STATUS_COPY,
		},
		{
			"fieldname": "qbo_last_synced",
			"fieldtype": "Datetime",
			"label": "QuickBooks Last Synced",
			**STATUS_COPY,
		},
	]
	result = {doctype: placed(doctype, fields) for doctype in SYNCED_DOCTYPES}
	result.update(MASTER_FIELDS)
	return result


def placed(doctype: str, fields: list) -> list:
	"""The fields in a chain after the last field of the form. With no anchor, Frappe puts the
	QuickBooks fields first, before the document's own first fields."""
	chain = [dict(field) for field in fields]
	for index, field in enumerate(chain):
		field["insert_after"] = chain[index - 1]["fieldname"] if index else last_field(doctype)
	return chain


def last_field(doctype: str) -> str:
	"""The last field of the DocType that this app did not add. A Tab Break at the end opens a
	tab of its own (Connections, for example), so the QuickBooks tab goes before it."""
	fields = [df for df in frappe.get_meta(doctype).fields if df.fieldname not in FIELD_NAMES]
	while len(fields) > 1 and fields[-1].fieldtype == "Tab Break":
		fields.pop()
	return fields[-1].fieldname


# A QBO sub-customer keeps its parent (SPEC 6.1). ERPNext Customer has no parent field. Only the
# inbound mapping writes it, so the field is read-only, and it shows only on a sub-customer.
MASTER_FIELDS = {
	"Customer": [
		{
			"fieldname": "qbo_parent_customer",
			"fieldtype": "Link",
			"label": "QuickBooks Parent Customer",
			"options": "Customer",
			"insert_after": "customer_group",
			"no_copy": 1,
			"read_only": 1,
			"depends_on": "eval:doc.qbo_parent_customer",
		}
	],
	# QBO fields with no ERPNext field (18 December 2026 audit). Each sits in the tab that the
	# DocType already has.
	"Supplier": [
		{
			"fieldname": "qbo_vendor_account_number",
			"fieldtype": "Data",
			"label": "Account Number with Supplier",
			"description": "The account number that this supplier gave you, from QuickBooks.",
			"insert_after": "supplier_group",
			"no_copy": 1,
		}
	],
	# The QuickBooks type and detail type of an account. The placement rules of the chart review
	# read them (design of 20 Dec 2026, OI-19), so a later review or a fix can run again.
	"Account": [
		{
			"fieldname": "qbo_account_type",
			"fieldtype": "Data",
			"label": "QuickBooks Type",
			"insert_after": "account_type",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.qbo_account_type",
		}
	],
	"Item": [
		{
			"fieldname": "qbo_inventory_start_date",
			"fieldtype": "Date",
			"label": "QuickBooks Inventory Start Date",
			"description": "QuickBooks moves no stock for a document dated before this date, so ERPNext does not either.",
			"insert_after": "valuation_method",
			"read_only": 1,
			"no_copy": 1,
			"depends_on": "eval:doc.qbo_inventory_start_date",
		},
		{
			"fieldname": "qbo_purchase_description",
			"fieldtype": "Small Text",
			"label": "Purchase Description",
			"description": "The description on purchase forms, from QuickBooks.",
			"insert_after": "description",
			"no_copy": 1,
		},
	],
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
