frappe.provide("quickbooks_integration");

// The Export button beside the bulk action, a copy of the ExportButton of the TaxJar app. The file
// holds every row of the tab, not only the page on the screen. The QuickBooks export method takes
// GET, so the button opens the method URL with the filters of the tab in the query.
//
// The button is always on the screen. When there is nothing to export, or too much for one file,
// its desk tooltip gives the reason.
quickbooks_integration.ExportButton = class ExportButton {
	// options: $wrapper, method (the dotted path of the export method), get_args (the filters).
	constructor(options) {
		Object.assign(this, options);
		this.label = this.label || __("Export");
		this.total = 0;
		this.limit = 0;
		this.render();
	}

	render() {
		this.$button = frappe.ui
			.button({ label: this.label, icon: "share", variant: "outline", css_class: "qbs-export", onclick: () => this.download() })
			.appendTo(this.$wrapper);
		if (frappe.ui.Tooltip) this.tooltip = new frappe.ui.Tooltip(this.$button[0], { text: "" });
		this.$button[0].addEventListener(
			"click",
			(e) => {
				if (!this.is_disabled()) return;
				e.preventDefault();
				e.stopImmediatePropagation();
				this.tooltip?.show();
			},
			true
		);
		this.set_state(null);
	}

	is_disabled() {
		return this.$button.is("[data-disabled]");
	}

	// state: the data of the page, with the count of rows and the limit of one export.
	set_state(state) {
		this.total = state?.total || 0;
		this.limit = state?.export_limit || 0;
		const reason = this.blocked_reason();
		this.tooltip?.set_text(reason);
		if (reason) this.$button.attr({ "data-disabled": "", "aria-disabled": "true" });
		else this.$button.removeAttr("data-disabled").removeAttr("aria-disabled");
	}

	// Why the button cannot act, or "" when it can.
	blocked_reason() {
		if (!this.total) return __("There is nothing here to export.");
		if (this.limit && this.total > this.limit) {
			return __("This tab holds {0} records. One export holds at most {1}. Narrow the filters first.", [
				format_number(this.total, null, 0),
				format_number(this.limit, null, 0),
			]);
		}
		return "";
	}

	download() {
		const reason = this.blocked_reason();
		// The page menu has no tooltip, so a blocked export from the menu says why in a toast.
		if (reason) return frappe.ui.toast({ message: reason, type: "warning" });
		const query = Object.entries(this.get_args())
			.filter(([, value]) => value != null && value !== "")
			.map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
			.join("&");
		window.open(`/api/method/${this.method}?${query}`);
	}
};
