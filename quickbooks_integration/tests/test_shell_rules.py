"""UX rules of the app shell and of the app's parts on standard forms: the workspace, the sidebar,
the roles, the custom fields, the QuickBooks Connection form, and the document status row.

Each test is named as the rule it keeps.
"""

import json
import re
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.setup import workspace
from quickbooks_integration.setup.custom_fields import MASTER_FIELDS, SYNCED_DOCTYPES, get_custom_fields
from quickbooks_integration.tests.utils import ensure_user, make_connection

APP = Path(frappe.get_app_path("quickbooks_integration"))
SPRITE = Path(frappe.get_app_path("frappe", "public", "icons", "lucide", "icons.svg"))
SIDEBAR_FILE = "quickbooks_integration/sidebar/quickbooks/quickbooks.json"
WORKSPACE_FILE = "quickbooks_integration/workspace/quickbooks/quickbooks.json"
CONNECTION_DIR = "quickbooks_integration/doctype/quickbooks_connection"
BADGE_JS = "public/js/qbo_form_badge.js"
CONNECTION_JS = f"{CONNECTION_DIR}/quickbooks_connection.js"
DESK_JS = (BADGE_JS, "public/js/desk_sidebar.js", CONNECTION_JS)


def source(relative: str) -> str:
	return (APP / relative).read_text()


def fixture(relative: str) -> dict:
	return json.loads(source(relative))


def nav_title(link_type: str, link_to: str) -> str:
	"""The title that the target of a navigation link shows."""
	if link_type == "Page":
		return frappe.db.get_value("Page", link_to, "title")
	if link_type == "Report":
		return frappe.db.get_value("Report", link_to, "report_name")
	return link_to


