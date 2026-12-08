frappe.provide("quickbooks_integration");

// The pages of a table, a copy of the Paginator of the TaxJar app. One row: the page size on the
// left, then "Page 2 of 7" and two arrows on the right. The row has the same width at 3 pages and
// at 300 pages. An arrow at an end is disabled, not removed, so the row does not move.
quickbooks_integration.Paginator = class Paginator {
	// options: $wrapper, on_page(page), on_page_size(size), page_sizes.
	constructor(options) {
		Object.assign(this, options);
		this.page_sizes = this.page_sizes || [20, 50, 100];
		this.$wrapper.addClass("qbs-paginator");
	}

	// state: { page, total_pages, page_size }
	render(state) {
		this.$wrapper.empty();
		if (!state) return;
		this.render_size_picker(state);
		const total_pages = Math.max(state.total_pages || 1, 1);
		const $nav = $('<div class="qbs-paginator-nav"></div>').appendTo(this.$wrapper);
		$('<div class="qbs-paginator-status"></div>').text(__("Page {0} of {1}", [state.page, total_pages])).appendTo($nav);
		const $pages = $('<div class="qbs-paginator-pages"></div>').appendTo($nav);
		this.add_step($pages, "chevron-left", __("Previous page"), state.page - 1, state.page <= 1);
		this.add_step($pages, "chevron-right", __("Next page"), state.page + 1, state.page >= total_pages);
	}

	// The segmented group of the desk. It calls on_change only when the value changes.
	render_size_picker(state) {
		new frappe.ui.TabButtons({
			label: __("Rows per page"),
			options: this.page_sizes.map((size) => ({ label: String(size), value: size })),
			value: state.page_size,
			css_class: "qbs-paginator-size",
			on_change: (size) => this.on_page_size(size),
		}).$el.appendTo(this.$wrapper);
	}

	// An arrow with no text: the tooltip is its name on hover and for a screen reader.
	add_step($pages, icon, tooltip, page, disabled) {
		$pages.append(frappe.ui.button({ icon, tooltip, variant: "subtle", disabled, onclick: () => this.on_page(page) }));
	}
};
