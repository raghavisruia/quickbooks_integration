frappe.provide("quickbooks_integration");

// The company selector of the QuickBooks pages (Activity, Exceptions, Reconciliation). It sits in
// the page body, below the main heading, on the left (owner decision of 14 Dec 2026): a subtle
// button with the company name, and the desk dropdown of the other companies. With one company,
// the button names it and has no chevron.
quickbooks_integration.CompanyPicker = class CompanyPicker {
	// options: page (the desk page), on_change(connection).
	constructor({ on_change }) {
		this.on_change = on_change;
		this.$el = $('<div class="qbs-company-picker"></div>');
	}

	// Show the company of `connection` in `$parent`, and offer the others. A page empties its body
	// on each render, which drops the button and its events, so each call builds it again.
	set(connection, $parent) {
		if ($parent) this.$el.appendTo($parent);
		this.connection = connection;
		frappe.db.get_list("QuickBooks Connection", { fields: ["name", "qbo_company_name", "company"], order_by: "creation asc", limit: 50 }).then((rows) => {
			const label = (c) => c.qbo_company_name || c.company || c.name;
			const current = rows.find((c) => c.name === connection) || rows[0] || {};
			const $button = frappe.ui.button({ label: label(current) || "", icon: "building-2", icon_right: rows.length > 1 ? "chevron-down" : undefined, variant: "subtle", size: "sm" });
			this.$el.empty().append($button);
			if (rows.length < 2) return;
			const dropdown = new frappe.ui.Dropdown({ trigger: $button[0], align: "end", options: rows.map((c) => ({ label: label(c), selected: c.name === current.name, onclick: () => this.on_change(c) })) });
			$button.on("click", () => dropdown.open());
		});
	}
};

// The activity of a record as the two product marks with an arrow, then its fixed words. The
// Activity and Errors tables use it, so a row reads the same way on both pages.
// from: "ERPNext" or "QuickBooks", the system the record comes from. marks_only: no words; they
// are the accessible name, and quickbooks_integration.activity_tooltips shows them on hover.
quickbooks_integration.activity_html = function (from, words, marks_only) {
	const logo = (src) => `<img class="qbs-activity-logo" src="${src}" alt="">`;
	const qb = logo("/assets/quickbooks_integration/images/quickbooks-logo.svg");
	const erp = logo("/assets/erpnext/images/erpnext-logo.svg");
	const marks = from === "ERPNext" ? [erp, qb] : [qb, erp];
	const name = frappe.utils.escape_html(words);
	const kind = from === "ERPNext" ? "is-send" : "is-copy";
	const text = marks_only ? "" : `<span class="qbs-activity-words">${name}</span>`;
	return `<span class="qbs-activity ${kind}" role="img" aria-label="${name}" tabindex="${marks_only ? 0 : -1}">${marks[0]}${frappe.utils.icon("arrow-right", "xs")}${marks[1]}${text}</span>`;
};

// The desk tooltip of the marks, one listener for each kind, however many rows the table has.
quickbooks_integration.activity_tooltips = function (root, words) {
	frappe.ui.Tooltip.delegate(root, ".qbs-activity.is-send", { text: words.ERPNext });
	frappe.ui.Tooltip.delegate(root, ".qbs-activity.is-copy", { text: words.QuickBooks });
};
