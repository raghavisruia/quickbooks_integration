// The pattern screen of the Exceptions page (design of 20 Dec 2026). The left column: the pattern,
// how ERPNext found it, and its fixes as a choice list. The right column: one record of the pattern
// before and after the chosen fix, with the samples to step through. One solid button saves the
// fix: for a suggestion it is the approval, and the fix then runs on each later record too.
// The page script includes this file and adds these methods to QuickBooksReview.

Object.assign(QuickBooksReview.prototype, {
	async open_pattern(id) {
		this.screen = "pattern";
		this.render_loading();
		let p;
		try {
			p = await frappe.xcall(`${QBS_REVIEW_METHOD}.get_pattern`, { connection: this.connection.get_value(), pattern: id });
		} catch (e) {
			return this.back();
		}
		if (this.screen !== "pattern") return;
		this.pattern = { data: p, pick: p.fix || null, sample: 0 };
		this.render_pattern();
	},

	render_pattern() {
		const { data: p } = this.pattern;
		this.set_crumbs(p.title);
		this.$body.empty();
		const $cols = $('<div class="qbr-pattern"></div>').appendTo(this.$body);
		const $left = $('<div class="qbr-pattern-left"></div>').appendTo($cols);
		const $right = $('<div class="qbr-pattern-right"></div>').appendTo($cols);
		const $intro = $('<div class="qbr-intro"></div>').appendTo($left);
		$('<h1 class="qbr-title"></h1>').text(p.title).appendTo($intro);
		$('<p class="qbr-lede"></p>').text(p.intro).appendTo($intro);
		const $found = $('<div class="qbd-card qbr-pad qbr-stack"></div>').appendTo($left);
		$("<b></b>").text(__("How ERPNext Found It")).appendTo($found);
		$('<span class="qbd-muted-6"></span>').text(__("{0}, in {1}.", [p.rule.charAt(0).toUpperCase() + p.rule.slice(1), p.count === 1 ? __("1 record") : __("{0} records", [p.count])])).appendTo($found);
		const $choice = $('<div class="qbd-card qbr-pad qbr-stack"></div>').appendTo($left);
		$("<b></b>").text(p.question).appendTo($choice);
		qbs_radio_cards($choice, {
			label: p.question,
			value: this.pattern.pick,
			css_class: "qbs-radio-row qbr-choices",
			options: p.options.map((o) => ({ value: o.id, title: o.label, description: o.description, disabled_reason: p.can_act ? null : __("A QuickBooks Manager chooses the fix.") })),
			on_change: (value) => {
				this.pattern.pick = value;
				this.render_pattern_preview($right);
			},
		});
		$('<span class="qbd-small"></span>').text(__("The fix applies to these records and to later records of this pattern. Documents that are already posted stay as they are. Nothing goes to QuickBooks.")).appendTo($left);
		this.render_pattern_preview($right);
	},

	// The right column: the sample, before and after, the checks, and the buttons.
	render_pattern_preview($right) {
		const { data: p, pick } = this.pattern;
		const samples = p.samples || [];
		const sample = samples[this.pattern.sample] || null;
		$right.empty();
		const $head = $('<div class="qbr-pv-head"></div>').appendTo($right);
		$("<b></b>").text(sample ? __("Before and After · {0}", [this.sample_label(sample)]) : __("Before and After")).appendTo($head);
		if (samples.length > 1) {
			const $nav = $('<div class="qbr-pv-nav"></div>').appendTo($head);
			const step = (by) => {
				this.pattern.sample = (this.pattern.sample + by + samples.length) % samples.length;
				this.render_pattern_preview($right);
			};
			frappe.ui.button({ icon: "chevron-left", variant: "ghost", tooltip: __("Previous record"), onclick: () => step(-1) }).appendTo($nav);
			$('<span class="qbd-small"></span>').text(__("Sample {0} of {1}", [this.pattern.sample + 1, samples.length])).appendTo($nav);
			frappe.ui.button({ icon: "chevron-right", variant: "ghost", tooltip: __("Next record"), onclick: () => step(1) }).appendTo($nav);
		}
		if (sample) this.render_before($right, sample);
		this.render_after($right, sample, p.options.find((o) => o.id === pick));
		const $checks = $('<div class="qbr-checks"></div>').appendTo($right);
		if (pick === "discount_accounting") $('<span class="qbr-warn"></span>').text(__("Selling Settings: discount accounting turns on for the whole company.")).appendTo($checks);
		$('<span class="qbd-small"></span>').text(__("Nothing goes to QuickBooks.")).appendTo($checks);
		this.render_pattern_buttons($right);
	},

	sample_label(row) {
		return `${row.type_label || ""} ${row.document_name || (row.qbo_id ? `#${row.qbo_id}` : "")}`.trim();
	},

	render_before($right, sample) {
		const $card = $('<div class="qbd-card qbr-pad qbr-stack"></div>').appendTo($right);
		$("<b></b>").text(__("In QuickBooks · {0}", [this.sample_label(sample)])).appendTo($card);
		const lines = sample.lines && sample.lines.length ? sample.lines : [[__("Total"), sample.qbo_total || 0]];
		this.table($card, [__("Account"), __("Amount")], lines.map(([account, amount]) => [account, format_currency(amount, sample.currency)]));
		$('<span class="qbd-small"></span>').text(sample.summary || "").appendTo($card);
	},

	render_after($right, sample, option) {
		const $card = $('<div class="qbd-card qbr-pad qbr-stack"></div>').appendTo($right);
		$("<b></b>").text(__("In ERPNext")).appendTo($card);
		if (!option) return $('<span class="qbd-muted-6"></span>').text(__("Choose a fix to see the result.")).appendTo($card);
		if (option.kind === "discount_accounting") {
			this.table($card, [__("Selling Settings"), __("Now"), __("After")], [[__("Enable Discount Accounting"), __("Off"), __("On")]]);
		}
		const text = {
			keep: __("The record stays on the Exceptions page. Post it by hand in ERPNext."),
			skip: __("The record stays out of ERPNext. Its item closes with the reason."),
			retry: __("ERPNext reads the record from QuickBooks again and posts it."),
			discount_accounting: __("Then ERPNext reads the invoice again and posts it with its discount line on the discount account."),
		}[option.kind];
		$('<span class="qbd-muted-6"></span>').text(text).appendTo($card);
	},

	// A small table of the page: frappe.DataTable, as in the explorer.
	table($parent, columns, rows) {
		const $t = $('<div class="qbr-table"></div>').appendTo($parent);
		new frappe.DataTable($t[0], {
			columns: columns.map((name, i) => ({ name, editable: false, sortable: false, dropdown: false, focusable: false, align: i === columns.length - 1 && name === __("Amount") ? "right" : "left" })),
			data: rows,
			layout: "fluid",
			serialNoColumn: false,
			checkboxColumn: false,
			inlineFilters: false,
			noDataMessage: __("No lines"),
		});
	},

	render_pattern_buttons($right) {
		const { data: p, pick } = this.pattern;
		const option = p.options.find((o) => o.id === pick);
		const n = p.count;
		let label;
		let disabled = !p.can_act || !option;
		if (!option) label = __("Choose a Fix First");
		else if (p.state === "approved" && pick === p.fix) {
			label = __("Saved");
			disabled = true;
		} else if (option.kind === "keep") label = n === 1 ? __("Keep 1 Here") : __("Keep {0} Here", [n]);
		else if (option.kind === "skip") label = n === 1 ? __("Skip 1 Record") : __("Skip {0} Records", [n]);
		else if (p.state === "awaiting" && pick === p.suggestion) label = n === 1 ? __("Approve and Retry 1") : __("Approve and Retry {0}", [n]);
		else label = n === 1 ? __("Save Rule and Retry 1") : __("Save Rule and Retry {0}", [n]);
		const $foot = $('<div class="qbr-pv-foot"></div>').appendTo($right);
		frappe.ui.button({ label: __("Cancel"), onclick: () => this.back() }).appendTo($foot);
		frappe.ui
			.button({ label, variant: "solid", disabled, tooltip: !p.can_act ? __("A QuickBooks Manager chooses the fix.") : undefined, onclick: () => this.save_pattern() })
			.appendTo($foot);
	},

	async save_pattern() {
		const { data: p, pick } = this.pattern;
		let r;
		try {
			r = await frappe.xcall(`${QBS_REVIEW_METHOD}.save_pattern`, { connection: this.connection.get_value(), pattern: p.id, fix: pick });
		} catch (e) {
			return;
		}
		frappe.ui.toast({
			message: r.queued ? (r.queued === 1 ? __("The fix runs on 1 record as a job. The page shows the result when the job ends.") : __("The fix runs on {0} records as a job. The page shows the result when the job ends.", [r.queued])) : __("The fix is saved. It runs on each later record of the pattern."),
			type: r.queued ? "info" : "success",
		});
		this.tab = "auto";
		this.back();
	},
});
