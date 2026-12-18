"""The rows of the QuickBooks Field Map in the sync (D38, P9-S06, P9-S07).

A row maps one QBO field (a legacy custom field, or a standard field by its path) to one ERPNext
field, in one direction or in both. An inbound row sets the ERPNext field from the QBO record that
is in work; the mappers open a scope for that record, so `inbound_values` knows it. An outbound
row sets the QBO field in the payload from the ERPNext document. A row changes only its own
direction: the default mapping of the other direction stays.
"""

import contextvars
import re
from contextlib import contextmanager

import frappe
from frappe.utils import cint, flt, getdate

INBOUND, OUTBOUND, BOTH = "Inbound", "Outbound", "Both"
LEGACY = re.compile(r"^CustomField\[(DefinitionId|Name)=([^\]]+)\]$")
# QBO keeps 31 characters of a legacy custom field (SPEC 5.5).
LEGACY_LENGTH = 31

_scope = contextvars.ContextVar("qbo_field_map_scope", default=None)


@contextmanager
def scope(connection: str, entity: str, record: dict):
	"""The QBO record that the mapper of `entity` maps now."""
	token = _scope.set((connection, entity, record))
	try:
		yield
	finally:
		_scope.reset(token)


def rows_for(connection: str, entity: str, doctype: str, direction: str) -> list:
	return frappe.get_all(
		"QuickBooks Field Map",
		filters={
			"connection": connection,
			"qbo_entity": entity,
			"document_type": doctype,
			"enabled": 1,
			"direction": ("in", (direction, BOTH)),
		},
		fields=["qbo_field_path", "fieldname", "field_type", "source"],
		order_by="idx asc, creation asc",
	)


def inbound_values(doctype: str, values: dict) -> dict:
	"""The values with each inbound row of the record in scope applied. Out of a scope: the values."""
	current = _scope.get()
	if not current:
		return values
	connection, entity, record = current
	found = dict(values)
	for row in rows_for(connection, entity, doctype, INBOUND):
		value = read_path(record, row.qbo_field_path)
		if value is not None:
			found[row.fieldname] = convert(value, row.field_type)
	return found


def apply_outbound(connection: str, entity: str, doc, payload: dict) -> dict:
	"""Set the QBO field of each outbound row from the document."""
	for row in rows_for(connection, entity, doc.doctype, OUTBOUND):
		value = doc.get(row.fieldname)
		if value in (None, ""):
			continue
		legacy = LEGACY.match(row.qbo_field_path)
		if legacy:
			set_legacy(payload, legacy.group(1), legacy.group(2), str(value)[:LEGACY_LENGTH])
		else:
			set_path(payload, row.qbo_field_path, value if row.field_type != "Date" else str(value))
	return payload


def read_path(record: dict, path: str):
	legacy = LEGACY.match(path)
	if legacy:
		key, wanted = legacy.groups()
		for field in record.get("CustomField") or []:
			if str(field.get(key)) == wanted:
				return field.get("StringValue")
		return None
	value = record
	for part in path.split("."):
		if not isinstance(value, dict):
			return None
		value = value.get(part)
	return value if not isinstance(value, dict | list) else None


def set_legacy(payload: dict, key: str, wanted: str, value: str) -> None:
	fields = [f for f in payload.get("CustomField") or [] if str(f.get(key)) != wanted]
	fields.append({key: wanted, "Type": "StringType", "StringValue": value})
	payload["CustomField"] = fields


def set_path(payload: dict, path: str, value) -> None:
	parts = path.split(".")
	target = payload
	for part in parts[:-1]:
		target = target.setdefault(part, {})
	target[parts[-1]] = value


def convert(value, field_type: str):
	if field_type == "Number":
		return flt(value)
	if field_type == "Date":
		return str(getdate(value))
	if field_type == "Check":
		return cint(value in (True, "true", "True", 1, "1"))
	return str(value)


# Field types that hold no value.
LAYOUT_TYPES = ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Fold", "Image")


def unsynced_fields(connection: str) -> list[dict]:
	"""P9-S08: each ERPNext custom field of a synced document type with no Field Map row of the
	connection. One row for each field, however many documents have it.

	Only fields that a user made count. A field that an installed app made (TaxJar, ERPNext's US
	regional fields, this app) is system generated: that app fills it, or the mappers map it
	directly, so it is not a choice for the user (18 December 2026)."""
	doctypes = frappe.get_all(
		"QuickBooks Record Map",
		filters={"connection": connection, "document_type": ("is", "set")},
		pluck="document_type",
		distinct=True,
	)
	doctypes = [d for d in doctypes if d not in ("File", "Auto Repeat", "Budget")]
	if not doctypes:
		return []
	mapped = {
		(r.document_type, r.fieldname)
		for r in frappe.get_all(
			"QuickBooks Field Map", filters={"connection": connection}, fields=["document_type", "fieldname"]
		)
	}
	fields = frappe.get_all(
		"Custom Field",
		filters={
			"dt": ("in", doctypes),
			"fieldtype": ("not in", LAYOUT_TYPES),
			"is_system_generated": 0,
			"hidden": 0,
		},
		fields=["dt", "fieldname", "label", "fieldtype"],
		order_by="dt asc, idx asc",
	)
	return [
		{
			"document_type": f.dt,
			"fieldname": f.fieldname,
			"label": f.label or f.fieldname,
			"status": "not synced",
		}
		for f in fields
		# The app's own fields hold the QBO keys; they are not user data.
		if not f.fieldname.startswith("qbo_") and (f.dt, f.fieldname) not in mapped
	]
