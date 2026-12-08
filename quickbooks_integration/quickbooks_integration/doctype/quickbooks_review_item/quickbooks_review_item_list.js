// The status of each review item: open items wait for a user, so only they are colored. The
// category shows in the words of the QuickBooks Review page (its QBS_CATEGORY_LABELS).

const QBS_REVIEW_ITEM_CATEGORIES = {
	"Unsupported Structure": __("Cannot copy as is"),
	"Tax Not Mapped": __("Tax code not mapped"),
	"Total Mismatch": __("Totals differ"),
	Conflict: __("Changed on both sides"),
	"Edit Held": __("Changed after posting"),
	"Closed Period": __("Closed period"),
	"Missing Mapping": __("Account not mapped"),
	"Region Limit": __("Not supported in this country"),
};

frappe.listview_settings["QuickBooks Review Item"] = {
	category_label: (category) => QBS_REVIEW_ITEM_CATEGORIES[category] || __(category || ""),
	formatters: {
		category: (value) => frappe.utils.escape_html(frappe.listview_settings["QuickBooks Review Item"].category_label(value)),
	},
	get_indicator(doc) {
		const colors = { Open: "orange", Resolved: "green", Ignored: "gray" };
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
