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


CARDS_BLOCK = "QuickBooks Workspace Cards"
CARDS_ID = "qbo_workspace_cards"
CARDS_ROLES = ("System Manager", "QuickBooks Manager", "Accounts Manager")
# The cards of W9, each link with its desk route. This Frappe build draws link cards with no box,
# so the app draws the boxed cards of W9 in its own block (closing UX review of phase 13).
CARDS = (
	(
		"Sync",
		(
			("QuickBooks Sync", "/desk/quickbooks-sync-monitor", None),
			("Review", "/desk/quickbooks-review", None),
		),
	),
	("Reports", (("Reconciliation", "/desk/query-report/QuickBooks%20Reconciliation", None),)),
	(
		"Other",
		(
			("QuickBooks API Logs", "/desk/quickbooks-api-log", "QuickBooks API Log"),
			("QuickBooks Settings", "/desk/quickbooks-settings", "QuickBooks Settings"),
			("Field Maps", "/desk/quickbooks-field-map", "QuickBooks Field Map"),
		),
	),
)


def cards_html() -> str:
	"""The three cards of W9. The script translates each label and removes a link to a doctype that
	the user cannot read, as the desk does for its own link cards (round 6 of phase 13)."""
	import html

	def link(label: str, href: str, doctype: str | None) -> str:
		guard = f' data-doctype="{html.escape(doctype)}"' if doctype else ""
		return (
			f'<a class="qbo-link" href="{html.escape(href)}"{guard}>'
			f'<span data-label="{html.escape(label)}">{html.escape(label)}</span>'
			f'<span class="qbo-arrow" aria-hidden="true">&#8599;</span></a>'
		)

	cards = [
		f'<div class="qbo-card"><div class="qbo-card-title" data-label="{html.escape(title)}">'
		f"{html.escape(title)}</div>{''.join(link(*row) for row in links)}</div>"
		for title, links in CARDS
	]
	return f'<div class="qbo-cards">{"".join(cards)}</div>'


CARDS_STYLE = """
.qbo-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; }
.qbo-card { border: 1px solid var(--border-color); border-radius: var(--radius-lg, 12px); padding: 16px 18px; }
.qbo-card-title { font-size: 15px; font-weight: 600; color: var(--ink-gray-9); margin-bottom: 10px; }
.qbo-link { display: flex; gap: 8px; align-items: center; padding: 4px 0; font-size: 14px; color: var(--ink-gray-8); text-decoration: none; }
.qbo-arrow { color: var(--ink-gray-5); font-size: 12px; }
.qbo-link:hover { text-decoration: underline; }
""".strip()

# A plain click routes inside the desk; a click with a modifier key opens a new tab.
CARDS_SCRIPT = """
root_element.querySelectorAll("a[data-doctype]").forEach(function (link) {
	if (!frappe.model.can_read(link.dataset.doctype)) link.remove();
});
root_element.querySelectorAll(".qbo-card").forEach(function (card) {
	if (!card.querySelector("a")) card.remove();
});
root_element.querySelectorAll("[data-label]").forEach(function (node) {
	node.textContent = __(node.dataset.label);
});
root_element.querySelectorAll("a.qbo-link").forEach(function (link) {
	link.addEventListener("click", function (e) {
		if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return;
		e.preventDefault();
		frappe.set_route(link.getAttribute("href"));
	});
});
""".strip()


def ensure_blocks() -> None:
	"""The alert block and the cards block, with their content and roles."""
	ensure_alert_block()
	ensure_block(CARDS_BLOCK, cards_html(), CARDS_SCRIPT, CARDS_ROLES, CARDS_STYLE)


def setup_workspace() -> None:
	"""The alert block, the cards block, and their places in the workspace. Each part runs again
	safely."""
	ensure_blocks()
	if frappe.db.exists("Workspace", WORKSPACE):
		ws = frappe.get_doc("Workspace", WORKSPACE)
		if splice_alert(ws):
			ws.save(ignore_permissions=True)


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
	"""Put the alert first and the cards second in the workspace content, full width. The link cards of
	the record are replaced by the cards block. Return True when anything changed."""
	dirty = False
	for name in (ALERT_BLOCK, CARDS_BLOCK):
		if not any(row.custom_block_name == name for row in ws.custom_blocks or []):
			ws.append("custom_blocks", {"custom_block_name": name, "label": name})
			dirty = True
	original = frappe.parse_json(ws.content or "[]")
	ours = (ALERT_BLOCK, CARDS_BLOCK)
	rest = [
		block
		for block in original
		if not (
			block.get("type") == "custom_block" and (block.get("data") or {}).get("custom_block_name") in ours
		)
		and not (
			block.get("type") == "card"
			and (block.get("data") or {}).get("card_name") in ("Sync", "Reports", "Other")
		)
	]
	content = [
		{"id": ALERT_ID, "type": "custom_block", "data": {"custom_block_name": ALERT_BLOCK, "col": 12}},
		{"id": CARDS_ID, "type": "custom_block", "data": {"custom_block_name": CARDS_BLOCK, "col": 12}},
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
	a newer date (P13-S04). Then put the alert and the cards in."""
	frappe.reload_doc("quickbooks_integration", "sidebar", "quickbooks", force=True)
	frappe.reload_doc("quickbooks_integration", "workspace", "quickbooks", force=True)
	setup_workspace()


def remove_workspace_parts() -> None:
	for name in (ALERT_BLOCK, CARDS_BLOCK):
		frappe.delete_doc("Custom HTML Block", name, ignore_missing=True, force=True)
