// QuickBooks API Log list. The title is the connection, shown by its company name; the entity
// ("cdc", "Invoice", "oauth.refresh") is a column. The
// Endpoint column shows the path only: the host and the company part are the same on every row, and
// they filled the column so that the path never showed.

frappe.listview_settings["QuickBooks API Log"] = {
	formatters: {
		endpoint(value) {
			return frappe.utils.escape_html(quickbooks_api_log_path(value));
		},
	},
};

// "https://sandbox-quickbooks.api.intuit.com/v3/company/9341/invoice/779?x=1" -> "/invoice/779".
function quickbooks_api_log_path(url) {
	if (!url) return "";
	let path;
	try {
		path = new URL(url).pathname;
	} catch (e) {
		return url;
	}
	return path.replace(/^\/v3\/company\/[^/]+/, "") || "/";
}
