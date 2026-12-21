// The status of each review item: open items wait for a user, so only they are colored. The
// category shows in the words of the QuickBooks Review page (its QBS_CATEGORY_LABELS).

const QBS_REVIEW_ITEM_CATEGORIES = {
	"Unsupported Structure": __("Cannot Copy as Is"),
	"Tax Not Mapped": __("Tax Code Not Mapped"),
	"Total Mismatch": __("Totals Differ"),
	Conflict: __("Changed on Both Sides"),
	"Edit Held": __("Changed After Posting"),
	"Closed Period": __("Closed Period"),
	"Missing Mapping": __("Account Not Mapped"),
	"Region Limit": __("Not Supported in This Country"),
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
