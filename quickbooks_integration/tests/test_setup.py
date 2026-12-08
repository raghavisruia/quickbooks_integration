"""Install and uninstall setup: P1-S11.

`make_custom_fields` runs DDL, which commits the transaction. The role test therefore
runs in its own test method, so a role removal never gets committed by the DDL.
"""

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_integration.setup.custom_fields import (
	SYNCED_DOCTYPES,
	custom_fields_exist,
	make_custom_fields,
	remove_custom_fields,
)
from quickbooks_integration.setup.install import after_migrate
from quickbooks_integration.setup.roles import QUICKBOOKS_MANAGER, make_roles, remove_roles
from quickbooks_integration.tests.utils import READER_USER, ensure_user


class TestSetup(IntegrationTestCase):
	def test_p1_s11_custom_fields_exist_after_install_and_migrate_and_are_gone_after_uninstall(self):
		"""P1-S11: the custom fields exist after install and after migrate. They are gone after uninstall."""
		self.assertTrue(custom_fields_exist(), "after install")
		after_migrate()
		self.assertTrue(custom_fields_exist(), "after migrate")

		remove_custom_fields()
		self.assertFalse(custom_fields_exist(), "after uninstall")
		for doctype in SYNCED_DOCTYPES:
			self.assertFalse(frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": "qbo_id"}))

		make_custom_fields()
		self.assertTrue(custom_fields_exist(), "made again")

	def test_p1_s11_uninstall_removes_the_role_and_its_assignments(self):
		"""P1-S11: uninstall removes the QuickBooks Manager role and its rows on users, so a user stays saveable."""
		ensure_user(READER_USER, ["Accounts Manager"])
		frappe.get_doc("User", READER_USER).add_roles(QUICKBOOKS_MANAGER)
		self.assertTrue(frappe.db.exists("Has Role", {"role": QUICKBOOKS_MANAGER, "parent": READER_USER}))

		remove_roles()
		self.assertFalse(frappe.db.exists("Role", QUICKBOOKS_MANAGER))
		self.assertFalse(
			frappe.db.exists("Has Role", {"role": QUICKBOOKS_MANAGER}), "no role row stays on a user"
		)
		frappe.get_doc("User", READER_USER).save()

		make_roles()
		self.assertTrue(frappe.db.exists("Role", QUICKBOOKS_MANAGER))

	def test_p1_s11_custom_fields_are_read_only_no_copy_and_prefixed(self):
		"""P1-S11: each custom field name starts with qbo_, and the value fields are read-only and no_copy."""
		make_custom_fields()
		rows = frappe.get_all(
			"Custom Field",
			filters={"dt": "Sales Invoice", "fieldname": ["like", "qbo_%"]},
			fields=["fieldname", "fieldtype", "read_only", "no_copy"],
		)
		self.assertEqual(len(rows), 8)
		for row in rows:
			self.assertTrue(row.fieldname.startswith("qbo_"))
			if row.fieldtype not in ("Tab Break", "Section Break", "Column Break"):
				self.assertTrue(row.read_only, row.fieldname)
				self.assertTrue(row.no_copy, row.fieldname)
