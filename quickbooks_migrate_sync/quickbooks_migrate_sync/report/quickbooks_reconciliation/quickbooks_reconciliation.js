// QuickBooks Reconciliation: the last reconciliation of a connection (SPEC 8, 10).

frappe.query_reports["QuickBooks Reconciliation"] = {
	filters: [
		{ fieldname: "connection", label: __("Connection"), fieldtype: "Link", options: "QuickBooks Connection" },
		{ fieldname: "as_of_date", label: __("As-of Date"), fieldtype: "Date", description: __("The last reconciliation on or before this date.") },
		{ fieldname: "check", label: __("Check"), fieldtype: "Select", options: "\nR1\nR2\nR3\nR4\nR5\nR6\nR2 today\nR3 today\nR4 today" },
	],
	// A link from the workspace has no filter: the first connection fills it (phase 10). With no
	// connection the report shows no rows, and no "Filter missing" error.
	onload(report) {
		if (report.get_filter_value("connection")) return;
		frappe.db.get_value("QuickBooks Connection", {}, "name").then((r) => {
			const name = r && r.message && r.message.name;
			if (name) report.set_filter_value("connection", name);
		});
	},
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "result" && data) {
			value = `<span class="indicator-pill ${data.result === __("PASS") ? "green" : "red"}">${value}</span>`;
		}
		return value;
	},
};
