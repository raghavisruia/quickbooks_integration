"""The QuickBooks workspace and sidebar (Phase 13, wireframe W9).

The workspace has three cards (Sync, Reports, Other) and, above them, a blue alert "Set up
QuickBooks Integration · Go to guided setup →". The alert is a Custom HTML Block. Its script hides
it once a connection has a finished setup. The app keeps the block and its place in the workspace
on each install, migrate, and save of the workspace.
"""

import frappe

WORKSPACE = "QuickBooks"
SIDEBAR = "QuickBooks"
ALERT_BLOCK = "QuickBooks Guided Setup Alert"
ALERT_ID = "qbo_guided_setup_alert"
SETUP_ROUTE = "/desk/quickbooks/quickbooks-setup"

ALERT_HTML = f"""
<div data-qbo-setup-alert style="
	display: none;
	align-items: flex-start;
	gap: 12px;
	width: 100%;
	box-sizing: border-box;
	padding: 14px 16px;
	background: var(--surface-blue-2);
	border-radius: var(--radius-md);
">
	<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--ink-blue-6)"
		stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
		style="flex-shrink: 0; margin-top: 1px;">
		<circle cx="12" cy="12" r="10" />
		<path d="M12 16v-4" />
		<path d="M12 8h.01" />
	</svg>
	<div>
		<div style="font-weight: 600; font-size: 13px; color: var(--ink-gray-9);">
			Set up QuickBooks Integration
		</div>
		<div style="font-size: 13px; margin-top: 2px;">
			<a href="{SETUP_ROUTE}" style="color: var(--ink-blue-7); font-weight: 500;">
				Go to guided setup &rarr;
			</a>
		</div>
	</div>
</div>
""".strip()

ALERT_ROLES = ("System Manager", "QuickBooks Manager")
# The alert starts hidden. It shows to a user who can open the setup page while no connection has a
# finished setup (P13-S03); a set-up site never sees it flash (round 1 of phase 13).
ALERT_SCRIPT = """
frappe
	.xcall("quickbooks_integration.quickbooks_integration.page.quickbooks_setup.quickbooks_setup.get_setup_status")
	.then(function (status) {
		if (!status || !status.can_setup || status.any_complete) return;
		var alert = root_element.querySelector("[data-qbo-setup-alert]");
		if (!alert) return;
		alert.style.display = "flex";
		// The link is in a shadow root, so the desk router does not see it: route without a reload.
		var link = alert.querySelector("a");
		if (link) link.addEventListener("click", function (e) {
			// A click with a modifier key opens a new tab, as a link does.
			if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return;
			e.preventDefault();
			frappe.set_route("quickbooks-setup");
		});
	})
	.catch(function () {});
""".strip()


def setup_workspace() -> None:
	"""The alert block and its place in the workspace. Each part runs again safely."""
	ensure_alert_block()
	if frappe.db.exists("Workspace", WORKSPACE):
		ws = frappe.get_doc("Workspace", WORKSPACE)
		if splice_alert(ws):
			ws.save(ignore_permissions=True)


def ensure_alert_block() -> None:
	# The roles that can open the setup page: other users get no block and no server call (round 2).
	roles = [{"role": role} for role in ALERT_ROLES]
	if frappe.db.exists("Custom HTML Block", ALERT_BLOCK):
		block = frappe.get_doc("Custom HTML Block", ALERT_BLOCK)
		has_roles = {row.role for row in block.roles} == set(ALERT_ROLES)
		if block.html != ALERT_HTML or block.script != ALERT_SCRIPT or not has_roles:
			block.html, block.script = ALERT_HTML, ALERT_SCRIPT
			block.set("roles", roles)
			block.save(ignore_permissions=True)
		return
	frappe.get_doc(
		{
			"doctype": "Custom HTML Block",
			"name": ALERT_BLOCK,
			"html": ALERT_HTML,
			"script": ALERT_SCRIPT,
			"private": 0,
			"roles": roles,
		}
	).insert(ignore_permissions=True)


def splice_alert(ws) -> bool:
	"""Put the alert first in the workspace content, full width. Return True when it changed."""
	dirty = False
	if not any(row.custom_block_name == ALERT_BLOCK for row in ws.custom_blocks or []):
		ws.append("custom_blocks", {"custom_block_name": ALERT_BLOCK, "label": ALERT_BLOCK})
		dirty = True
	original = frappe.parse_json(ws.content or "[]")
	rest = [
		block
		for block in original
		if not (
			block.get("type") == "custom_block"
			and (block.get("data") or {}).get("custom_block_name") == ALERT_BLOCK
		)
	]
	content = [
		{"id": ALERT_ID, "type": "custom_block", "data": {"custom_block_name": ALERT_BLOCK, "col": 12}},
		*rest,
	]
	if content != original:
		ws.content = frappe.as_json(content)
		dirty = True
	return dirty


def keep_alert(doc, method=None) -> None:
	"""Workspace `validate`: a save from the desk editor keeps the alert in place."""
	if doc.name != WORKSPACE:
		return
	ensure_alert_block()
	splice_alert(doc)


def reload_sidebar_and_workspace() -> None:
	"""Import the sidebar and the workspace files again, also on a site that has an older copy with
	a newer date (P13-S04). Then put the alert in."""
	frappe.reload_doc("quickbooks_integration", "sidebar", "quickbooks", force=True)
	frappe.reload_doc("quickbooks_integration", "workspace", "quickbooks", force=True)
	setup_workspace()


def remove_workspace_parts() -> None:
	frappe.delete_doc("Custom HTML Block", ALERT_BLOCK, ignore_missing=True, force=True)
