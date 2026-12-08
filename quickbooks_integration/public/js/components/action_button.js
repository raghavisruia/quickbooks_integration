frappe.provide("quickbooks_integration");

// One bulk action as its own button, a copy of the ActionButton of the TaxJar app.
//
// The button is always on the screen. When it cannot act, it stays in the tab order and its desk
// tooltip gives the reason on hover, on focus and on a press. The native disabled attribute would
// take it out of the tab order and stop the tooltip, so the button uses data-disabled instead.
quickbooks_integration.ActionButton = class ActionButton {
	// options: $wrapper, label, icon, action (runs on a click), disabled_title.
	constructor(options) {
		Object.assign(this, options);
		this.disabled_title = this.disabled_title || __("Select one or more records to run an action.");
		this.render();
	}

	render() {
		this.$button = frappe.ui
			.button({ label: this.label, icon: this.icon, variant: "outline", css_class: "qbs-bulk-action", onclick: () => this.action?.() })
			.appendTo(this.$wrapper);
		if (frappe.ui.Tooltip) this.tooltip = new frappe.ui.Tooltip(this.$button[0], { text: "" });
		// The capture phase runs before the click handler of frappe.ui.button.
		this.$button[0].addEventListener(
			"click",
			(e) => {
				if (!this.is_disabled()) return;
				e.preventDefault();
				e.stopImmediatePropagation();
				// A press hides the tooltip, but the press is when the user needs the reason most.
				this.tooltip?.show();
			},
			true
		);
		this.toggle_disabled(true);
	}

	set_action(action) {
		this.action = action;
	}

	is_disabled() {
		return this.$button.is("[data-disabled]");
	}

	// Set disabled_title before this call: the call reads it.
	toggle_disabled(disabled) {
		this.tooltip?.set_text(disabled ? this.disabled_title : "");
		if (disabled) this.$button.attr({ "data-disabled": "", "aria-disabled": "true" });
		else this.$button.removeAttr("data-disabled").removeAttr("aria-disabled");
	}
};
