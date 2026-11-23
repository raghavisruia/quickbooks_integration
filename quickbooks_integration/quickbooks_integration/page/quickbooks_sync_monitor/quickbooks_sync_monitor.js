// QuickBooks Sync (SPEC Phase 12, wireframe W8): the sync status of each record of one company.
// The head has "Checked {time}" with a refresh icon and Export. Alerts show only when sync is
// paused, when the last check failed, or when the call budget is above 90 %. Under the filters,
// the stat cards in four groups (All; Needs you; In progress; Done) open their tab on a click. The
// table has the date, the document, the type in plain words, the direction, the amount, and the
// status; the status hover card has the reason and the links. Paging is 20, 50, or 100 rows.
// While the page is open and visible, it reads the data again every 30 seconds.

const QBS_SYNC_PAGE = "quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor.quickbooks_sync_monitor";
const QBS_SYNC_TABS = [
	{ key: "all", label: __("All") },
	{ key: "failed", label: __("Failed"), group_start: true },
	{ key: "in_review", label: __("In review") },
	{ key: "queued", label: __("Queued"), group_start: true },
	{ key: "synced", label: __("Synced"), group_start: true },
	{ key: "excluded", label: __("Excluded") },
];
const QBS_SYNC_GROUPS = [
	{ label: __("All"), cards: [["all", __("All")]] },
	{ label: __("Needs you"), cards: [["failed", __("Failed")], ["in_review", __("In review")]] },
	{ label: __("In progress"), cards: [["queued", __("Queued")]] },
	{ label: __("Done"), cards: [["synced", __("Synced")], ["excluded", __("Excluded")]] },
];
const QBS_ROW_STATUS = {
	Synced: [__("Synced"), "green"],
	Queued: [__("Queued"), "blue"],
	Failed: [__("Failed"), "red"],
	"In Review": [__("In review"), "amber"],
	Conflict: [__("Conflict"), "red"],
	Excluded: [__("Excluded"), "gray"],
};
const QBS_DIRECTION = { ERPNext: __("→ QB"), QuickBooks: __("← QB") };

frappe.pages["quickbooks-sync-monitor"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("QuickBooks Sync"), single_column: true });
	wrapper.qbs_sync = new QuickBooksSync(page);
	$(wrapper).on("hide", () => wrapper.qbs_sync.on_hide());
};

frappe.pages["quickbooks-sync-monitor"].on_page_show = function (wrapper) {
	wrapper.qbs_sync.on_show();
};

class QuickBooksSync {
	constructor(page) {
		this.page = page;
		this.tab = "all";
		this.page_no = 1;
		this.page_length = 20;
		this.make_head();
		this.$body = $('<div class="qbs-sync"></div>').appendTo(page.main);
		this.$alerts = $('<div class="qbs-sync-alerts"></div>').appendTo(this.$body);
		this.make_filters();
		this.$cards = $('<div class="qbs-sync-cards"></div>').appendTo(this.$body);
		this.$tabs = $('<div class="qbs-sync-tabs"></div>').appendTo(this.$body);
		this.$table = $('<div class="qbs-sync-table"></div>').appendTo(this.$body);
		this.$foot = $('<div class="qbs-sync-foot"></div>').appendTo(this.$body);
		this.bind_status_cards();
	}

	make_head() {
		const $actions = $(this.page.custom_actions).removeClass("hide");
		this.$checked = $('<span class="qbs-sync-checked text-muted"></span>');
		const $refresh = frappe.ui.button({ icon: "refresh-cw", label: __("Check again"), variant: "ghost", size: "sm", onclick: () => this.refresh() });
		frappe.ui.tooltip($refresh, { text: __("Read the page again") });
		const $export = frappe.ui.button({ label: __("Export"), icon: "download", variant: "outline", onclick: () => this.export() });
		$actions.append($('<div class="qbs-sync-head"></div>').append(this.$checked, $refresh, $export));
		// A phone hides the head actions; the page menu holds them too.
		this.page.add_menu_item(__("Check again"), () => this.refresh());
		this.page.add_menu_item(__("Export"), () => this.export());
		// The records behind this page: not in the sidebar (W9), so the menu links them (P13-S06).
		[
			["QuickBooks Record Map", __("Record Map")],
			["QuickBooks Sync Run", __("Sync Runs")],
			["QuickBooks Review Item", __("Review Items")],
			["QuickBooks Webhook Event", __("Webhook Events")],
			["QuickBooks Tax Map", __("Tax Maps")],
			["QuickBooks Connection", __("Connections")],
		].forEach(([doctype, label]) => {
			// The connection list has no connection field; the other lists filter on it.
			const filter = () => (this.connection && doctype !== "QuickBooks Connection" ? { connection: this.connection } : {});
			this.page.add_menu_item(label, () => frappe.set_route("List", doctype, filter()));
		});
	}

