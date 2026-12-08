// QuickBooks Settings form. An Int input shows no digit grouping, so the description of the call
// budget ends with the number in the format of the user ("400,000 calls a month.").

frappe.ui.form.on("QuickBooks Settings", {
	refresh(frm) {
		frm.trigger("show_call_budget");
	},

	default_call_budget(frm) {
		frm.trigger("show_call_budget");
	},

	show_call_budget(frm) {
		const base = __("The default monthly budget of metered QuickBooks read calls for a new connection.");
		const budget = cint(frm.doc.default_call_budget);
		const amount = budget > 0 ? ` ${__("{0} calls a month.", [format_number(budget, null, 0)])}` : "";
		frm.set_df_property("default_call_budget", "description", base + amount);
	},
});
