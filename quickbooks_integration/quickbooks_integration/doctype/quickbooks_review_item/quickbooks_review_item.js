// QuickBooks Review Item: the record of one item. The sync makes and changes items, so the form has
// no Save. The actions are on the QuickBooks Review page, so an open item links there, and the page
// opens on this one item.

frappe.ui.form.on("QuickBooks Review Item", {
	setup(frm) {
		// The category in the words of the QuickBooks Review page (the list script holds the map).
		const df = frappe.meta.docfield_map[frm.doctype]?.category;
		const settings = frappe.listview_settings[frm.doctype];
		if (df && settings?.category_label) df.formatter = (value) => frappe.utils.escape_html(settings.category_label(value));
	},
	refresh(frm) {
		frm.disable_save();
		if (frm.doc.status !== "Open") return;
		frm.add_custom_button(__("Open in QuickBooks Review"), () => frappe.set_route("quickbooks-review", { connection: frm.doc.connection, item: frm.doc.name }));
	},
});
