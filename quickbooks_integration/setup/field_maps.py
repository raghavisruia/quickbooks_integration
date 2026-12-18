"""The "Custom fields" section of the Company step (owner decision of 4 Dec 2026).

A user maps the value of one QuickBooks field to one ERPNext field, without the raw QuickBooks
Field Map list. The section shows the maps of the connection, the QuickBooks custom fields that
are on and have no map, and the ERPNext custom fields of the synced documents that have no map.
The dialog of the section offers only choices that the QuickBooks Field Map accepts: the document
pairs that the app syncs, the custom fields of the QuickBooks company, and the ERPNext fields of
a matching type. The validation of the QuickBooks Field Map stays the one check.
"""

import json
import re

import frappe
from frappe import _

from quickbooks_integration.engine.field_map import LAYOUT_TYPES, unsynced_fields
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.quickbooks_integration.doctype.quickbooks_field_map.quickbooks_field_map import (
	COMPATIBLE_TYPES,
	LEGACY_ENTITIES,
	LEGACY_PATH,
	TRANSACTION_DOCTYPES,
	UNMAPPABLE_TYPES,
)

DIRECTIONS = ("Inbound", "Outbound", "Both")
# The lists whose records carry fields a person fills in. Setup lists (accounts, terms) have none.
MASTER_ENTITIES = ("Customer", "Vendor", "Employee", "Item")
# The QuickBooks record that a row with no map suggests for each ERPNext document: the one a person
# thinks of first (an invoice for a Sales Invoice, not a credit memo).
PRIMARY_ENTITY = {
	"Sales Invoice": "Invoice",
	"Purchase Invoice": "Bill",
	"Payment Entry": "Payment",
	"Journal Entry": "JournalEntry",
	"Quotation": "Estimate",
	"Purchase Order": "PurchaseOrder",
	"Stock Reconciliation": "InventoryAdjustment",
	"Stock Entry": "InventoryAdjustment",
	"Customer": "Customer",
	"Supplier": "Vendor",
	"Employee": "Employee",
	"Item": "Item",
}
# The QuickBooks switch and name of a legacy custom field, for example
# SalesFormsPrefs.UseSalesCustom1 and SalesFormsPrefs.SalesCustomName1.
USE_FIELD = re.compile(r"Use(Sales|Purchase)Custom(\d)$")
NAME_FIELD = re.compile(r"(Sales|Purchase)CustomName(\d)$")
LEGACY_ID = re.compile(r"^CustomField\[DefinitionId=(\d)\]$")


def side_of(entity: str) -> str | None:
	"""The legacy custom fields of a purchase order are the purchase side; the other five share the
	sales side. Another entity has no legacy custom field."""
	if entity not in LEGACY_ENTITIES:
		return None
	return "purchase" if entity == "PurchaseOrder" else "sales"


def qbo_custom_fields(connection) -> list[dict]:
	"""The legacy custom fields that are on in the QuickBooks company, from the last profile read."""
	features = json.loads(connection.enabled_features or "{}")
	found: dict[tuple, dict] = {}
	for row in features.get("custom_fields") or []:
		name = row.get("name") or ""
		use, label = USE_FIELD.search(name), NAME_FIELD.search(name)
		match = use or label
		if not match:
			continue
		key = (match.group(1).lower(), int(match.group(2)))
		field = found.setdefault(key, {"side": key[0], "id": key[1], "on": False, "name": None})
		if use:
			field["on"] = bool(row.get("value"))
		elif row.get("value"):
			field["name"] = str(row["value"])
	fields = []
	for (side, number), field in sorted(found.items()):
		if not field["on"]:
			continue
		fields.append(
			{
				"side": side,
				"path": f"CustomField[DefinitionId={number}]",
				"label": field["name"] or _("Custom field {0}").format(number),
			}
		)
	return fields


def entity_options() -> list[dict]:
	"""The documents a map can join: each QuickBooks record type with its ERPNext document types."""
	options = []
	for entity in MASTER_ENTITIES:
		entry = registry.get(entity)
		if entry:
			options.append({"entity": entity, "label": type_label(entity), "doctypes": [entry.doctype]})
	for entity, doctypes in TRANSACTION_DOCTYPES.items():
		options.append({"entity": entity, "label": type_label(entity), "doctypes": list(doctypes)})
	primary = set(PRIMARY_ENTITY.values())
	for option in options:
		option["side"] = side_of(option["entity"])
		option["primary"] = option["entity"] in primary
	return sorted(options, key=lambda o: o["label"])


