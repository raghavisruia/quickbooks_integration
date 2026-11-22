// QuickBooks Setup: the summary (wireframe W7). Loaded through page_js.
// It has no step bar and no footer. The header has a tick, the headline, and "Add another
// company". One card lists the QuickBooks companies, one short row each: the name and one muted
// line on the left, the state and the one action on the right. The details are on the steps
// behind Edit. A company with an unfinished setup shows "Continue setup".

class QuickBooksSetupSummary {
	render_summary() {
		const companies = (this.state && this.state.companies) || [];
		const done = companies.some((c) => c.setup_complete);
		const $head = $('<div class="qbs-done"></div>').appendTo(this.$body);
		if (done) $('<span class="qbs-done-tick"></span>').html(frappe.utils.icon("check", "sm")).appendTo($head);
		$('<h2 class="qbs-done-title"></h2>').text(done ? __("QuickBooks is connected") : __("Your QuickBooks companies")).appendTo($head);
		$('<span class="qbs-grow"></span>').appendTo($head);
		// With no company, the empty state has the one action (final UX pass).
		if (companies.length) $head.append(frappe.ui.button({ label: __("Add another company"), icon: "plus", variant: "outline", onclick: () => this.start_new() }));

		if (!companies.length) {
			this.$body.append(frappe.ui.empty_state({ icon: "plug", title: __("No QuickBooks company yet"), description: __("Connect your first QuickBooks company."), actions: [{ label: __("Start setup"), variant: "solid", onclick: () => this.start_new() }] }));
			return;
		}
		const $list = this.card(__("Companies"), $("<span class='text-muted'></span>").text(companies.length), this.$body);
		$list.addClass("qbs-co-list");
		companies.forEach((company) => this.company_row($list, company));
	}

	company_row($list, c) {
		const $row = $('<div class="qbs-co-row"></div>').appendTo($list);
		const $text = $('<div class="qbs-co-text"></div>').appendTo($row);
		$('<div class="qbs-co-name"></div>').text(c.qbo_company || c.company || c.name).appendTo($text);
		const $meta = $('<div class="qbs-co-meta"></div>').appendTo($text);
		const $side = $('<div class="qbs-co-side"></div>').appendTo($row);
		const env = __(c.environment);
		if (!c.setup_complete) {
			$meta.text(`${env} · ${__("Next step: {0}", [c.next_step])}`);
			$side.append(frappe.ui.badge({ label: __("In setup"), theme: "blue" }));
			$side.append(frappe.ui.button({ label: __("Continue setup"), variant: "outline", size: "sm", onclick: () => this.open_company(c.name) }));
			return;
		}
		const checked = c.last_poll ? __("checked {0}", [frappe.datetime.prettyDate(c.last_poll)]) : "";
		$meta.text([env, c.sync, checked].filter(Boolean).join(" · "));
		if (c.paused) $side.append(frappe.ui.badge({ label: __("Paused"), theme: "orange" }));
		else if (c.books_match === false) $side.append(frappe.ui.badge({ label: __("Books do not match"), theme: "red" }));
		else $side.append(frappe.ui.badge({ label: __("Connected"), theme: "green" }));
		if (c.review_count) {
			$('<a href="#" class="qbs-co-review"></a>')
				.text(__("{0} to review", [c.review_count]))
				.on("click", (e) => {
					e.preventDefault();
					frappe.set_route("quickbooks-review", { connection: c.name });
				})
				.appendTo($side);
		}
		$side.append(frappe.ui.button({ label: __("Edit"), icon: "pencil", variant: "ghost", size: "sm", onclick: () => this.start_edit(c.name) }));
	}

	open_company(name) {
		this.connection = name;
		this.cur = null;
		return this.load();
	}
}

qbs_add_steps(QuickBooksSetupSummary);
