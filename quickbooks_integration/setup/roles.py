"""The roles of the app."""

import frappe

QUICKBOOKS_MANAGER = "QuickBooks Manager"
READER_ROLE = "Accounts Manager"
ROLES = (QUICKBOOKS_MANAGER,)
# ERPNext checks the user's own permissions while a migration job fills a document, with no
# bypass: get_item_details reads the Item and the Account, get_balance_on reads the customer
# or supplier (check R3), and the opening Stock Reconciliation needs write on its own doctype. The job writes with
# ignore_permissions, so the role gets only these rights.
READ_DOCTYPES = {
	"Item": ("read",),
	"Account": ("read",),
	"Customer": ("read",),
	"Supplier": ("read",),
	"Stock Reconciliation": ("read", "write"),
}
# Rights that an earlier version of the app gave the role and this version does not need.
RETIRED_DOCTYPES = ("Employee",)
# Frappe copies all standard DocPerm rows of a doctype into Custom DocPerm on the first custom
# row. The app keeps the names of the doctypes where it caused that copy.
COPIED_KEY = "qbo_copied_docperm_doctypes"
PERM_FIELDS = (
	"role",
	"permlevel",
	"if_owner",
	"select",
	"read",
	"write",
	"create",
	"delete",
	"submit",
	"cancel",
	"amend",
	"report",
	"export",
	"import",
	"print",
	"email",
	"share",
)


def make_roles() -> None:
	for role in ROLES:
		if frappe.db.exists("Role", role):
			continue
		frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def make_read_permissions() -> None:
	from frappe.permissions import add_permission, update_permission_property

	copied = set(frappe.parse_json(frappe.db.get_default(COPIED_KEY) or "[]"))
	for doctype, ptypes in READ_DOCTYPES.items():
		if not frappe.db.exists("Custom DocPerm", {"parent": doctype}):
			copied.add(doctype)
		if not frappe.db.exists(
			"Custom DocPerm", {"parent": doctype, "role": QUICKBOOKS_MANAGER, "permlevel": 0}
		):
			add_permission(doctype, QUICKBOOKS_MANAGER, 0, "read")
		for ptype in ptypes:
			update_permission_property(doctype, QUICKBOOKS_MANAGER, 0, ptype, 1)
	frappe.db.set_default(COPIED_KEY, frappe.as_json(sorted(copied)))


def remove_retired_rights() -> None:
	"""Patch `v1.remove_retired_rights` runs this once: it removes the rights of RETIRED_DOCTYPES
	that an earlier version gave. A right that an admin gives the role later stays."""
	copied = set(frappe.parse_json(frappe.db.get_default(COPIED_KEY) or "[]"))
	for doctype in frappe.get_all(
		"Custom DocPerm",
		filters={"role": QUICKBOOKS_MANAGER, "parent": ("in", RETIRED_DOCTYPES)},
		pluck="parent",
		distinct=True,
	):
		frappe.db.delete("Custom DocPerm", {"role": QUICKBOOKS_MANAGER, "parent": doctype})
		if doctype in copied and rows_of("Custom DocPerm", doctype) == rows_of("DocPerm", doctype):
			frappe.db.delete("Custom DocPerm", {"parent": doctype})
			copied.discard(doctype)
		frappe.clear_cache(doctype=doctype)
	frappe.db.set_default(COPIED_KEY, frappe.as_json(sorted(copied)))


def remove_read_permissions() -> None:
	"""Remove the role's rows. Where the app caused the copy of the standard rows and nobody
	changed them since, remove the copy too, so the doctype uses its standard rows again."""
	frappe.db.delete("Custom DocPerm", {"role": QUICKBOOKS_MANAGER})
	for doctype in frappe.parse_json(frappe.db.get_default(COPIED_KEY) or "[]"):
		custom = rows_of("Custom DocPerm", doctype)
		if custom and custom == rows_of("DocPerm", doctype):
			frappe.db.delete("Custom DocPerm", {"parent": doctype})
		frappe.clear_cache(doctype=doctype)
	frappe.db.set_default(COPIED_KEY, None)


def rows_of(table: str, doctype: str) -> list[tuple]:
	rows = frappe.get_all(table, filters={"parent": doctype}, fields=list(PERM_FIELDS))
	return sorted(tuple(row[field] or 0 for field in PERM_FIELDS) for row in rows)


def remove_roles() -> None:
	remove_read_permissions()
	for role in ROLES:
		# A role row that stays on a user makes that user impossible to save.
		frappe.db.delete("Has Role", {"role": role})
		if frappe.db.exists("Role", role):
			frappe.delete_doc("Role", role, ignore_permissions=True, force=True)


def has_app_permission() -> bool:
	"""The apps screen shows the QuickBooks icon to the users who can work with the app: the
	QuickBooks Manager, the Accounts Manager (who reads the review and the monitor), and the
	System Manager."""
	if frappe.session.user == "Administrator":
		return True
	return bool({QUICKBOOKS_MANAGER, "Accounts Manager", "System Manager"} & set(frappe.get_roles()))