	make_filters() {
		const $row = $('<div class="qbs-sync-filters"></div>').appendTo(this.$body);
		const field = (df) => {
			const control = frappe.ui.form.make_control({ df: { ...df, change: () => this.reset() }, parent: $("<div class='qbs-sync-filter'></div>").appendTo($row), render_input: true });
			control.refresh();
			return control;
		};
		this.filters = {
			company: field({ fieldtype: "Link", fieldname: "company", label: __("Company"), options: "Company" }),
			from_date: field({ fieldtype: "Date", fieldname: "from_date", label: __("From") }),
			to_date: field({ fieldtype: "Date", fieldname: "to_date", label: __("To") }),
			record_type: field({ fieldtype: "Select", fieldname: "record_type", label: __("Type"), options: [{ label: __("All"), value: "" }] }),
			direction: field({
				fieldtype: "Select",
				fieldname: "direction",
				label: __("Direction"),
				options: [
					{ label: __("All"), value: "" },
					{ label: __("To QuickBooks"), value: "to_qb" },
					{ label: __("From QuickBooks"), value: "from_qb" },
				],
			}),
		};
	}

	async on_show() {
		const options = frappe.route_options || {};
		if (options.connection) {
			// A link names the connection: it wins over the company filter (round 1 of phase 12).
			this.connection = options.connection;
			await this.quietly(() => this.filters.company.set_value(""));
		}
		if (options.tab) this.tab = options.tab;
		frappe.route_options = null;
		clearInterval(this.timer);
		this.timer = setInterval(() => document.visibilityState === "visible" && this.refresh(true), 30000);
		this.refresh();
	}

	on_hide() {
		clearInterval(this.timer);
	}

	args() {
		const values = { connection: this.connection || null, tab: this.tab, start: (this.page_no - 1) * this.page_length, page_length: this.page_length };
		Object.entries(this.filters).forEach(([key, control]) => (values[key] = control.get_value() || null));
		if (values.company) values.connection = null;
		return values;
	}

	// Change filters with no read for each change; the flag goes off even when a change fails.
	async quietly(fn) {
		this.setting_filters = true;
		try {
			await fn();
		} finally {
			this.setting_filters = false;
		}
	}

	reset() {
		if (this.setting_filters) return;
		this.page_no = 1;
		this.refresh();
	}

	async refresh(quiet) {
		if (!quiet) this.render_loading();
		await frappe.require(["desk_charts.bundle.js", "desk_charts.bundle.css"]);
		// Two reads can overlap (a filter change and the timer): only the newest one draws.
		const request = (this.request = (this.request || 0) + 1);
		let data;
		try {
			data = await frappe.xcall(`${QBS_SYNC_PAGE}.get_monitor`, this.args());
		} catch (e) {
			if (request === this.request) this.render_error(e);
			return;
		}
		if (request !== this.request) return;
		this.data = data;
		if (!data.connection) return this.render_empty_page(this.filters.company.get_value());
		this.connection = data.connection;
		await this.quietly(async () => {
			if (!this.filters.company.get_value() && data.company) await this.filters.company.set_value(data.company);
			this.set_type_options(data.type_options || []);
		});
		// A timed read keeps the table while rows are ticked for "Retry selected" (round 2).
		const ticked = quiet && this.datatable && this.datatable.wrapper.isConnected && this.datatable.rowmanager.getCheckedRows().length;
		this.render(data, ticked);
	}

	set_type_options(options) {
		const control = this.filters.record_type;
		if (control.df.options.length > 1) return;
		control.df.options = [{ label: __("All"), value: "" }, ...options];
		control.refresh();
	}

	// ------------------------------------------------------------ render

