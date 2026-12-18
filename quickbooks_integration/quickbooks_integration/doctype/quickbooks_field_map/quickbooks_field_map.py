import json
import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.meta import table_fields

from quickbooks_integration.engine.registry import registry

# D27 and SPEC 6.2: the ERPNext doctypes of each transaction. The transaction mappers register
# in phase 5, but a user can map their fields now.
TRANSACTION_DOCTYPES = {
	"Invoice": ("Sales Invoice",),
	"SalesReceipt": ("Sales Invoice", "Payment Entry"),
	"CreditMemo": ("Sales Invoice",),
	"RefundReceipt": ("Sales Invoice", "Payment Entry"),
	"Payment": ("Payment Entry",),
	"Estimate": ("Quotation",),
	"Bill": ("Purchase Invoice",),
	"VendorCredit": ("Purchase Invoice",),
	"BillPayment": ("Payment Entry",),
	"Purchase": ("Purchase Invoice", "Journal Entry"),
	"PurchaseOrder": ("Purchase Order",),
	"JournalEntry": ("Journal Entry",),
	"Deposit": ("Journal Entry",),
	"Transfer": ("Payment Entry",),
	"CreditCardPayment": ("Payment Entry",),
	"InventoryAdjustment": ("Stock Entry", "Stock Reconciliation"),
}
LEGACY_ENTITIES = ("Invoice", "SalesReceipt", "Estimate", "CreditMemo", "RefundReceipt", "PurchaseOrder")
DIMENSION_TARGETS = {
	"Class": ("class_target", "Cost Center"),
	"Department": ("location_target", "Accounting Dimension"),
}
# The ERPNext field types that can hold each QuickBooks value type.
COMPATIBLE_TYPES = {
	"Text": (
		"Data",
		"Small Text",
		"Text",
		"Long Text",
		"Text Editor",
		"Select",
		"Link",
		"Phone",
		"Autocomplete",
	),
	"Number": ("Int", "Float", "Currency", "Percent"),
	"Date": ("Date", "Datetime"),
	"Check": ("Check",),
}
UNMAPPABLE_TYPES = (*table_fields, "Password", "Attach", "Attach Image", "Signature", "Button", "Image")

LEGACY_PATH = re.compile(r"^CustomField\[(DefinitionId|Name)=[^\]]+\]$")
STANDARD_PATH = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*$")


class QuickBooksFieldMap(Document):
	def validate(self):
		self.validate_entity()
		self.validate_path()
		self.validate_target_field()

	def validate_path(self):
		path = (self.qbo_field_path or "").strip()
		self.qbo_field_path = path
		if self.source == "Legacy Custom Field":
			self.validate_legacy_field(path)
			if not LEGACY_PATH.match(path):
				frappe.throw(
					_(
						"A legacy custom field path looks like CustomField[DefinitionId=1], so correct the path."
					),
					title=_("Invalid Field Path"),
				)
			if self.field_type != "Text":
				frappe.throw(
					_("A legacy custom field is always text, so set the field type to Text."),
					title=_("Invalid Field Type"),
				)
		elif not STANDARD_PATH.match(path):
			frappe.throw(
				_("A standard field path looks like DocNumber or BillAddr.City, so correct the path."),
				title=_("Invalid Field Path"),
			)

	def validate_legacy_field(self, path: str) -> None:
		"""SPEC 5.5: at most 3 legacy custom fields, only on six sales and purchase entities."""
		if self.qbo_entity not in LEGACY_ENTITIES:
			frappe.throw(
				_("QuickBooks has legacy custom fields only on {0}, so select one of them.").format(
					", ".join(LEGACY_ENTITIES)
				),
				title=_("No Custom Fields"),
			)
		match = re.match(r"^CustomField\[DefinitionId=(\d+)\]$", path)
		if match and not 1 <= int(match.group(1)) <= 3:
			frappe.throw(
				_("A legacy custom field has the DefinitionId 1, 2, or 3, so correct the path."),
				title=_("Invalid Field Path"),
			)
		name = re.match(r"^CustomField\[Name=([^\]]+)\]$", path)
		known = self.known_custom_field_names()
		if name and known is not None and name.group(1) not in known:
			frappe.throw(
				_(
					"The last profile read found no custom field {0}, so use one of: {1}, or read the QuickBooks company again."
				).format(name.group(1), ", ".join(sorted(known)) or _("none")),
				title=_("Unknown Custom Field"),
			)

	def known_custom_field_names(self) -> set | None:
		"""The legacy field names from the profile read, or None before the profile is read."""
		raw = frappe.db.get_value("QuickBooks Connection", self.connection, "enabled_features")
		features = json.loads(raw) if raw else {}
		if "custom_fields" not in features:
			return None
		# PurchaseOrder fields are the purchase side. The five sales entities share the sales side.
		side = "purchase" if self.qbo_entity == "PurchaseOrder" else "sales"
		return {
			d["value"]
			for d in features["custom_fields"]
			if "CustomName" in (d.get("name") or "") and d.get("value") and d.get("side", "sales") == side
		}

	def validate_entity(self):
		"""The entity must be one the app syncs, and the doctype must be its ERPNext target."""
		entry = registry.get(self.qbo_entity)
		allowed = (entry.doctype,) if entry else TRANSACTION_DOCTYPES.get(self.qbo_entity)
		if self.qbo_entity in DIMENSION_TARGETS:
			allowed = self.dimension_doctypes()
		if not allowed:
			frappe.throw(
				_("{0} is not a QuickBooks entity that the app syncs, so select another entity.").format(
					self.qbo_entity
				),
				title=_("Unknown Entity"),
			)
		if self.document_type not in allowed:
			frappe.throw(
				_("{0} maps to {1}, so select that document type.").format(
					self.qbo_entity, ", ".join(allowed)
				),
				title=_("Wrong Document Type"),
			)

	def dimension_doctypes(self) -> tuple:
		"""D26: the connection chooses the target of classes and locations.

		An Accounting Dimension value lives in the dimension's own document type, so each
		enabled dimension's document type is a valid target.
		"""
		target_field, default = DIMENSION_TARGETS[self.qbo_entity]
		target = frappe.db.get_value("QuickBooks Connection", self.connection, target_field) or default
		if target != "Accounting Dimension":
			return (target,)
		return tuple(frappe.get_all("Accounting Dimension", filters={"disabled": 0}, pluck="document_type"))

	def validate_target_field(self):
		field = frappe.get_meta(self.document_type).get_field(self.fieldname)
		if not field:
			frappe.throw(
				_("{0} has no field {1}, so choose a field that exists on it.").format(
					self.document_type, self.fieldname
				),
				title=_("Unknown Field"),
			)
		if field.fieldtype in UNMAPPABLE_TYPES or field.read_only:
			frappe.throw(
				_("{0} is a {1} or read-only field, so choose a field that a user can enter.").format(
					self.fieldname, _(field.fieldtype)
				),
				title=_("Field Not Mappable"),
			)
		if field.fieldtype not in COMPATIBLE_TYPES.get(self.field_type, ()):
			frappe.throw(
				_("{0} is a {1} field and the QuickBooks value is {2}, so choose a matching field.").format(
					self.fieldname, _(field.fieldtype), _(self.field_type)
				),
				title=_("Field Type Differs"),
			)


def on_doctype_update():
	frappe.db.add_unique(
		"QuickBooks Field Map",
		["connection", "qbo_entity", "qbo_field_path", "document_type", "fieldname"],
		constraint_name="unique_field_map",
	)
