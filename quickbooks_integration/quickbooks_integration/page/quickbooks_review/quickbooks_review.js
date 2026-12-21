// Exceptions (design of 20 Dec 2026; the route stays quickbooks-review): the records that stop the
// sync of a connection. The summary, then the tabs Manual Review, Auto-Resolved and All.
// - Data Patterns: records that share one cause (engine/patterns.py). The arrow opens the pattern
//   screen, where the user chooses the fix once for all of its records.
// - Individual Records: the records that fit no pattern, under a strip for each category. Resolve
//   opens a guide that walks the steps to the end; the ⋯ menu has every action of the row.
// - Auto-Resolved: the patterns with a fix. A suggestion waits for one approval; after it, the fix
//   runs on each later record of the pattern (owner decision of 20 Dec 2026).
// The parts are the desk components and the parts of public/js/components (design_parts.js,
// record_rows.js). The pattern screen and the guide are in the files this page includes.

const QBS_REVIEW_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_review.quickbooks_review";
const QBS_REVIEW_BULK_DONE = "qbo_review_bulk_done";
const QBS_ACTIONS = {
	journal: "Post as Journal Entry",
	link: "Link to an existing document",
	ignore: "Ignore with a reason",
	retry: "Try again",
	keep_qbo: "Keep QuickBooks",
	keep_erpnext: "Keep ERPNext",
};
// The words of each action in a menu and on a button. An ellipsis says that a dialog asks first.
const QBS_ACTION_LABELS = {
	[QBS_ACTIONS.retry]: __("Try Again"),
	[QBS_ACTIONS.journal]: __("Post as Journal Entry…"),
	[QBS_ACTIONS.link]: __("Link to an ERPNext Document…"),
	[QBS_ACTIONS.ignore]: __("Skip…"),
	[QBS_ACTIONS.keep_qbo]: __("Keep QuickBooks"),
	[QBS_ACTIONS.keep_erpnext]: __("Keep ERPNext"),
};
const QBS_TABS = [
	["manual", __("Manual Review")],
	["auto", __("Auto-Resolved")],
	["all", __("All")],
];

frappe.pages["quickbooks-review"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Exceptions"), single_column: true });
	wrapper.qbs_review = new QuickBooksReview(page);
	$(wrapper).on("hide", () => wrapper.qbs_review.on_hide());
};

frappe.pages["quickbooks-review"].on_page_show = function (wrapper) {
	wrapper.qbs_review.on_show();
};

class QuickBooksReview {
	constructor(page) {
		this.page = page;
		this.tab = "manual";
		this.screen = "list";
		this.open_sections = { patterns: true, records: true };
		const self = this;
		this.connection = {
			value: null,
			get_value: () => self.connection.value,
			set_value: (value) => {
				self.connection.value = value;
				self.screen = "list";
				self.refresh();
				return Promise.resolve();
			},
		};
		const $head = $('<div class="qbs-errors-head"></div>').appendTo($(page.custom_actions).removeClass("hide"));
		this.picker = new quickbooks_integration.CompanyPicker({ on_change: (c) => this.connection.set_value(c.name) });
		$head.append(frappe.ui.button({ icon: "refresh-cw", tooltip: __("Refresh and check again"), variant: "ghost", size: "sm", onclick: () => this.refresh() }));
		this.$body = $('<div class="qbr-page"></div>').appendTo(page.main);
		frappe.realtime.on(QBS_REVIEW_BULK_DONE, (result) => this.bulk_done(result));
		// frappe.ui.stat_card loads on demand, as the component explorer loads it.
		this.ready = frappe.require(["desk_charts.bundle.js", "desk_charts.bundle.css"]);
	}