	render_loading() {
		this.datatable = null;
		this.$cards.empty().append(frappe.ui.skeleton({ width: "100%", height: "96px" }));
		// Skeleton rows in the shape of the table (phase 12 follow-up 4).
		this.$table.empty();
		[1, 2, 3, 4, 5, 6].forEach(() => this.$table.append($('<div class="qbs-sync-skeleton-row"></div>').append(frappe.ui.skeleton({ width: "100%", height: "32px" }))));
		this.$foot.empty();
	}

	// The error state says what went wrong: the server message, or a plain sentence.
	render_error(error) {
		this.datatable = null;
		this.$cards.empty();
		this.$tabs.empty();
		this.$foot.empty();
		// frappe.xcall shows the server message itself and often rejects with no value.
		// DOMParser reads the text of an HTML message and runs nothing in it.
		const raw = (error && (error.message || error.exc_type)) || "";
		const message = new DOMParser().parseFromString(String(raw), "text/html").body.textContent.trim() || __("ERPNext could not read the sync data. Try again.");
		this.$alerts.empty();
		this.$checked.text("");
		this.$table.empty().append(frappe.ui.empty_state({ icon: "circle-alert", title: __("The page could not load"), description: message, actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.refresh() }] }));
	}

	render_empty_page(company) {
		this.datatable = null;
		this.$cards.empty();
		this.$tabs.empty();
		this.$foot.empty();
		this.$alerts.empty();
		this.$checked.text("");
		const title = company ? __("{0} has no QuickBooks connection", [company]) : __("No QuickBooks company yet");
		this.$table.empty().append(frappe.ui.empty_state({ icon: "plug", title, description: __("Set up QuickBooks first. Then the sync of each record shows here."), actions: [{ label: __("Open QuickBooks Setup"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] }));
	}

	render(data, keep_table) {
		const summary = data.summary;
		this.$checked.text(summary.last_poll ? __("Checked {0}", [frappe.datetime.prettyDate(summary.last_poll)]) : __("Not checked yet"));
		this.render_alerts(summary.alerts || []);
		this.render_cards(summary.tabs || {});
		this.render_tabs(summary.tabs || {});
		if (keep_table) return;
		this.render_rows(data);
		this.render_foot(data);
	}

	render_alerts(alerts) {
		this.$alerts.empty();
		alerts.forEach((alert) => {
			const opts = { title: alert.title, theme: alert.theme };
			if (alert.key === "paused" && this.data.can_write) opts.primary_action = { label: __("Resume"), variant: "outline", onclick: () => this.resume() };
			if (alert.key === "poll" && alert.reconnect) opts.primary_action = { label: __("Reconnect"), variant: "outline", onclick: () => frappe.set_route("quickbooks-setup", { connection: this.connection, step: "connect" }) };
			this.$alerts.append(frappe.ui.alert(opts));
		});
	}

	render_cards(tabs) {
		this.$cards.empty();
		QBS_SYNC_GROUPS.forEach((group) => {
			const $group = $(`<div class="qbs-sync-group" style="flex: ${group.cards.length} 1 0"></div>`).appendTo(this.$cards);
			$('<div class="qbs-sync-group-label"></div>').text(group.label).appendTo($group);
			const items = group.cards.map(([key, label]) => ({
				label,
				value: format_number(tabs[key] || 0, null, 0),
				css_class: `qbs-sync-card-${key}${this.tab === key ? " is-active" : ""}`,
				onclick: () => this.select_tab(key),
			}));
			// The cards of one group stay on one line, as in W8.
			$group.append(frappe.ui.stat_cards({ items, layout: "grid" }).css("grid-template-columns", `repeat(${items.length}, minmax(0, 1fr))`));
		});
	}

	render_tabs(tabs) {
		this.$tabs.empty();
		frappe.ui
			.tab_buttons({
				type: "underline",
				label: __("Status"),
				value: this.tab,
				options: QBS_SYNC_TABS.map((t) => ({ label: t.label, value: t.key, css_class: t.group_start ? "qbs-sync-tab-group" : "", suffix: () => $('<span class="qbs-sync-tab-count text-muted"></span>').text(tabs[t.key] || 0) })),
				on_change: (value) => this.select_tab(value),
			})
			.appendTo(this.$tabs);
	}

	select_tab(key) {
		if (this.tab === key) return;
		this.tab = key;
		this.page_no = 1;
		this.refresh();
	}

	render_rows(data) {
		this.rows = data.rows || [];
		this.$table.empty();
		this.datatable = null;
		if (!this.rows.length) {
			const failed_tab = this.tab === "failed";
			$('<div class="qbs-sync-empty"></div>').appendTo(this.$table).append(frappe.ui.empty_state({ icon: failed_tab ? "circle-check" : "inbox", title: failed_tab ? __("Nothing failed") : __("No records here"), description: failed_tab ? __("Each record went through.") : __("No record matches the filters and the tab."), actions: [{ label: __("Show all records"), variant: "outline", onclick: () => this.clear_filters() }] }));
			return;
		}
		const esc = frappe.utils.escape_html;
		const columns = [
			{ name: __("Date"), width: 120 },
			{ name: __("Document"), width: 220 },
			{ name: __("Type"), width: 150 },
			{ name: __("Direction"), width: 100 },
			{ name: __("Amount"), width: 140, align: "right" },
			{ name: __("Status"), width: 150 },
		].map((c) => ({ ...c, editable: false, sortable: false, dropdown: false }));
		const cells = this.rows.map((row, i) => {
			const doc = row.document_name
				? `<a href="/desk/${frappe.router.slug(row.document_type)}/${encodeURIComponent(row.document_name)}">${esc(row.document_label || row.document_name)} ↗</a>`
				: // A record with no ERPNext document: its type and QuickBooks number (UX round 2).
					`<a href="${esc(row.qbo_url)}" target="_blank" rel="noopener noreferrer">${esc(row.qbo_id ? __("{0} #{1} in QuickBooks", [row.type, row.qbo_id]) : __("{0} in QuickBooks", [row.type]))} ↗</a>`;
			const [label, theme] = QBS_ROW_STATUS[row.status] || [row.status, "gray"];
			// Each status has a hover card, so each one shows the (i) icon.
			const info = ` <span class="qbs-sync-info">${frappe.utils.icon("info", "xs")}</span>`;
			return [
				row.last_synced ? esc(frappe.datetime.str_to_user(row.last_synced.slice(0, 10))) : "",
				doc,
				esc(row.type || ""),
				esc(QBS_DIRECTION[row.origin] || ""),
				row.amount == null ? "" : esc(format_currency(row.amount, row.currency)),
				`<span class="qbs-sync-status" data-row="${i}">${frappe.ui.badge.html({ label, theme })}${info}</span>`,
			];
		});
		const $holder = $("<div></div>").appendTo(this.$table);
		this.datatable = new frappe.DataTable($holder.get(0), {
			columns,
			data: cells,
			// The same columns on every tab (W8); Retry selected shows on the Failed and All tabs.
			checkboxColumn: true,
			layout: "fluid",
			inlineFilters: false,
			serialNoColumn: false,
		});
	}

	// The status hover card: the reason, the API log link, and "Open in QuickBooks" (P12-S11). The
	// table draws its rows again on scroll, so the card is made on the first hover of a cell.
	bind_status_cards() {
		this.$table.on("mouseenter", ".qbs-sync-status", (e) => {
			const $cell = $(e.currentTarget);
			if ($cell.data("es-hover-card")) return;
			const row = this.rows[+$cell.data("row")];
			if (!row) return;
			frappe.ui.hover_card($cell, { side: "left", align: "center", open_delay: 200, close_delay: 150, content: () => this.status_card(row) });
			$cell.data("es-hover-card").open();
		});
	}

	status_card(row) {
		const $card = $('<div class="qbs-sync-card"></div>');
		const text = row.reason || (row.status === "Synced" && row.last_synced ? __("Synced {0}", [frappe.datetime.prettyDate(row.last_synced)]) : "");
		if (text) $("<div></div>").text(text).appendTo($card);
		const $links = $('<div class="qbs-sync-card-links"></div>').appendTo($card);
		if (row.log_from) {
			const log = `/desk/quickbooks-api-log?connection=${encodeURIComponent(this.connection)}&creation=${encodeURIComponent(JSON.stringify(["between", [row.log_from, row.log_to]]))}`;
			$('<a></a>').attr("href", log).text(`${__("Activity log")} →`).appendTo($links);
		}
		if (row.qbo_id) $('<a target="_blank" rel="noopener noreferrer"></a>').attr("href", row.qbo_url).text(`${__("Open in QuickBooks")} →`).appendTo($links);
		return $card;
	}

	can_retry_here() {
		return !!(this.data && this.data.can_write) && ["all", "failed"].includes(this.tab);
	}

	render_foot(data) {
		this.$foot.empty();
		const total = data.total || 0;
		if (!total) return;
		const $left = $('<div class="qbs-sync-foot-left"></div>').appendTo(this.$foot);
		$('<span class="text-muted"></span>').text(__("Rows")).appendTo($left);
		frappe.ui
			.tab_buttons({
				label: __("Rows"),
				value: this.page_length,
				options: [20, 50, 100].map((n) => ({ label: String(n), value: n })),
				on_change: (value) => {
					this.page_length = value;
					this.page_no = 1;
					this.refresh();
				},
			})
			.appendTo($left);
		const pages = Math.max(1, Math.ceil(total / this.page_length));
		const $pager = $('<div class="qbs-sync-pager"></div>').appendTo(this.$foot);
		const go = (n) => {
			this.page_no = n;
			this.refresh();
		};
		$pager.append(frappe.ui.button({ icon: "chevron-left", attrs: { "aria-label": __("Previous page") }, variant: "ghost", size: "sm", disabled: this.page_no <= 1, onclick: () => go(this.page_no - 1) }));
		this.page_numbers(pages).forEach((n) => {
			if (n === "…") $('<span class="text-muted">…</span>').appendTo($pager);
			else $pager.append(frappe.ui.button({ label: String(n), variant: n === this.page_no ? "subtle" : "ghost", size: "sm", onclick: () => go(n) }));
		});
		$pager.append(frappe.ui.button({ icon: "chevron-right", attrs: { "aria-label": __("Next page") }, variant: "ghost", size: "sm", disabled: this.page_no >= pages, onclick: () => go(this.page_no + 1) }));
		const $right = $('<div class="qbs-sync-foot-right"></div>').appendTo(this.$foot);
		if (this.can_retry_here()) $right.append(frappe.ui.button({ label: __("Retry selected"), icon: "rotate-ccw", variant: "outline", onclick: () => this.retry() }));
	}

	page_numbers(pages) {
		if (pages <= 7) return Array.from({ length: pages }, (_v, i) => i + 1);
		const near = [1, this.page_no - 1, this.page_no, this.page_no + 1, pages].filter((n) => n >= 1 && n <= pages);
		const list = [...new Set(near)].sort((a, b) => a - b);
		return list.flatMap((n, i) => (i && n - list[i - 1] > 1 ? ["…", n] : [n]));
	}

	// ------------------------------------------------------------ actions

	// The changes of the filters are quiet until all are set; then one read (round 2).
	async clear_filters() {
		await this.quietly(() => Promise.all(["from_date", "to_date", "record_type", "direction"].map((key) => this.filters[key].set_value(""))));
		this.tab = "all";
		this.reset();
	}

	retry() {
		const checked = this.datatable ? this.datatable.rowmanager.getCheckedRows().map((i) => this.rows[+i]) : [];
		const names = checked.filter((row) => row.status === "Failed").map((row) => row.name);
		if (!names.length) {
			frappe.ui.toast({ message: __("Select a failed record first."), type: "warning" });
			return;
		}
		frappe
			.xcall(`${QBS_SYNC_PAGE}.retry_rows`, { connection: this.connection, names })
			.then(() => {
				frappe.ui.toast({ message: names.length === 1 ? __("QuickBooks tries 1 record again.") : __("QuickBooks tries {0} records again.", [names.length]) });
				// The ticks go, so the next timed read draws the new statuses (round 3).
				this.datatable?.rowmanager.checkAll(false);
				this.refresh(true);
			})
			.catch(() => {});
	}

	resume() {
		frappe
			.xcall(`${QBS_SYNC_PAGE}.resume_sync`, { connection: this.connection })
			.then(() => {
				frappe.ui.toast({ message: __("Sync runs again.") });
				this.refresh(true);
			})
			.catch(() => {});
	}

	export() {
		const args = this.args();
		const query = Object.entries(args)
			.filter(([key, value]) => value != null && value !== "" && !["start", "page_length"].includes(key))
			.map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
			.join("&");
		window.open(`/api/method/${QBS_SYNC_PAGE}.export_rows?${query}`);
	}
}
