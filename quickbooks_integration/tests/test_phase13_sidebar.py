"""Phase 13: the sidebar, the workspace, the patch, and the docs (P13-S01 to P13-S06)."""

import json
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.patches.v1 import update_sidebar_and_workspace
from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import workspace
from quickbooks_integration.tests.utils import ensure_user, make_connection

APP = Path(frappe.get_app_path("quickbooks_integration"))
# The grouped sidebar of 14 Dec 2026, in the layout of the TaxJar app: Home, then the groups Manage,
# Reports and Other, the same as the workspace cards. "Other" has the raw lists and starts closed.
W9 = [
	("Link", "Home"),
	("Section Break", "Manage"),
	("Link", "Connections"),
	("Link", "Exceptions"),
	("Section Break", "Reports"),
	("Link", "Activity"),
	("Link", "Reconciliation"),
	("Section Break", "Other"),
	("Link", "API Logs"),
	("Link", "Sync Runs"),
	("Link", "Webhook Events"),
]
ICONS = {"Home": "house", "Manage": "settings", "Reports": "file-text", "Other": "ellipsis"}
PAGES = {
	"Connections": "quickbooks-setup",
	"Activity": "quickbooks-sync-monitor",
	"Exceptions": "quickbooks-review",
	"Reconciliation": "quickbooks-books-check",
}
REMOVED = (
	"QuickBooks Record Map",
	"QuickBooks Sync Run",
	"QuickBooks Review Item",
	"QuickBooks Tax Map",
	"QuickBooks Webhook Event",
	"QuickBooks Connection",
	"QuickBooks API Log",
)


def sidebar_rows() -> list:
	return frappe.get_all(
		"Sidebar Item",
		filters={"parent": workspace.SIDEBAR},
		fields=["type", "label", "keep_closed", "link_to"],
		order_by="idx asc",
	)


def source(relative: str) -> str:
	return (APP / relative).read_text()