class TestShellRules(IntegrationTestCase):
	# ------------------------------------------------------------ sidebar and workspace

	def test_every_icon_exists_in_the_lucide_sprite(self):
		"""An unknown icon name draws an empty grey box with no error."""
		sprite = SPRITE.read_text()
		sidebar = fixture(SIDEBAR_FILE)
		names = {sidebar["header_icon"], fixture(WORKSPACE_FILE)["icon"]}
		names |= {item["icon"] for item in sidebar["items"] if item.get("icon")}
		for name in names:
			self.assertIn(f'id="icon-{name}"', sprite, name)

	def test_a_navigation_label_is_the_title_of_the_page_it_opens(self):
		"""The sidebar and the cards name a page by its title, with or without the "QuickBooks" in
		front (owner decision of 11 Dec 2026: "QuickBooks API Logs", as the TaxJar sidebar has
		"TaxJar API Logs"). A doctype list may be plural."""

		def names(title: str) -> tuple:
			short = title.removeprefix("QuickBooks ")
			return (title, short, title + "s", short + "s")

		links = [i for i in fixture(SIDEBAR_FILE)["items"] if i["type"] == "Link" and i["label"] != "Home"]
		for item in links:
			title = nav_title(item["link_type"], item["link_to"])
			if item["link_type"] == "DocType":
				self.assertIn(item["label"], names(title), item["label"])
			else:
				self.assertIn(item["label"], names(title)[:2], item["label"])
		ws = fixture(WORKSPACE_FILE)
		for link in (l for l in ws["links"] if l["type"] == "Link"):
			if link["link_type"] == "DocType":
				self.assertIn(link["label"], names(link["link_to"]), link["label"])

	def test_the_workspace_shows_to_the_page_roles_only(self):
		"""Workspace roles are the union of the roles of its pages and report. An empty roles table
		shows the workspace to every desk user, with links into pages that refuse them."""
		page_roles = set()
		for item in fixture(SIDEBAR_FILE)["items"]:
			if item.get("link_type") in ("Page", "Report"):
				doc = frappe.get_doc(item["link_type"], item["link_to"])
				page_roles |= {row.role for row in doc.roles}
		self.assertEqual(set(workspace.WORKSPACE_ROLES), page_roles)
		self.assertEqual({r["role"] for r in fixture(WORKSPACE_FILE)["roles"]}, page_roles)
		self.assertEqual({r.role for r in frappe.get_doc("Workspace", workspace.WORKSPACE).roles}, page_roles)

	def test_a_missing_workspace_role_comes_back_and_an_admin_role_stays(self):
		"""The workspace file is not imported on a site that saved the workspace, so the roles come
		from code. A role that an admin added stays. Nothing changes when no role is missing."""
		ws = frappe.get_doc("Workspace", workspace.WORKSPACE)
		ws.set("roles", [{"role": "Accounts Manager"}, {"role": "Auditor"}])
		self.assertTrue(workspace.add_workspace_roles(ws))
		self.assertEqual({r.role for r in ws.roles}, {*workspace.WORKSPACE_ROLES, "Auditor"})
		self.assertFalse(workspace.add_workspace_roles(ws))

	def test_the_setup_alert_turns_green_when_setup_is_done_and_never_disappears(self):
		"""Blue "Set up" until a connection has a finished setup, then green "Review configuration".
		The banner keeps the way back in, and it does not keep asking."""
		block = frappe.get_doc("Custom HTML Block", workspace.ALERT_BLOCK)
		self.assertIn('data-qbo-setup-alert="pending"', block.html)
		self.assertIn('data-qbo-setup-alert="done"', block.html)
		self.assertIn("var(--surface-blue-2)", block.html)
		self.assertIn("var(--surface-green-2)", block.html)
		self.assertIn("QuickBooks Integration is set up", block.html)
		self.assertIn("Review configuration", block.html)
		self.assertIn('status.any_complete ? "done" : "pending"', block.script)
		self.assertNotIn("status.any_complete) return", block.script)
		# Edit is the button on the summary; the link opens a read.
		self.assertNotIn("Edit configuration", block.html)

	def test_the_setup_alert_is_translated(self):
		"""Every visible string of a Custom HTML Block goes through __() in its script."""
		for name in (workspace.ALERT_BLOCK,):
			block = frappe.get_doc("Custom HTML Block", name)
			self.assertIn("data-label=", block.html, name)
			self.assertIn("__(node.dataset.label)", block.script, name)

	def test_the_alert_uses_theme_role_tokens(self):
		"""Raw palette steps do not invert in dark mode."""
		html = workspace.ALERT_HTML
		self.assertNotRegex(html, r"--(blue|green)-\d{2,3}\b")
		self.assertNotRegex(html, r"#[0-9a-fA-F]{3,6}\b")

	# ------------------------------------------------------------ custom fields

	def test_no_custom_field_prints_on_a_customer_document(self):
		"""The standard print format prints each field with a value. A QuickBooks ID or sync status
		is internal detail."""
		fields = get_custom_fields()
		for doctype in SYNCED_DOCTYPES:
			for field in fields[doctype]:
				if field["fieldtype"] != "Column Break":
					self.assertTrue(field.get("print_hide"), (doctype, field["fieldname"]))

	def test_the_form_shows_the_sync_status_once_in_the_sidebar_row(self):
		"""The status, its reason, and its time are copies of the record map. The sidebar row shows
		them, so the form hides the copies. The keys that a user may look up stay visible."""
		fields = {f["fieldname"]: f for f in get_custom_fields()["Sales Invoice"]}
		for name in ("qbo_sync_status", "qbo_sync_reason", "qbo_last_synced"):
			self.assertTrue(fields[name].get("hidden"), name)
		for name in ("qbo_connection", "qbo_id", "qbo_doc_number"):
			self.assertFalse(fields[name].get("hidden"), name)

	def test_the_parent_customer_is_read_only_and_shows_only_on_a_sub_customer(self):
		"""Only the inbound mapping writes the field. An editable box that nothing reads does nothing,
		and an empty one on every customer is noise."""
		(field,) = MASTER_FIELDS["Customer"]
		self.assertTrue(field["read_only"])
		self.assertEqual(field["depends_on"], "eval:doc.qbo_parent_customer")

	# ------------------------------------------------------------ QuickBooks Connection form

	def test_the_tax_tab_shows_only_where_taxjar_is_installed(self):
		"""SPEC 7.2: the TaxJar rules show only for a US company with TaxJar installed."""
		fields = {
			f["fieldname"]: f for f in fixture(f"{CONNECTION_DIR}/quickbooks_connection.json")["fields"]
		}
		depends_on = fields["tax_tab"]["depends_on"]
		self.assertIn("doc.__onload.taxjar_installed", depends_on)
		self.assertIn("doc.country", depends_on)
		connection = make_connection("9800000000002401")
		connection.run_method("onload")
		self.assertIn("taxjar_installed", connection.get_onload())

	def test_a_field_that_nothing_writes_is_hidden(self):
		"""Setup Step was never written: an empty read-only box on the Mode tab."""
		fields = {
			f["fieldname"]: f for f in fixture(f"{CONNECTION_DIR}/quickbooks_connection.json")["fields"]
		}
		self.assertTrue(fields["setup_step"].get("hidden"))
		code = [p for p in APP.rglob("*.py") if "tests" not in p.parts and p.name != "__init__.py"]
		self.assertFalse(any("setup_step" in p.read_text() for p in code))

	def test_a_reader_gets_no_secret_hints(self):
		"""Only the role that can change a secret sees its masked hint."""
		connection = make_connection("9800000000002402")
		self.assertTrue(connection.get_secret_hints()["client_secret"].startswith("****"))
		ensure_user("qms-shell-reader@example.com", ["Accounts Manager"])
		with set_user("qms-shell-reader@example.com"):
			self.assertEqual(frappe.get_doc("QuickBooks Connection", connection.name).get_secret_hints(), {})
		self.assertIn('if (frm.is_new() || !frm.has_perm("write")) return;', source(CONNECTION_JS))

	def test_the_connection_intro_changes_with_the_setup_state(self):
		"""A finished setup gets a green "Review configuration", not "Continue the guided setup". A
		link to the setup page goes only to a user who can open it. The intro names no step list
		that can go stale."""
		js = source(CONNECTION_JS)
		self.assertIn('if (doc.setup_complete) return [__("QuickBooks Integration is set up.")', js)
		self.assertIn('setup(__("Review configuration")), "green"]', js)
		self.assertIn("if (!writer) return", js)
		self.assertIn("escape_html(doc.last_error)", js)
		self.assertNotIn("connect, company, dates, readiness, and mapping", js)
		# The arrow is markup, outside the translated text.
		self.assertNotRegex(js, r'__\("[^"]*→')

	def test_a_fix_that_needs_consent_opens_the_connect_step(self):
		"""Reconnect Needed and a failed sign-in link to the exact step that fixes them."""
		js = source(CONNECTION_JS)
		self.assertIn('setup(__("Connect again"), "connect"), "red"]', js)
		self.assertIn('setup(__("Connect again"), "connect"), "orange"]', js)
		self.assertIn("&step=${step}", js)
		self.assertNotIn("Edit configuration", js)

	# ------------------------------------------------------------ document status row

	def test_retry_shows_only_where_it_can_work(self):
		"""No disabled Retry on every synced document. A failed record that this user cannot retry
		says who can in the hover card."""
		js = source(BADGE_JS)
		self.assertIn('sync.can_retry) frm.add_custom_button(__("Retry QuickBooks Sync")', js)
		self.assertNotIn('addClass("disabled")', js)
		self.assertIn('__("A QuickBooks Manager can try it again.")', js)
		self.assertIn('frappe.model.can_read("QuickBooks API Log")', js)

	def test_the_toolbar_has_no_menu_of_one(self):
		"""Retry is one plain button on a failed record. The log link sits in the hover card, so the
		form gets no "QuickBooks" toolbar group with a single item."""
		js = source(BADGE_JS)
		self.assertNotIn("group)", js)
		self.assertNotIn('__("View Log")', js)

	def test_the_quickbooks_tab_comes_after_the_document_tabs(self):
		"""With no anchor, Frappe puts the QuickBooks fields first, before the document's own first
		fields (supplier, dates). The tab goes after the last tab of the document, before a final
		Connections tab."""
		from quickbooks_integration.setup.custom_fields import FIELD_NAMES

		for doctype in SYNCED_DOCTYPES:
			fields = get_custom_fields()[doctype]
			anchor = fields[0]["insert_after"]
			self.assertTrue(anchor, doctype)
			self.assertNotIn(anchor, FIELD_NAMES)
			meta = frappe.get_meta(doctype)
			names = [df.fieldname for df in meta.fields]
			self.assertEqual(names.index("qbo_section"), names.index(anchor) + 1, doctype)
			self.assertEqual(meta.get_field("qbo_section").fieldtype, "Tab Break")

	def test_the_badge_draws_the_label_and_colour_of_the_server(self):
		"""One renderer: the server picks the word and the colour (also "Not sent", orange), and the
		badge draws them as they are. frappe.ui.badge maps orange to amber."""
		self.assertIn("frappe.ui.badge({ label: sync.label, theme: sync.theme })", source(BADGE_JS))

	def test_the_synced_caption_is_never_blank(self):
		"""prettyDate gives "" for a time ahead of the browser clock; the caption falls back to the
		date and time."""
		js = source(BADGE_JS)
		self.assertIn('__("Synced on {0}", [frappe.datetime.str_to_user(last_synced)])', js)

	def test_an_unreadable_status_draws_no_row(self):
		"""A failed status call draws nothing, not a guess."""
		self.assertIn(".catch(() => null)", source(BADGE_JS))

	def test_a_queued_retry_is_a_blue_toast(self):
		"""Blue for queued work, never green before the result."""
		self.assertIn('type: "info"', source(BADGE_JS))

	def test_no_native_title_tooltip_in_the_desk_scripts(self):
		"""A native title tooltip does not open on focus and does not match the desk. Use the desk
		tooltip or the hover card."""
		for relative in DESK_JS:
			# A dialog title (msgprint) is fine; a title attribute on an element is not.
			self.assertIsNone(re.search(r"""attr\(\s*\{?\s*["']?title""", source(relative)), relative)
			self.assertNotIn(" title=", source(relative), relative)
		self.assertNotIn(" title=", workspace.ALERT_HTML)

	def test_an_api_log_is_a_read_only_record(self):
		"""Visual polish W-21, W-22, W-24: every field of an API log is read-only, the bodies are JSON
		code, an empty Error does not show, and section titles use sentence case for "and"."""
		meta = frappe.get_meta("QuickBooks API Log")
		for df in meta.fields:
			if df.fieldtype not in ("Section Break", "Column Break"):
				self.assertTrue(df.read_only, df.fieldname)
		for fieldname in ("request", "response"):
			self.assertEqual(
				(meta.get_field(fieldname).fieldtype, meta.get_field(fieldname).options), ("Code", "JSON")
			)
		self.assertEqual(meta.get_field("error").depends_on, "eval:doc.error")
		self.assertEqual(meta.get_field("al_body_section").label, "Request and Response")
		# The list leads with the connection (owner decision of 14 Dec 2026); the entity is a column.
		self.assertEqual(meta.title_field, "connection")
		self.assertTrue(meta.get_field("entity").in_list_view)
