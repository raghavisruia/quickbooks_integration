"""Phase 10: uninstall and disconnect (P10-S03, P10-S04).

`before_uninstall` removes the custom fields, which runs DDL and commits, so the test makes the
fields, the roles, and the role rows again at the end.
"""

import frappe

from quickbooks_integration.setup import install
from quickbooks_integration.setup.auto_repeat import MODULE
from quickbooks_integration.setup.custom_fields import custom_fields_exist
from quickbooks_integration.setup.roles import ROLES, make_roles
from quickbooks_integration.tests.utils import ReplayTestCase, add_synthetic, make_connection


class TestPhase10Install(ReplayTestCase):
	def test_p10_s04_disconnect_revokes_the_token_and_clears_it(self):
		"""P10-S04: Disconnect sends the refresh token to the Intuit revoke endpoint, then clears the
		stored tokens; the connection status is Disconnected."""
		connection = make_connection("9800000000000106")
		add_synthetic(self.transport, "POST", "v2/oauth2/tokens/revoke", "oauth", "revoke")
		result = connection.disconnect()
		self.assertIs(result["revoked"], True)
		revoke = next(r for r in self.transport.requests if r.path.endswith("tokens/revoke"))
		self.assertIn('"token"', revoke.body)
		self.assertIsNone(connection.get_secret("refresh_token"))
		self.assertIsNone(connection.get_secret("access_token"))
		self.assertEqual(result["status"], "Disconnected")

	def test_p10_s03_uninstall_removes_the_app_parts_and_keeps_the_documents(self):
		"""P10-S03: before_uninstall removes the custom fields, the roles, and the Property Setters
		of the app; the Frappe uninstaller deletes each record of the app module (the workspace,
		its sidebar, the pages, the reports). The ERPNext documents stay."""
		from frappe.installer import _get_module_linked_doctype_field_map

		invoices = frappe.db.count("Sales Invoice")
		holders = frappe.get_all(
			"Has Role", filters={"role": ("in", ROLES)}, fields=["parent", "role"], parent_doctype="User"
		)
		self.assertTrue(holders, "a user holds the role before the uninstall")
		linked = _get_module_linked_doctype_field_map()
		for doctype, name in (
			("Workspace", "QuickBooks"),
			("Sidebar", "QuickBooks"),
			("Page", "quickbooks-setup"),
			("Page", "quickbooks-review"),
			("Page", "quickbooks-sync-monitor"),
		):
			self.assertIn(doctype, linked)
			self.assertEqual(frappe.db.get_value(doctype, name, linked[doctype]), MODULE, name)
		self.assertIn("Property Setter", linked)
		self.assertEqual(
			set(
				frappe.get_all(
					"Property Setter", filters={"property": "allow_auto_repeat", "value": "1"}, pluck="module"
				)
			),
			{MODULE},
		)
		try:
			self.assertTrue(frappe.db.exists("Custom HTML Block", "QuickBooks Guided Setup Alert"))
			install.before_uninstall()
			self.assertFalse(custom_fields_exist())
			# Phase 13: the uninstall removes the blocks of the workspace.
			self.assertFalse(frappe.db.exists("Custom HTML Block", "QuickBooks Workspace Cards"))
			self.assertFalse(frappe.db.exists("Custom HTML Block", "QuickBooks Guided Setup Alert"))
			for role in ROLES:
				self.assertFalse(frappe.db.exists("Role", role))
			self.assertFalse(
				frappe.db.exists("Property Setter", {"property": "allow_auto_repeat", "module": MODULE})
			)
			self.assertEqual(frappe.db.count("Sales Invoice"), invoices)
		finally:
			# The roles and their rows first: the DDL of after_install commits them with it.
			make_roles()
			for holder in holders:
				if frappe.db.exists("User", holder.parent):
					frappe.get_doc("User", holder.parent).add_roles(holder.role)
			reload_app_records()
			install.after_install()
		self.assertTrue(custom_fields_exist())


def reload_app_records() -> None:
	"""The role rows of the pages, reports, and workspace go with the role; their files give them
	back. The DDL of after_install, which runs after it, commits them."""
	from pathlib import Path

	module_dir = Path(frappe.get_app_path("quickbooks_integration", "quickbooks_integration"))
	for kind in ("page", "report", "workspace"):
		for folder in sorted((module_dir / kind).glob("*/")):
			if (folder / f"{folder.name}.json").exists():
				frappe.reload_doc("quickbooks_integration", kind, folder.name, force=True)