class TestPhase13Sidebar(IntegrationTestCase):
	def test_p13_s01_the_sidebar_has_the_groups_and_links_of_w9_in_order(self):
		"""P13-S01: the sidebar of the site and the file both have exactly the groups and links of W9."""
		self.assertEqual([(r.type, r.label) for r in sidebar_rows()], W9)
		items = json.loads(source("quickbooks_integration/sidebar/quickbooks/quickbooks.json"))["items"]
		self.assertEqual([(i["type"], i["label"]) for i in items], W9)
		for item in items:
			self.assertEqual(item.get("icon"), ICONS.get(item["label"]), item["label"])
		links = {r.label: r.link_to for r in sidebar_rows() if r.type == "Link"}
		for label, route in PAGES.items():
			self.assertEqual(links[label], route)
			# The label is the title of the page, so the sidebar and the page head agree.
			self.assertEqual(frappe.db.get_value("Page", route, "title"), label)
		# The raw lists are only in "Other".
		other = [r.label for r in sidebar_rows()][[r.label for r in sidebar_rows()].index("Other") + 1 :]
		self.assertEqual(other, ["API Logs", "Sync Runs", "Webhook Events"])

	def test_p13_s02_other_is_closed_and_closes_again_after_its_pages(self):
		"""P13-S02: "Other" is the one group marked closed; the desk script closes it again when the
		route leaves its pages; a click that opens it lasts while the route stays. The screen check proves the browser part."""
		closed = [r.label for r in sidebar_rows() if r.keep_closed]
		self.assertEqual(closed, ["Other"])
		hooks = frappe.get_hooks("app_include_js", app_name="quickbooks_integration")
		self.assertIn("/assets/quickbooks_integration/js/desk_sidebar.js", hooks)
		js = source("public/js/desk_sidebar.js")
		self.assertIn("sidebar_class.prototype.highlight_active_item = function", js)
		# Round 2: a group off its pages always closes; an opening click lasts while the route stays.
		self.assertIn("if (qbs_holds_current_page(section)) return;", js)
		self.assertIn("section.close();", js)

	def test_p13_s03_the_workspace_shows_the_setup_alert_until_a_setup_is_complete(self):
		"""P13-S03: the workspace starts with the alert block, full width; the status method tells the
		alert to change to its green state once a connection has a finished setup."""
		ws = frappe.get_doc("Workspace", workspace.WORKSPACE)
		first = json.loads(ws.content)[0]
		self.assertEqual(
			(first["type"], first["data"]["custom_block_name"], first["data"]["col"]),
			("custom_block", workspace.ALERT_BLOCK, 12),
		)
		# The three standard link cards of the desk follow, a third of the width each, as on the
		# TaxJar workspace. The custom cards block of phase 13 is gone.
		cards = [(b["type"], b["data"]["card_name"], b["data"]["col"]) for b in json.loads(ws.content)[1 : 1 + len(workspace.CARDS)]]
		self.assertEqual(cards, [("card", name, 4) for name in workspace.CARDS])
		self.assertFalse(frappe.db.exists("Custom HTML Block", workspace.OLD_CARDS_BLOCK))
		links = {(l.type, l.label) for l in ws.links}
		for title in workspace.CARDS:
			self.assertIn(("Card Break", title), links)
		for title in PAGES:
			self.assertIn(("Link", title), links)
		# Only the card "Other" has raw lists.
		card, in_other = None, []
		for row in ws.links:
			card = row.label if row.type == "Card Break" else card
			if row.link_type == "DocType":
				in_other.append(card)
		self.assertEqual(set(in_other), {"Other"})
		block = frappe.get_doc("Custom HTML Block", workspace.ALERT_BLOCK)
		self.assertIn("Set up QuickBooks Integration", block.html)
		self.assertIn("Go to guided setup", block.html)
		self.assertIn("status.any_complete", block.script)
		# Both states start invisible in one slot, so the cards do not move when one shows (W-06).
		self.assertIn("visibility: hidden;", block.html, "the alert starts hidden")
		self.assertIn("grid-area: 1 / 1;", block.html)
		self.assertIn("status.can_setup", block.script)
		# Only the roles that can open the setup page get the block; a migrate puts them back.
		self.assertEqual({r.role for r in block.roles}, set(workspace.ALERT_ROLES))
		frappe.db.delete("Has Role", {"parenttype": "Custom HTML Block", "parent": workspace.ALERT_BLOCK})
		workspace.ensure_alert_block()
		block = frappe.get_doc("Custom HTML Block", workspace.ALERT_BLOCK)
		self.assertEqual({r.role for r in block.roles}, set(workspace.ALERT_ROLES))
		frappe.db.set_value("QuickBooks Connection", {"setup_complete": 1}, "setup_complete", 0)
		self.assertEqual(page.get_setup_status(), {"can_setup": True, "any_complete": False})
		# A connection of the test with a finished setup (round 1 of phase 13).
		connection = make_connection("9800000000001301")
		frappe.db.set_value("QuickBooks Connection", connection.name, "setup_complete", 1)
		self.assertEqual(page.get_setup_status(), {"can_setup": True, "any_complete": True})
		# A user who cannot open the setup page gets no alert.
		ensure_user("qms-p13-reader@example.com", ["Accounts User"])
		with set_user("qms-p13-reader@example.com"):
			self.assertEqual(page.get_setup_status(), {"can_setup": False, "any_complete": False})

	def test_p13_s04_the_patch_updates_an_old_sidebar_and_workspace_and_runs_again_safely(self):
		"""P13-S04: a site from before phase 13 has the old sidebar (Tracking, Connections, and the
		other records), the old workspace, and no alert block. The patch brings it to W9; a second run
		changes nothing. Direct writes: a save of a standard record in developer mode writes its file."""
		frappe.db.delete("Sidebar Item", {"parent": workspace.SIDEBAR})
		old = [
			("Link", "Home", 0),
			("Section Break", "Setup", 0),
			("Link", "QuickBooks Setup", 1),
			("Link", "Connections", 1),
		]
		old += [("Section Break", "Tracking", 0), ("Link", "Record Map", 1), ("Link", "Sync Runs", 1)]
		for idx, (kind, label, child) in enumerate(old, 1):
			frappe.get_doc(
				{
					"doctype": "Sidebar Item",
					"parent": workspace.SIDEBAR,
					"parenttype": "Sidebar",
					"parentfield": "items",
					"idx": idx,
					"type": kind,
					"label": label,
					"child": child,
				}
			).db_insert()
		frappe.db.delete(
			"Custom HTML Block", {"name": ("in", [workspace.ALERT_BLOCK, workspace.OLD_CARDS_BLOCK])}
		)
		frappe.db.delete("Workspace Custom Block", {"parent": workspace.WORKSPACE})
		tracking = json.dumps(
			[{"id": "card_tracking", "type": "card", "data": {"card_name": "Tracking", "col": 4}}]
		)
		frappe.db.set_value(
			"Workspace",
			workspace.WORKSPACE,
			{"content": tracking, "modified": "2030-01-01 00:00:00"},
			update_modified=False,
		)
		frappe.db.set_value(
			"Sidebar", workspace.SIDEBAR, "modified", "2030-01-01 00:00:00", update_modified=False
		)
		update_sidebar_and_workspace.execute()
		self.assertEqual([(r.type, r.label) for r in sidebar_rows()], W9)
		self.assertTrue(frappe.db.exists("Custom HTML Block", workspace.ALERT_BLOCK))
		self.assertFalse(frappe.db.exists("Custom HTML Block", workspace.OLD_CARDS_BLOCK))
		ws = frappe.get_doc("Workspace", workspace.WORKSPACE)
		self.assertEqual(json.loads(ws.content)[0]["data"]["custom_block_name"], workspace.ALERT_BLOCK)
		content = ws.content
		update_sidebar_and_workspace.execute()
		ws = frappe.get_doc("Workspace", workspace.WORKSPACE)
		self.assertEqual(ws.content, content)
		self.assertEqual(sum(1 for b in json.loads(ws.content) if b["type"] == "custom_block"), 1)
		self.assertEqual([b["data"]["card_name"] for b in json.loads(ws.content) if b["type"] == "card"], list(workspace.CARDS))
		self.assertEqual(sum(1 for r in ws.custom_blocks if r.custom_block_name == workspace.ALERT_BLOCK), 1)
		self.assertEqual([(r.type, r.label) for r in sidebar_rows()], W9)

	def test_p13_s04_b_splice_puts_the_alert_first_and_the_cards_after_it(self):
		"""P13-S04: content with the cards, the old cards block and the alert in the wrong place gets
		the alert first, the three link cards next, and no old cards block; a second run changes
		nothing."""
		ws = frappe.get_doc("Workspace", workspace.WORKSPACE)
		ws.set("custom_blocks", [])
		other = {"id": "x_header", "type": "header", "data": {"text": "Notes", "col": 12}}
		old = [
			{"id": f"card_{n}", "type": "card", "data": {"card_name": n, "col": 4}}
			for n in ("Sync", "Reports", "Other")
		]
		alert = {
			"id": "a",
			"type": "custom_block",
			"data": {"custom_block_name": workspace.ALERT_BLOCK, "col": 6},
		}
		old_block = {"id": "c", "type": "custom_block", "data": {"custom_block_name": workspace.OLD_CARDS_BLOCK, "col": 12}}
		ws.append("custom_blocks", {"custom_block_name": workspace.ALERT_BLOCK, "label": "x"})
		ws.content = json.dumps([*old, other, alert, old_block])
		self.assertTrue(workspace.splice_alert(ws))
		content = json.loads(ws.content)
		self.assertEqual(content[0]["data"]["custom_block_name"], workspace.ALERT_BLOCK)
		cards = len(workspace.CARDS)
		self.assertEqual([(b["type"], b["data"]["card_name"]) for b in content[1 : 1 + cards]], [("card", n) for n in workspace.CARDS])
		# The cards of phase 13 go.
		self.assertEqual(content[1 + cards :], [other])
		self.assertEqual([r.custom_block_name for r in ws.custom_blocks], [workspace.ALERT_BLOCK])
		self.assertFalse(workspace.splice_alert(ws))

	def test_p13_s05_the_docs_name_each_wizard_step_as_the_ui_does(self):
		"""P13-S05: docs/setup-wizard.md has a heading for each step, with the caption that the page
		shows, and getting-started.md names each step."""
		from quickbooks_integration.setup.step_list import step_list

		docs = APP.parent / "docs"
		wizard = (docs / "setup-wizard.md").read_text()
		headings = {line.lstrip("#").strip() for line in wizard.splitlines() if line.startswith("#")}
		start = (docs / "getting-started.md").read_text()
		for step in step_list():
			self.assertIn(step["label"], headings, step["label"])
			self.assertIn(step["label"], start, step["label"])

	def test_p13_s06_the_removed_doctypes_stay_reachable_by_search_and_by_page_links(self):
		"""P13-S06: the raw records stay in search (a normal doctype that a QuickBooks Manager can
		read). The Activity page has no menu since 14 Dec 2026, so API Logs, Sync Runs and Webhook
		Events are in the sidebar group Other."""
		for doctype in REMOVED:
			meta = frappe.get_meta(doctype)
			self.assertFalse(meta.istable or meta.issingle, doctype)
			self.assertIn("QuickBooks Manager", {p.role for p in meta.permissions if p.read}, doctype)
		links = {r.link_to for r in sidebar_rows() if r.type == "Link"}
		for doctype in ("QuickBooks API Log", "QuickBooks Sync Run", "QuickBooks Webhook Event"):
			self.assertIn(doctype, links)