def field_state(connection) -> dict:
	"""The maps of the connection, and the fields on either side that have no map."""
	maps = frappe.get_all(
		"QuickBooks Field Map",
		filters={"connection": connection.name},
		fields=[
			"name",
			"qbo_entity",
			"qbo_field_path",
			"document_type",
			"fieldname",
			"direction",
			"field_type",
			"enabled",
		],
		order_by="creation asc",
	)
	qbo_fields = qbo_custom_fields(connection)
	labels = {(f["side"], f["path"]): f["label"] for f in qbo_fields}
	mapped_paths = set()
	rows = []
	for row in maps:
		side = side_of(row.qbo_entity)
		mapped_paths.add((side, row.qbo_field_path))
		rows.append(
			{
				**row,
				"entity_label": type_label(row.qbo_entity),
				"qbo_label": labels.get((side, row.qbo_field_path)) or qbo_path_label(row.qbo_field_path),
				"field_label": field_label(row.document_type, row.fieldname),
			}
		)
	return {
		"can_write": bool(connection.has_permission("write")),
		"maps": rows,
		"qbo_unmapped": [f for f in qbo_fields if (f["side"], f["path"]) not in mapped_paths],
		"erpnext_unmapped": unsynced_fields(connection.name),
		"qbo_fields": qbo_fields,
		"entities": entity_options(),
	}


def qbo_path_label(path: str) -> str:
	legacy = LEGACY_ID.match(path or "")
	return _("Custom field {0}").format(legacy.group(1)) if legacy else path


def field_label(doctype: str, fieldname: str) -> str:
	field = frappe.get_meta(doctype).get_field(fieldname)
	return _(field.label) if field and field.label else fieldname


def field_options(document_type: str) -> list[dict]:
	"""The fields of one ERPNext document that a map can fill, each with the QuickBooks value type
	it takes. The fields of the app (qbo_*) hold its keys, so they are left out."""
	frappe.has_permission(document_type, "read", throw=True)
	types = {fieldtype: kind for kind, fieldtypes in COMPATIBLE_TYPES.items() for fieldtype in fieldtypes}
	options = []
	for df in frappe.get_meta(document_type).fields:
		if df.fieldtype in LAYOUT_TYPES or df.fieldtype in UNMAPPABLE_TYPES or df.read_only or df.hidden:
			continue
		if df.fieldname.startswith("qbo_") or df.fieldtype not in types:
			continue
		options.append(
			{
				"fieldname": df.fieldname,
				"label": _(df.label) if df.label else df.fieldname,
				"type": types[df.fieldtype],
			}
		)
	return sorted(options, key=lambda o: o["label"].lower())


def save_field_map(connection, values: dict, name: str | None = None) -> dict:
	"""Make or change one map. A legacy custom field is always text."""
	doc = frappe.get_doc("QuickBooks Field Map", name) if name else frappe.new_doc("QuickBooks Field Map")
	if name and doc.connection != connection.name:
		frappe.throw(_("This field map belongs to another company."), title=_("Wrong Company"))
	path = (values.get("qbo_field_path") or "").strip()
	legacy = bool(LEGACY_PATH.match(path))
	direction = values.get("direction")
	if direction not in DIRECTIONS:
		frappe.throw(_("Choose the direction of the copy."), title=_("Direction Missing"))
	doc.update(
		{
			"connection": connection.name,
			"qbo_entity": values.get("qbo_entity"),
			"document_type": values.get("document_type"),
			"qbo_field_path": path,
			"source": "Legacy Custom Field" if legacy else "Standard Field",
			"field_type": "Text" if legacy else values.get("field_type") or "Text",
			"fieldname": values.get("fieldname"),
			"direction": direction,
			"enabled": 1,
		}
	)
	doc.save()
	return {"name": doc.name}


def remove_field_map(connection, name: str) -> None:
	doc = frappe.get_doc("QuickBooks Field Map", name)
	if doc.connection != connection.name:
		frappe.throw(_("This field map belongs to another company."), title=_("Wrong Company"))
	doc.delete()
