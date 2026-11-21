"""The roles of the app."""

import frappe

QUICKBOOKS_MANAGER = "QuickBooks Manager"
READER_ROLE = "Accounts Manager"
ROLES = (QUICKBOOKS_MANAGER,)


def make_roles() -> None:
	for role in ROLES:
		if frappe.db.exists("Role", role):
			continue
		frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def remove_roles() -> None:
	for role in ROLES:
		# A role row that stays on a user makes that user impossible to save.
		frappe.db.delete("Has Role", {"role": role})
		if frappe.db.exists("Role", role):
			frappe.delete_doc("Role", role, ignore_permissions=True, force=True)
