"""D29 needs an Auto Repeat on Sales Invoice and Purchase Invoice. ERPNext does not allow one on
them (allow_auto_repeat is 0), so the app sets a Property Setter on install and on migrate, and
removes it on uninstall. Made in code, never as a fixture."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

DOCTYPES = ("Sales Invoice", "Purchase Invoice")
# The module of the app (modules.txt): the uninstaller also deletes the records of this module.
MODULE = "Quickbooks Migrate Sync"


def allow_auto_repeat() -> None:
	for doctype in DOCTYPES:
		if not frappe.get_meta(doctype).allow_auto_repeat:
			make_property_setter(
				doctype,
				None,
				"allow_auto_repeat",
				1,
				"Check",
				for_doctype=True,
				validate_fields_for_doctype=False,
			)
		# The row has the app module, also a row of an earlier version (phase 10).
		frappe.db.set_value(
			"Property Setter",
			{"doc_type": doctype, "property": "allow_auto_repeat", "value": "1"},
			"module",
			MODULE,
		)
		frappe.clear_cache(doctype=doctype)


def remove_auto_repeat() -> None:
	frappe.db.delete(
		"Property Setter", {"doc_type": ("in", DOCTYPES), "property": "allow_auto_repeat", "module": MODULE}
	)
	for doctype in DOCTYPES:
		frappe.clear_cache(doctype=doctype)
