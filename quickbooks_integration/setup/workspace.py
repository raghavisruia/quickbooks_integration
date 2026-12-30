"""The QuickBooks workspace and sidebar (Phase 13, wireframe W9).

The workspace has three standard link cards (Manage, Reports, Other), as the TaxJar workspace has, and, above them, the setup alert: blue "Set
up QuickBooks Integration · Go to guided setup →" until a connection has a finished setup, then
green "QuickBooks Integration is set up · Review configuration →". The alert is a Custom HTML
Block. The app keeps the blocks, their place in the workspace, and the workspace roles on each
install, migrate, and save of the workspace.
"""

import frappe

WORKSPACE = "QuickBooks"
SIDEBAR = "QuickBooks"
ALERT_BLOCK = "QuickBooks Guided Setup Alert"
ALERT_ID = "qbo_guided_setup_alert"
SETUP_ROUTE = "/desk/quickbooks/quickbooks-setup"

# The two states of the alert: blue while no connection has a finished setup, green after. The
# green state keeps the way back in. Its link says "Review" because the setup page opens on the
# summary, which is a read.
ALERT_STATES = (
	("pending", "blue", "Set up QuickBooks Integration", "Go to guided setup"),
	("done", "green", "QuickBooks Integration is set up", "Review configuration"),
)
ALERT_ICONS = {
	# Lucide "info" and "circle-check". The block renders in a shadow root, where the sprite of the
	# desk does not resolve, so the paths are inline.
	"blue": '<circle cx="12" cy="12" r="10" /><path d="M12 16v-4" /><path d="M12 8h.01" />',
	"green": '<circle cx="12" cy="12" r="10" /><path d="m9 12 2 2 4-4" />',
}


def alert_state_html(state: str, theme: str, title: str, action: str) -> str:
	# The banner has the size, the type and the link style of the TaxJar banner: 14px by 16px of
	# padding, the medium radius, 13px text, and a plain underline on the link. Both states take the
	# same grid cell and start invisible: the slot keeps its height while the status loads, and the
	# cards below do not move.
	return f"""
<div data-qbo-setup-alert="{state}" style="
	grid-area: 1 / 1;
	visibility: hidden;
	display: flex;
	align-items: flex-start;
	gap: 12px;
	width: 100%;
	box-sizing: border-box;
	padding: 14px 16px;
	background: var(--surface-{theme}-2);
	border-radius: var(--radius-md);
">
	<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--ink-{theme}-6)"
		stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
		style="flex-shrink: 0; margin-top: 1px;">
		{ALERT_ICONS[theme]}
	</svg>
	<div>
		<div data-label="{title}" style="font-weight: 600; font-size: 13px; color: var(--ink-gray-9);">{title}</div>
		<div style="font-size: 13px; color: var(--ink-gray-6); margin-top: 2px;">
			<a href="{SETUP_ROUTE}" style="color: var(--ink-{theme}-7); font-weight: 500;"><span data-label="{action}">{action}</span> &rarr;</a>
		</div>
	</div>
</div>""".strip()


ALERT_HTML = (
	'<div data-qbo-setup-alert-slot style="display: grid;">\n'
	+ "\n".join(alert_state_html(*state) for state in ALERT_STATES)
	+ "\n</div>"
)

ALERT_ROLES = ("System Manager", "QuickBooks Manager")
# Both states start invisible in one slot of their height. The desk boot data carries the status
# (`extend_bootinfo`), so the alert shows at once, with no wait for a server call. The script then asks
# the server for the newest status, because a setup can finish after the desk loaded. With no status
# for this user, the slot closes. A user who cannot open the setup page gets no block at all (the block
# roles).
ALERT_SCRIPT = """
var METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_setup.quickbooks_setup.get_setup_status";
var slot = root_element.querySelector("[data-qbo-setup-alert-slot]");

function show(status) {
	var state = status && status.can_setup ? (status.any_complete ? "done" : "pending") : null;
	var alert = state && root_element.querySelector('[data-qbo-setup-alert="' + state + '"]');
	root_element.querySelectorAll("[data-qbo-setup-alert]").forEach(function (node) {
		node.style.display = node === alert ? "flex" : "none";
	});
	if (slot) slot.style.display = alert ? "grid" : "none";
	if (!alert) return;
	alert.querySelectorAll("[data-label]").forEach(function (node) {
		node.textContent = __(node.dataset.label);
	});
	alert.style.visibility = "visible";
	// The link is in a shadow root, so the desk router does not see it: route without a reload.
	var link = alert.querySelector("a");
	if (link && !link.dataset.routed) {
		link.dataset.routed = "1";
		link.addEventListener("click", function (e) {
			// A click with a modifier key opens a new tab, as a link does.
			if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return;
			e.preventDefault();
			frappe.set_route("quickbooks-setup");
		});
	}
}

var booted = frappe.boot && frappe.boot.quickbooks_setup_status;
if (booted) show(booted);
frappe
	.xcall(METHOD)
	.then(function (status) {
		if (frappe.boot) frappe.boot.quickbooks_setup_status = status;
		show(status);
	})
	.catch(function () {
		if (!booted) show(null);
	});
""".strip()


def extend_bootinfo(bootinfo) -> None:
	"""Desk boot: the setup status for the workspace alert, so the alert needs no server call to show."""
	if frappe.session.user == "Guest" or not set(ALERT_ROLES) & set(frappe.get_roles()):
		return
	from quickbooks_integration.quickbooks_integration.page.quickbooks_setup.quickbooks_setup import (
		get_setup_status,
	)

	try:
		bootinfo.quickbooks_setup_status = get_setup_status()
	except Exception:
		# The boot of the desk must not fail for the alert. The script asks the server instead.
		frappe.log_error(title="QuickBooks setup status for the desk boot")


