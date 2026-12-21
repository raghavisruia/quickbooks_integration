// QuickBooks Setup: the step "Review Your Chart of Accounts" (design of 20 Dec 2026, OI-19).
// Loaded through page_js. ERPNext reads the QuickBooks accounts (read only), places each one by its
// QuickBooks type and detail type, and lists what needs a choice. Two views, no tabs:
// - Pending to Review: one resolve card for each finding, then the checks that found nothing.
// - Proposed Structure: the tree (drag an account to move it, add a group), the rules below it.
// "Preview" next to the title opens the structure at any time. The footer goes Review Structure,
// then Apply Structure; both wait until nothing is pending. The tree is in steps_accounts_tree.js.

class QuickBooksSetupAccountsSteps {
	render_accounts() {
		if (this.accounts_view_of !== this.connection) this.accounts_view = "pending";
		this.accounts_view_of = this.connection;
		const charts = ["desk_charts.bundle.js", "desk_charts.bundle.css"];
		if (this.chart_of !== this.connection) {
			this.$body.append($('<div class="qbs-skeleton" aria-busy="true"></div>').append(frappe.ui.skeleton({ width: "100%", height: "96px" }), frappe.ui.skeleton({ width: "100%", height: "180px" })));
			this.set_gate(__("Wait until ERPNext reads your accounts."));
			Promise.all([frappe.require(charts), this.call("open_accounts", { connection: this.connection })])
				.then(([, state]) => this.set_chart(state))
				.catch(() => this.$body.empty().append(this.accounts_failed()));
			return;
		}
		frappe.require(charts).then(() => this.cur === "accounts" && this.paint_accounts());
	}

	set_chart(state) {
		this.chart = state;
		this.chart_of = this.connection;
		if (this.cur === "accounts") this.paint_accounts();
	}

	accounts_failed() {
		return frappe.ui.empty_state({
			icon: "circle-alert",
			title: __("The accounts did not load"),
			description: __("Read the message, then try again."),
			actions: [{ label: __("Try Again"), variant: "outline", onclick: () => ((this.chart_of = null), this.render()) }],
		});
	}

	paint_accounts() {
		const P = quickbooks_integration.parts;
		const tree = this.accounts_view === "tree";
		this.$body.empty();
		const $title = this.$root.find(".qbs-title").addClass("qbs-title-row");
		$title.find(".qbd-icon-action").remove();
		$title.append(
			tree
				? P.icon_action({ label: __("Back to Review"), icon: "arrow-left", onclick: () => this.show_accounts_view("pending") })
				: P.icon_action({ label: __("Preview"), icon: "eye", tooltip: __("See the proposed structure"), onclick: () => this.show_accounts_view("tree") })
		);
		// No sentence under the title (owner, 21 Dec 2026).
		this.$root.find(".qbs-lede").addClass("hide").text("");
		this.$accounts_stats = $('<div class="qbs-acc-stats"></div>').appendTo(this.$body);
		this.paint_accounts_stats();
		if (tree) this.paint_accounts_tree();
		else this.paint_accounts_pending();
		this.paint_accounts_foot();
	}

	paint_accounts_stats() {
		const chart = this.chart;
		this.$accounts_stats.empty().append(
			// The figures only: no line under the number (owner, 21 Dec 2026).
			frappe.ui.stat_card({ label: __("QuickBooks Accounts"), value: String(chart.qbo_count) }),
			frappe.ui.stat_card({ label: __("Moved by You"), value: String(chart.moved) }),
			frappe.ui.stat_card({ label: __("Pending to Review"), value: String(chart.pending) })
		);
	}

	paint_accounts_pending() {
		const P = quickbooks_integration.parts;
		const $list = $('<div class="qbs-acc-list"></div>').appendTo(this.$body);
		if (!this.chart.pending && !this.chart.findings.length) {
			$('<div class="qbd-card qbs-acc-empty"></div>').text(__("Nothing is pending. Click Review Structure to check the structure, then apply it.")).appendTo($list);
		}
		this.chart.findings.forEach((finding) => this.accounts_card($list, finding));
		if (this.chart.ok_checks.length) {
			// Closed by default (owner, 21 Dec 2026): these checks need nothing from the user.
			P.section($list, {
				title: __("Other Checks"),
				hint: __("Checks that found nothing to fix."),
				open: false,
				arrow_end: true,
				render_body: ($body) => this.chart.ok_checks.forEach((text) => $('<div class="qbs-acc-ok-row"></div>').append(P.icon("check", "xs"), $("<span></span>").text(text)).appendTo($body)),
			}).addClass("qbs-acc-ok");
		}
	}

	// One finding: the resolve card of the design. A number field sits in the rows of "Accounts
	// with No Number"; the numbers that the user typed go with Accept.
	accounts_card($list, finding) {
		const P = quickbooks_integration.parts;
		const typed = {};
		const rows = finding.rows.map((row) => {
			if (!row.right.input) return row;
			const input = row.right.input;
			typed[input.id] = input.value;
			return {
				left: row.left,
				right: {
					text: row.right.text,
					input: ($r) => $('<input type="text" class="form-control input-xs qbs-acc-num">').attr("aria-label", __("Number of {0}", [row.left.text])).val(input.value).on("input", (e) => (typed[input.id] = e.target.value)).appendTo($r),
				},
			};
		});
		P.resolve_card($list, {
			heading: finding.heading,
			hint: finding.hint,
			left_caption: finding.left_caption || __("QuickBooks"),
			right_caption: __("ERPNext"),
			rows,
			limit: finding.limit,
			suggested: finding.suggested,
			other: finding.other,
			done: finding.done,
			on_choose: (choice, value) =>
				this.call("decide_chart", { connection: this.connection, finding: finding.id, pick: choice, value, values: Object.keys(typed).length ? typed : null })
					.then((state) => this.after_chart_change(state)),
			on_change: () => this.call("undo_chart_decision", { connection: this.connection, finding: finding.id }).then((state) => this.after_chart_change(state)),
		});
	}

	// A choice can change the rows of its card (they show the chosen option), the counts and the
	// gate: the view paints again where the user is.
	after_chart_change(state) {
		this.chart = state;
		const scroller = this.$root.closest(".main-section")[0] || document.scrollingElement;
		const top = scroller.scrollTop;
		this.paint_accounts();
		scroller.scrollTop = top;
		return null;
	}

	show_accounts_view(view) {
		this.accounts_view = view;
		this.paint_accounts();
		// The desk scrolls its main section, not the window.
		this.$root[0].scrollIntoView({ block: "start" });
	}

	// The footer: Review Structure opens the structure; Apply Structure stores the plan. A line beside
	// the button says why it waits.
	paint_accounts_foot() {
		const tree = this.accounts_view === "tree";
		const gate = this.chart.pending ? __("Resolve the items to review first.") : null;
		this.set_next_label(tree ? __("Apply Structure") : __("Review Structure"));
		this.set_gate(gate);
		this.$root.find(".qbs-gate-text").remove();
		if (gate) $('<span class="qbs-gate-text"></span>').text(gate).insertBefore(this.$root.find(".qbs-next-mount"));
		this.on_back = tree ? () => (this.show_accounts_view("pending"), true) : null;
		this.save_step = tree
			? () =>
					this.call("save_accounts", { connection: this.connection }).then((r) => {
						this.accounts_view = "pending";
						frappe.ui.toast({ message: __("The structure is applied. The accounts follow it when they come in."), type: "success" });
						return r.next;
					})
			: () => this.show_accounts_view("tree");
	}
}

qbs_add_steps(QuickBooksSetupAccountsSteps);
