// QuickBooks Reconciliation: the last reconciliation of a connection (SPEC 8, 10).

frappe.query_reports["QuickBooks Reconciliation"] = {
	filters: [
		{ fieldname: "connection", label: __("Connection"), fieldtype: "Link", options: "QuickBooks Connection" },
		{ fieldname: "as_of_date", label: __("As-of Date"), fieldtype: "Date", description: __("The last reconciliation on or before this date.") },
		// The value is the stored check code; the list shows the plain name (closing UX review of phase
		// 13). The names are the same as check_labels() in setup/books_result.py.
		{
			fieldname: "check",
			label: __("Check"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "R1", label: __("Each list has the same number of records") },
				{ value: "R2", label: __("Each account has the same balance") },
				{ value: "R3", label: __("Each customer and supplier owes the same amount") },
				{ value: "R4", label: __("Each item has the same stock quantity and value") },
				{ value: "R5", label: __("The opening balance account is zero") },
				{ value: "R6", label: __("A second run makes no new documents") },
			],
		},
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
		// A count of records is a whole number.
		if (data && data.counts && ["qbo", "erpnext", "in_review", "difference"].includes(column.fieldname)) {
			return default_formatter(value == null ? value : Math.round(value), row, { ...column, fieldtype: "Int" }, data);
		}
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "result" && data) {
			value = `<span class="indicator-pill ${data.ok ? "green" : "red"}">${value}</span>`;
		}
		return value;
	},
};
