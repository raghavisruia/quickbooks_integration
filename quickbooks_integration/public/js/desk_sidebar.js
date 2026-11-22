// Keeps the "Other" group of the QuickBooks sidebar closed once the user leaves its pages
// (SPEC Phase 13, wireframe W9).
//
// The sidebar record marks the group `keep_closed`, so the desk draws it closed. The desk then
// opens the group that holds the page the user is on (frappe.ui.Sidebar.expand_parent_section),
// which is right while the user is on that page. Nothing closes the group again when the user
// navigates away, so one visit to the API logs leaves the group open for the rest of the tab.
//
// This file closes such a group again as soon as the route leaves it. A click that opens the group
// lasts while the user stays on the page: this code runs only on a route change and a render. The
// only way to reach the pages of the group is that click (rounds 1 and 2 of phase 13).

(function () {
frappe.provide("quickbooks_integration");

// Only the sidebar of this app. The desk names a sidebar by its record, in exact case.
const QBS_SIDEBAR = "QuickBooks";

quickbooks_integration.is_quickbooks_sidebar = function (sidebar) {
	return Boolean(sidebar) && sidebar.current_module === QBS_SIDEBAR;
};

// A route with no "/desk/", no shell name in front, no query, no hash, and no trailing slash. The
// desk writes the shell into the address ("/desk/quickbooks/quickbooks-api-log"), and a link of the
// sidebar may not have it ("/desk/quickbooks-api-log"); both give "quickbooks-api-log".
function qbs_clean_path(path) {
	const parts = decodeURIComponent(String(path || "").split("?")[0].split("#")[0])
		.replace(/^\/(desk|app)\//, "")
		.replace(/\/$/, "")
		.split("/");
	const slug = frappe.router && frappe.router.shell_slug ? frappe.router.shell_slug(QBS_SIDEBAR) : QBS_SIDEBAR.toLowerCase();
	if (parts.length > 1 && parts[0] === slug) parts.shift();
	return parts.join("/");
}

// Is the current page one of the links of this group, or under one of them? A list and one of its
// documents both count, as the desk counts its own active item.
function qbs_holds_current_page(section) {
	const path = qbs_clean_path(window.location.pathname);
	const anchors = section.wrapper.find(".nested-container a.item-anchor");
	return Array.from(anchors).some((anchor) => {
		const href = qbs_clean_path(anchor.getAttribute("href"));
		return href && (path === href || path.startsWith(href + "/"));
	});
}

// Close each `keep_closed` group of this sidebar that does not hold the current page.
quickbooks_integration.collapse_unvisited_sidebar_groups = function (sidebar) {
	if (!quickbooks_integration.is_quickbooks_sidebar(sidebar)) return;
	// The collapsed rail opens each group to show its icons, as the desk's own pass does (round 3).
	if (!sidebar.sidebar_expanded) return;
	(sidebar.items || []).forEach((section) => {
		if (!section || !section.item || section.item.type !== "Section Break") return;
		if (!section.item.keep_closed || !section.$drop_icon || section.collapsed) return;
		if (qbs_holds_current_page(section)) return;
		section.close();
	});
};

// Run after each active-item pass of the desk: on a route change, on a render of the sidebar, and
// when the sidebar opens. Those are the moments when a group can stay open on a page that is not in
// it. The wrap is on the prototype, so it also covers a sidebar built before this file loaded.
function qbs_patch_sidebar_class() {
	const sidebar_class = window.frappe && frappe.ui && frappe.ui.Sidebar;
	if (!sidebar_class || sidebar_class.prototype.qbs_collapse_patched) return;
	const highlight_active_item = sidebar_class.prototype.highlight_active_item;
	sidebar_class.prototype.highlight_active_item = function () {
		const result = highlight_active_item.apply(this, arguments);
		try {
			quickbooks_integration.collapse_unvisited_sidebar_groups(this);
		} catch (error) {
			// The sidebar is navigation, not the page: a fault here must not stop the desk.
			console.error(error);
		}
		return result;
	};
	sidebar_class.prototype.qbs_collapse_patched = true;
}

qbs_patch_sidebar_class();
// The desk fires this at the start of each Sidebar.setup(), so the class exists by then.
$(document).on("sidebar_setup", qbs_patch_sidebar_class);
})();
