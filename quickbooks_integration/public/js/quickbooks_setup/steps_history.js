// QuickBooks Setup: the step "History" (design of 4 Dec 2026). Loaded through page_js.
// Two dates decide what comes over: the QuickBooks totals of the day before the copy date become
// the opening balances, each transaction from the copy date to the go-live date is copied, and from
// the go-live date the sync of the Company step runs. The timeline above the dates shows the three
// parts and changes with them. The dates lock once the migration starts.

const AFTER_TEXT = {
	qb: __("You keep working in QuickBooks; new entries copy over"),
	both: __("You work in either; changes copy both ways"),
	none: __("You work in ERPNext only"),
};

class QuickBooksSetupHistoryStep {
	render_history() {
		const doc = this.doc();
		const $box = qbs_box(this.$body, { css_class: "qbs-history" });
		const timeline = qbs_timeline($box);
		const $dates = $('<div class="qbs-grid qbs-history-dates"></div>').appendTo($box);
		const fixed = !!doc.migration_started;
		const go_live_default = doc.cutover_date || this.state.default_cutover_date;
		const from = this.control($dates, { fieldtype: "Date", fieldname: "history_start_date", label: __("Copy QuickBooks transactions from"), read_only: fixed ? 1 : 0, description: __("Leave it empty, or the same as the go-live date, to copy no transactions.") }, doc.history_start_date);
		const go_live = this.control($dates, { fieldtype: "Date", fieldname: "cutover_date", label: __("Go-live date"), reqd: 1, read_only: fixed ? 1 : 0 }, go_live_default);
		from.$wrapper.addClass("qbs-date-copy");
		go_live.$wrapper.addClass("qbs-date-live");

		const short = (date) => frappe.datetime.str_to_user(date);
		const day_before = (date) => frappe.datetime.add_days(date, -1);
		const paint = () => {
			const live = go_live.get_value();
			const copy = from.get_value();
			if (!live) {
				timeline.update({ before: null, copy: null, after: { title: __("Go-live date"), text: __("Select the go-live date.") } });
				return;
			}
			const copies = copy && copy < live;
			const opening = copies ? copy : live;
			timeline.update({
				before: { title: __("Before {0}", [short(opening)]), text: __("QuickBooks totals become opening balances") },
				copy: copies ? { title: __("{0} – {1}", [short(copy), short(day_before(live))]), text: __("Each QuickBooks transaction copied over") } : null,
				after: { title: __("From {0}", [short(live)]), text: AFTER_TEXT[doc.direction] || AFTER_TEXT.qb },
			});
		};
		from.df.change = paint;
		go_live.df.change = paint;
		paint();
		this.show_first_transaction(from, fixed, paint);

		if (fixed) this.locked_mark(this.$body, __("The dates cannot change, because data started moving."));
		else this.note(this.$body, __("For balances only, set both dates the same. The dates lock once data starts moving."));

		this.save_step = () => {
			if (fixed) return "taxes";
			return this.call("save_history", { connection: this.connection, history_start_date: from.get_value() || null, cutover_date: go_live.get_value() }).then(() => "taxes");
		};
	}

	// The date of the first QuickBooks transaction, in a row under "Copy QuickBooks transactions
	// from", with the QuickBooks mark. It comes from one read request that the server keeps for a
	// day. Before the dates lock, the date is a link that fills the field, so the whole history
	// comes over.
	show_first_transaction(from, fixed, paint) {
		this.call("get_first_transaction", { connection: this.connection })
			.then((first) => {
				if (!first || !first.date || !from.$wrapper.closest("body").length) return;
				const date = frappe.datetime.str_to_user(first.date);
				const $date = fixed
					? $('<span class="qbs-first-date"></span>').text(date)
					: $('<a href="#" class="qbs-first-date"></a>').text(date).on("click", (e) => {
							e.preventDefault();
							from.set_value(first.date).then(paint);
						});
				from.set_description("");
				$('<div class="qbs-first-txn"></div>')
					.append(quickbooks_integration.parts.mark("qbo"), $("<span></span>").text(__("First QuickBooks transaction:")), $date)
					.appendTo(from.$wrapper);
			})
			.catch(() => {});
	}
}

qbs_add_steps(QuickBooksSetupHistoryStep);