	// A link can name the connection and the tab.
	on_show() {
		const route = frappe.route_options || {};
		frappe.route_options = null;
		if (route.connection) this.connection.value = route.connection;
		if (route.tab && QBS_TABS.some(([key]) => key === route.tab)) this.tab = route.tab;
		this.screen = "list";
		clearInterval(this.timer);
		this.timer = setInterval(() => document.visibilityState === "visible" && this.screen === "list" && this.refresh(true), 30000);
		// Check Your Data opens one pattern: its arrow names it.
		this.refresh().then(() => route.pattern && this.open_pattern(route.pattern));
	}

	on_hide() {
		clearInterval(this.timer);
	}

	async pick_connection() {
		const first = await frappe.db.get_value("QuickBooks Connection", {}, "name");
		this.connection.value = first?.message?.name || null;
	}

	async refresh(quiet) {
		await this.ready;
		if (!this.connection.get_value()) await this.pick_connection();
		const connection = this.connection.get_value();
		if (!connection) return this.render_state({ icon: "plug", title: __("No QuickBooks Company Yet"), description: __("Set up QuickBooks first. Then the records that need you show here."), actions: [{ label: __("Add Connection"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] });
		if (quiet && window.cur_dialog?.display) return;
		if (!quiet) this.render_loading();
		const request = (this.request = (this.request || 0) + 1);
		let data;
		try {
			data = await frappe.xcall(`${QBS_REVIEW_METHOD}.get_exceptions`, { connection });
		} catch (e) {
			if (request !== this.request) return;
			return this.render_state({ icon: "circle-alert", title: __("The Exceptions Did Not Load"), description: __("ERPNext could not read the records. Try again."), actions: [{ label: __("Try Again"), variant: "solid", onclick: () => this.refresh() }] });
		}
		if (request !== this.request) return;
		this.data = data;
		if (this.screen === "list") this.render();
	}

	set_crumbs(extra) {
		const crumbs = [{ label: __("QuickBooks"), onclick: () => frappe.set_route("quickbooks") }, { label: __("Exceptions"), onclick: extra ? () => this.back() : undefined }];
		if (extra) crumbs.push({ label: extra });
		this.page.set_breadcrumbs(crumbs);
	}

	back() {
		this.screen = "list";
		this.refresh();
	}

	render_loading() {
		this.$body.empty();
		const $g = $('<div class="qbr-stats"></div>').appendTo(this.$body);
		for (let i = 0; i < 3; i++) $g.append(frappe.ui.skeleton({ width: "100%", height: "96px" }));
		this.$body.append(frappe.ui.skeleton({ width: "100%", height: "240px" }));
	}

	render_state(state) {
		this.$body.empty().append($('<div class="qbr-state"></div>').append(frappe.ui.empty_state(state)));
	}

	render() {
		const data = this.data;
		this.set_crumbs();
		this.$body.empty();
		this.picker.set(this.connection.get_value(), $('<div class="qbs-page-company"></div>').appendTo(this.$body));
		const $intro = $('<div class="qbr-intro"></div>').appendTo(this.$body);
		$('<h1 class="qbr-title"></h1>').text(__("Exceptions")).appendTo($intro);
		$('<p class="qbr-lede"></p>').text(__("Records that stop the sync. ERPNext groups them by pattern. Choose how ERPNext holds each pattern, and its records retry. Nothing goes to QuickBooks.")).appendTo($intro);
		this.render_stats(data);
		if (!data.can_act) this.$body.append(frappe.ui.alert({ title: __("You can read the exceptions. A QuickBooks Manager runs the actions.") }));
		if (data.unsynced_fields?.length) this.render_fields_note(data.unsynced_fields);
		// Underline tabs (owner, 21 Dec 2026): views of the same exceptions. The page paints the panel.
		frappe.ui
			.tabs({
				tabs: QBS_TABS.map(([, label]) => ({ label })),
				active: Math.max(0, QBS_TABS.findIndex(([value]) => value === this.tab)),
				on_change: (i) => ((this.tab = QBS_TABS[i][0]), this.render()),
			})
			.addClass("qbd-view-tabs")
			.appendTo(this.$body);
		this.render_tab(data);
	}

	render_stats(data) {
		const s = data.summary;
		const $g = $('<div class="qbr-stats"></div>').appendTo(this.$body);
		// The words of the design: "11 patterns, 11 other" over "3,326 records wait".
		const plural = (n, one, many) => (n === 1 ? one : many);
		const manual = [s.manual_patterns && plural(s.manual_patterns, __("1 pattern"), __("{0} patterns", [s.manual_patterns])), s.manual_other && plural(s.manual_other, __("1 other"), __("{0} other", [s.manual_other]))].filter(Boolean).join(", ") || "0";
		frappe.ui.stat_card({ label: __("Manual Review"), value: manual, caption: plural(s.manual_records, __("1 record waits"), __("{0} records wait", [s.manual_records])) }).appendTo($g);
		frappe.ui.stat_card({ label: __("Auto-Resolved"), value: plural(s.auto, __("1 pattern"), __("{0} patterns", [s.auto])), caption: s.awaiting ? __("Suggestion awaiting approval") : s.auto ? __("Each fix is approved") : __("No pattern has a fix yet") }).appendTo($g);
		const $sync = $('<div class="qbd-card qbr-sync"></div>').appendTo($g);
		if (!data.paused) {
			$('<span class="qbd-muted-6"></span>').text(__("The sync is on. A new record that stops shows here.")).appendTo($sync);
			return;
		}
		const blocked = s.manual > 0;
		const open = s.manual_patterns ? plural(s.manual_patterns, __("Choose a fix for 1 more pattern first."), __("Choose a fix for {0} more patterns first.", [s.manual_patterns])) : __("Resolve the Manual Review records first.");
		$('<span class="qbd-muted-6"></span>').text(blocked ? open : __("Each pattern has a rule.")).appendTo($sync);
		frappe.ui
			.button({ label: __("Continue Sync"), variant: "solid", disabled: blocked || !data.can_act, tooltip: blocked ? __("Resolve the Manual Review items first.") : undefined, onclick: () => this.continue_sync() })
			.appendTo($sync);
	}

	// The patterns and the records of the open tab.
	render_tab(data) {
		const manual = data.patterns.filter((p) => p.state === "manual");
		const auto = data.patterns.filter((p) => p.state !== "manual");
		const patterns = this.tab === "manual" ? manual : this.tab === "auto" ? auto : data.patterns;
		const records = this.tab === "auto" ? [] : data.records;
		if (!patterns.length && !records.length) {
			const empty = {
				manual: [__("Nothing to Review"), __("Each record went through, or its pattern has a fix.")],
				auto: [__("No Fixes Yet"), __("A pattern shows here when ERPNext suggests a fix or you choose one.")],
				all: [__("Nothing to Fix"), __("Each record went through.")],
			}[this.tab];
			return this.$body.append(frappe.ui.empty_state({ icon: "circle-check", title: empty[0], description: empty[1], actions: [{ label: __("Open Activity"), variant: "subtle", onclick: () => frappe.set_route("quickbooks-sync-monitor", { connection: this.connection.get_value() }) }] }));
		}
		if (patterns.length) this.render_patterns(data, patterns);
		if (records.length) this.render_records(data, records);
	}

	render_patterns(data, patterns) {
		const P = quickbooks_integration.parts;
		P.section(this.$body, {
			title: __("Data Patterns"),
			hint: __("Records that share one cause. One choice fixes all of them."),
			open: this.open_sections.patterns,
			render_body: ($b) => {
				data.groups.forEach((group) => {
					const rows = patterns.filter((p) => p.group === group.id);
					if (!rows.length) return;
					P.band($b, { label: group.label, hint: group.why });
					rows.forEach((p) => this.pattern_row($b, data, p));
				});
			},
		}).find(".qbd-sec").on("click", (e) => (this.open_sections.patterns = $(e.currentTarget).hasClass("open")));
	}

	// A pattern of Manual Review shows its records and amount; a pattern with a fix shows the fix and
	// its state in the place of the amount.
	pattern_row($b, data, p) {
		const records = p.count === 1 ? __("1 record") : __("{0} records", [p.count]);
		const fixed = p.state !== "manual";
		const scope = p.accounts === 1 ? __("1 account") : p.accounts ? __("{0} accounts", [p.accounts]) : "";
		quickbooks_integration.parts.pattern_row($b, {
			title: p.title,
			why: p.why,
			rule: p.rule,
			count: records,
			types: p.types,
			amount: fixed ? p.fix_label : format_currency(p.amount, data.currency),
			scope: fixed ? (p.state === "awaiting" ? __("Suggestion awaiting approval") : __("Approved")) : scope,
			action: p.state === "awaiting" ? __("Review the Suggestion") : fixed ? __("See the Fix") : __("Choose a Fix"),
			onclick: () => this.open_pattern(p.id),
		});
	}

	render_records(data, records) {
		const P = quickbooks_integration.parts;
		P.section(this.$body, {
			title: __("Individual Records"),
			hint: __("Records that stop for a cause of their own. Resolve each one."),
			open: this.open_sections.records,
			render_body: ($b) => {
				data.categories.forEach((category) => {
					const rows = records.filter((r) => r.category === category.id);
					if (!rows.length) return;
					P.band($b, { label: category.label, hint: category.why });
					rows.forEach((row) => this.record_row($b, data, row));
				});
			},
		}).find(".qbd-sec").on("click", (e) => (this.open_sections.records = $(e.currentTarget).hasClass("open")));
	}

	record_row($b, data, row) {
		const amount = row.qbo_total || row.erpnext_total;
		quickbooks_integration.parts.record_row($b, {
			dir: row.direction === "Outbound" ? "out" : "in",
			type: row.type_label || "",
			record: this.record_target(row),
			amount: amount ? format_currency(amount, row.currency) : "—",
			reason: row.summary || "",
			on_resolve: data.can_act ? () => this.open_guide(row) : null,
			menu: data.can_act ? row.actions.map((action) => ({ label: QBS_ACTION_LABELS[action], onclick: () => this.act(row, action) })) : [],
		});
	}

	// The record link names where it opens (OI-15 D+E): the ERPNext document when it has one, else
	// the QuickBooks record in a new tab, with the sign-in hint.
	record_target(row) {
		if (row.document_name) return { label: row.document_name, system: "erp", href: frappe.utils.get_form_link(row.document_type, row.document_name) };
		if (row.qbo_url) return { label: this.record_label(row), system: "qbo", href: row.qbo_url };
		return { label: this.record_label(row), system: null };
	}

	// "ACC-SINV-2026-00109", or "#163" for a record that is only in QuickBooks.
	record_label(row) {
		if (row.document_name) return row.document_name;
		return row.qbo_id ? `#${row.qbo_id}` : row.type_label || "";
	}

	act(row, action) {
		if (action === QBS_ACTIONS.link) return this.link(row);
		if (action === QBS_ACTIONS.ignore) return this.ignore([row]);
		if (action === QBS_ACTIONS.keep_qbo || action === QBS_ACTIONS.keep_erpnext) return this.confirm_keep(row, action);
		this.run(row, action);
	}

	async run(row, action, extra = {}) {
		let result;
		try {
			result = await frappe.xcall(`${QBS_REVIEW_METHOD}.review_action`, { name: row.name, action, ...extra });
		} catch (e) {
			if (this.screen === "list") this.refresh();
			return null;
		}
		if (this.screen === "list") {
			frappe.ui.toast(this.result_toast(action, result));
			this.refresh();
		}
		return result;
	}
}

{% include "quickbooks_integration/quickbooks_integration/page/quickbooks_review/quickbooks_review_dialogs.js" %}
{% include "quickbooks_integration/quickbooks_integration/page/quickbooks_review/quickbooks_review_pattern.js" %}
{% include "quickbooks_integration/quickbooks_integration/page/quickbooks_review/quickbooks_review_guide.js" %}