# The custom cards block of phase 13. The workspace now uses the standard link cards of the desk, as
# the TaxJar workspace does, so migrate removes the old block.
OLD_CARDS_BLOCK = "QuickBooks Workspace Cards"
CARDS_ROLES = ("System Manager", "QuickBooks Manager", "Accounts Manager")
# The roles of the workspace: the roles of its pages. Each can read the data of those pages.
WORKSPACE_ROLES = CARDS_ROLES
# The link cards, in the order of the workspace, with their block ids. Their links are in the
# workspace file. "Other" has the raw lists: API logs, sync runs and webhook events.
CARDS = {"Manage": "qbo_card_manage", "Reports": "qbo_card_reports", "Other": "qbo_card_other"}
# The cards of earlier versions. A migrate removes them from the workspace.
OLD_CARDS = ("Sync", "Setup", "Report", "Daily work", "Setup & checks")


def ensure_blocks() -> None:
	"""The alert block with its content and roles. The old custom cards block goes."""
	ensure_alert_block()
	frappe.delete_doc("Custom HTML Block", OLD_CARDS_BLOCK, ignore_missing=True, force=True)


def setup_workspace() -> None:
	"""The alert block and its place in the workspace. Each part runs again safely."""
	ensure_blocks()
	if frappe.db.exists("Workspace", WORKSPACE):
		ws = frappe.get_doc("Workspace", WORKSPACE)
		# Both run: `or` would skip the roles when the splice changed something.
		changed = [splice_alert(ws), add_workspace_roles(ws)]
		if any(changed):
			ws.save(ignore_permissions=True)


def add_workspace_roles(ws) -> bool:
	"""Add each missing role of WORKSPACE_ROLES, and keep the roles that an admin added. The site
	imports the workspace file only when the file is newer, and each save of the workspace makes the
	site copy newer. So the roles come from code, not only from the file. With no roles, every desk
	user sees the workspace, and its links open pages that refuse them."""
	present = {row.role for row in ws.roles or []}
	missing = [role for role in WORKSPACE_ROLES if role not in present]
	for role in missing:
		ws.append("roles", {"role": role})
	return bool(missing)


def ensure_block(name: str, html: str, script: str, roles: tuple, style: str = "") -> None:
	"""Create a Custom HTML Block, or bring its content and roles back to these values."""
	rows = [{"role": role} for role in roles]
	if frappe.db.exists("Custom HTML Block", name):
		block = frappe.get_doc("Custom HTML Block", name)
		same = (block.html, block.script, block.style or "") == (html, script, style)
		if not same or {row.role for row in block.roles} != set(roles):
			block.update({"html": html, "script": script, "style": style})
			block.set("roles", rows)
			block.save(ignore_permissions=True)
		return
	frappe.get_doc(
		{
			"doctype": "Custom HTML Block",
			"name": name,
			"html": html,
			"script": script,
			"style": style,
			"private": 0,
			"roles": rows,
		}
	).insert(ignore_permissions=True)


def ensure_alert_block() -> None:
	# The roles that can open the setup page: other users get no block and no server call (round 2).
	ensure_block(ALERT_BLOCK, ALERT_HTML, ALERT_SCRIPT, ALERT_ROLES)


def splice_alert(ws) -> bool:
	"""Put the alert first, full width, and then the link cards, a third of the width each.
	The old custom cards block goes. Return True when anything changed."""
	dirty = False
	kept = [row for row in ws.custom_blocks or [] if row.custom_block_name != OLD_CARDS_BLOCK]
	if len(kept) != len(ws.custom_blocks or []):
		ws.set("custom_blocks", kept)
		dirty = True
	if not any(row.custom_block_name == ALERT_BLOCK for row in ws.custom_blocks or []):
		ws.append("custom_blocks", {"custom_block_name": ALERT_BLOCK, "label": ALERT_BLOCK})
		dirty = True
	original = frappe.parse_json(ws.content or "[]")
	ours = (ALERT_BLOCK, OLD_CARDS_BLOCK)
	rest = [
		block
		for block in original
		if not (
			block.get("type") == "custom_block" and (block.get("data") or {}).get("custom_block_name") in ours
		)
		and not (block.get("type") == "card" and (block.get("data") or {}).get("card_name") in (*CARDS, *OLD_CARDS))
	]
	content = [
		{"id": ALERT_ID, "type": "custom_block", "data": {"custom_block_name": ALERT_BLOCK, "col": 12}},
		*({"id": block_id, "type": "card", "data": {"card_name": card, "col": 4}} for card, block_id in CARDS.items()),
		*rest,
	]
	if content != original:
		ws.content = frappe.as_json(content)
		dirty = True
	return dirty


def keep_alert(doc, method=None) -> None:
	"""Workspace `validate`: a save from the desk editor keeps the alert and the cards in place."""
	if doc.name != WORKSPACE:
		return
	ensure_blocks()
	splice_alert(doc)


def reload_sidebar_and_workspace() -> None:
	"""Import the sidebar and the workspace files again, also on a site that has an older copy with
	a newer date (P13-S04). Then put the alert in."""
	frappe.reload_doc("quickbooks_integration", "sidebar", "quickbooks", force=True)
	frappe.reload_doc("quickbooks_integration", "workspace", "quickbooks", force=True)
	setup_workspace()


def remove_workspace_parts() -> None:
	for name in (ALERT_BLOCK, OLD_CARDS_BLOCK):
		frappe.delete_doc("Custom HTML Block", name, ignore_missing=True, force=True)
