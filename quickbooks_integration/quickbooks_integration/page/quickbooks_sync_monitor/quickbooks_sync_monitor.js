// QuickBooks Sync (SPEC Phase 12, wireframe W8): the sync status of each record of one company.
// The layout and the components are the same as the TaxJar Transaction Sync page: a row of
// labelled filters, a summary strip in captioned groups, the desk tabs, and on each tab a table
// (DataTableManager) with the selection, Retry and Export above it and the pages under it.
// The head has only the title, as on TaxJar; "Checked {time}" is next to Resync and Export. Alerts show only when sync is paused, when the
// last check failed, or when the call budget is above 90 %. The server gives the status words, the
// same words as the document form. The page reads the data again every 30 seconds while it is
// visible, and when a retry job ends.

const QBS_SYNC_PAGE = "quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor.quickbooks_sync_monitor";
// The same event name as UPDATE_EVENT in engine/monitor_rows.py (a test keeps them equal).
const QBS_SYNC_PAGE_EVENT = "qbo_sync_monitor_update";
// The same labels as TAB_LABELS in engine/monitor_rows.py (a test keeps them equal). The tabs and
// the cards of the strip have the same order and the same groups, so a card is above its tab.
const QBS_SYNC_TABS = [
	{ key: "all", label: __("All Records") },
	{ key: "failed", label: __("Failed"), group_start: true },
	{ key: "in_review", label: __("In Review") },
	{ key: "queued", label: __("Queued") },
	{ key: "synced", label: __("Synced") },
	{ key: "excluded", label: __("Excluded"), group_start: true },
];
// The colour of a count: the colour of its status badge.
const QBS_SYNC_INDICATORS = { failed: "red", in_review: "orange", queued: "blue", synced: "green" };
// Three groups, as on the TaxJar page (All Transactions, In scope, Out of scope).
const QBS_SYNC_GROUPS = [
	{ label: __("All Records"), keys: ["all"] },
	{ label: __("In Scope"), keys: ["failed", "in_review", "queued", "synced"] },
	{ label: __("Out of Scope"), keys: ["excluded"] },
];
// The badge colour of the Transaction Status column, as on the TaxJar page. The server sends the
// translated word, so the keys are translated too.
const QBS_DOC_THEMES = { [__("Submitted")]: "blue", [__("Cancelled")]: "red", [__("Draft")]: "gray" };
// The activity of a record, in the fixed words of the Errors page.
const QBS_ACTIVITY = { ERPNext: __("Send to QuickBooks"), QuickBooks: __("Copy to ERPNext") };
const QBS_SYNC_FILTERS = ["from_date", "to_date", "record_type", "direction"];

frappe.pages["quickbooks-sync-monitor"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Activity"), single_column: true });
	wrapper.qbs_sync = new QuickBooksSync(page);
	$(wrapper).on("hide", () => wrapper.qbs_sync.on_hide());
};

frappe.pages["quickbooks-sync-monitor"].on_page_show = function (wrapper) {
	wrapper.qbs_sync.on_show();
};

// A relative time, or the date when the browser clock is behind the server (prettyDate gives "").
function qbs_when(datetime) {
	return frappe.datetime.prettyDate(datetime) || frappe.datetime.str_to_user(datetime);
}

class QuickBooksSync {
	constructor(page) {
		this.page = page;
		this.tab = "all";
		this.page_no = 1;
		this.page_length = 20;
		// The text of the search boxes of the table, by column, for each tab.
		this.search = {};
		this.on_update = (data) => this.updated(data);
		this.make_head();
		this.$body = $('<div class="qbs-sync"></div>').appendTo(page.main);
		this.$alerts = $('<div class="qbs-page-alerts"></div>').appendTo(this.$body);
		this.make_filters();
		this.$summary = $('<div class="qbs-sync-summary"></div>').appendTo(this.$body);
		this.make_tabs();
		this.$panel = $('<div class="qbs-page-panel"></div>').hide().appendTo(this.$body);
	}

	make_head() {
		// The head has only the title, and no menu, as on TaxJar (14 Dec 2026). The Company filter
		// picks the connection. The page reads its data again every 30 seconds and when a Resync job
		// ends, so it has no refresh button and shows no check time.
	}

	// Labelled controls, as on the TaxJar page: page.add_field() shows a placeholder only.
	make_filters() {
		const $row = $('<div class="qbs-filters"></div>').appendTo(this.$body);
		const field = (df) => {
			const control = frappe.ui.form.make_control({ df: { ...df, change: () => this.reset() }, parent: $row, only_input: false });
			control.refresh();
			return control;
		};
		this.filters = {
			// The first filter, as on TaxJar: the ERPNext company of a connection.
			company: field({ fieldtype: "Link", fieldname: "company", label: __("Company"), options: "Company", get_query: () => ({ filters: { name: ["in", this.companies || []] } }) }),
			// Which date the From Date and To Date filter: when the app synced the record, or the date of the transaction.
			date_based_on: field({
				fieldtype: "Select",
				fieldname: "date_based_on",
				label: __("Filter By"),
				options: [
					{ label: __("Activity Date"), value: "last_synced" },
					{ label: __("Transaction Date"), value: "transaction_date" },
				],
			}),
			from_date: field({ fieldtype: "Date", fieldname: "from_date", label: __("From Date") }),
			to_date: field({ fieldtype: "Date", fieldname: "to_date", label: __("To Date") }),
			record_type: field({ fieldtype: "Select", fieldname: "record_type", label: __("Type"), options: [{ label: __("All"), value: "" }] }),
			direction: field({
				fieldtype: "Select",
				fieldname: "direction",
				label: __("Activity"),
				options: [
					{ label: __("All"), value: "" },
					{ label: QBS_ACTIVITY.ERPNext, value: "to_qb" },
					{ label: QBS_ACTIVITY.QuickBooks, value: "from_qb" },
				],
			}),
		};
	}

	// The desk tabs. Each tab has its own table, built on the first visit to the tab.
	make_tabs() {
		// The marks of the Activity column: the desk tooltip with the name of each record. The table draws
		// its rows again as it scrolls, so each icon gets its tooltip on the first hover.
		this.$body.on("pointerover focusin", ".qbs-open-link, .qbs-record-type", (e) => {
			const el = e.currentTarget;
			if (el.qbs_tooltip) return;
			el.qbs_tooltip = new frappe.ui.Tooltip(el, { text: el.getAttribute("aria-label") || el.dataset.qboType });
			el.qbs_tooltip.onenter();
		});
		this.$tabs = $('<div class="qbs-page-tabs"></div>').appendTo(this.$body);
		this.panels = {};
		this.tables = {};
		this.popovers = [];
		this.tabs = new frappe.ui.Tabs({
			tabs: QBS_SYNC_TABS.map((tab) => ({
				label: tab.label,
				content: () => (this.panels[tab.key] = $('<div class="qbs-tab-panel"></div>')),
			})),
			on_change: (index) => this.select_tab(QBS_SYNC_TABS[index].key, false),
		});
		QBS_SYNC_TABS.forEach((tab, index) => {
			if (tab.group_start) this.tabs.tabs[index].button.classList.add("qbs-tab-group-start");
		});
		this.$tabs.append(this.tabs.$el);
		this.make_tab_actions();
		this.paginator = new quickbooks_integration.Paginator({
			$wrapper: $('<div class="qbs-pagination"></div>'),
			on_page: (page) => {
				this.page_no = page;
				this.refresh();
			},
			on_page_size: (size) => {
				this.page_length = size;
				this.page_no = 1;
				this.refresh();
			},
		});
	}

	// The selection count, Retry and Export, above the rows. Export is on each tab and is the last
	// one, so it keeps its place when the selection controls come and go.
	make_tab_actions() {
		this.$tab_actions = $('<div class="qbs-tab-actions"></div>');
		this.$selection = $('<div class="qbs-selection-actions"></div>').appendTo(this.$tab_actions);
		this.$selected = $('<span class="qbs-selection-count"></span>').appendTo(this.$selection);
		// The app's own sync mark (the icon of the QuickBooks sidebar header), as TaxJar's Resync uses
		// its sync mark: the refresh icon next to it reloads the page, so the two must not look alike.
		this.retry_button = new quickbooks_integration.ActionButton({ $wrapper: this.$selection, label: __("Resync"), icon: "arrow-left-right" });
		this.retry_button.set_action(() => this.retry());
		this.export_button = new quickbooks_integration.ExportButton({
			$wrapper: this.$tab_actions,
			method: `${QBS_SYNC_PAGE}.export_rows`,
			// The filters and the tab of the table, so the file is the table without the pages.
			get_args: () => {
				const { start, page_length, ...args } = this.args();
				return args;
			},
		});
	}

	async on_show() {
		const options = frappe.route_options || {};
		if (options.connection) {
			// A link names the connection: it wins over the company filter (round 1 of phase 12).
			this.connection = options.connection;
			await this.quietly(() => this.filters.company.set_value(""));
			this.follow_connection = true;
		}
		// The last 30 days by default, as on TaxJar. A link with its own dates wins.
		if (!this.dates_set) {
			this.dates_set = true;
			await this.quietly(async () => {
				await this.filters.date_based_on.set_value(options.date_based_on || "last_synced");
				await this.filters.from_date.set_value(options.from_date || frappe.datetime.add_days(frappe.datetime.get_today(), -30));
				await this.filters.to_date.set_value(options.to_date || frappe.datetime.get_today());
			});
		}
		if (QBS_SYNC_TABS.some((t) => t.key === options.tab)) this.go_to_tab(options.tab);
		frappe.route_options = null;
		clearInterval(this.timer);
		this.timer = setInterval(() => document.visibilityState === "visible" && this.refresh(true), 30000);
		frappe.realtime.off(QBS_SYNC_PAGE_EVENT, this.on_update);
		frappe.realtime.on(QBS_SYNC_PAGE_EVENT, this.on_update);
		this.refresh();
	}

	on_hide() {
		clearInterval(this.timer);
		frappe.realtime.off(QBS_SYNC_PAGE_EVENT, this.on_update);
		this.popovers.forEach((p) => p.hide());
	}

	// A retry job ended, or did not run: read the rows again (debounced: one read for a burst).
	updated(data) {
		if (!data || data.connection !== this.connection) return;
		if (data.message) frappe.ui.toast({ message: data.message, type: "warning", duration: 10000 });
		clearTimeout(this.update_timer);
		this.update_timer = setTimeout(() => this.refresh(true), 500);
	}

	args() {
		const values = { connection: this.connection || null, tab: this.tab, start: (this.page_no - 1) * this.page_length, page_length: this.page_length, search: this.search_args() };
		Object.entries(this.filters).forEach(([key, control]) => (values[key] = control.get_value() || null));
		// A link that names the connection wins once; after that the Company filter decides.
		if (values.company && !this.follow_connection) values.connection = null;
		return values;
	}

	// The search boxes as JSON for the server. A full date in the user format goes as YYYY-MM-DD.
	search_args() {
		const search = { ...(this.search[this.tab] || {}) };
		if (!Object.keys(search).length) return null;
		for (const key of ["last_synced", "transaction_date"]) {
			const date = search[key] && frappe.datetime.user_to_obj(search[key]);
			if (date && moment(date).isValid() && search[key].length === (frappe.sys_defaults?.date_format || "mm-dd-yyyy").length) search[key] = moment(date).format("YYYY-MM-DD");
		}
		return JSON.stringify(search);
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
		// Two reads can overlap (a filter change and the timer): only the newest one draws.
		const request = (this.request = (this.request || 0) + 1);
		// A read that the user started dims the old content until the new rows arrive.
		if (!quiet) this.$body.addClass("is-loading");
		let data;
		try {
			data = await frappe.xcall(`${QBS_SYNC_PAGE}.get_monitor`, this.args());
		} catch (e) {
			if (request === this.request) this.render_error(e);
			return;
		}
		if (request !== this.request) return;
		this.$body.removeClass("is-loading");
		this.data = data;
		if (!data.connection) return this.render_empty_page(this.filters.company.get_value());
		this.connection = data.connection;
		this.follow_connection = false;
		this.companies = data.companies || this.companies;
		// The Company filter shows the company of the connection on the page.
		if (data.company && this.filters.company.get_value() !== data.company) await this.quietly(() => this.filters.company.set_value(data.company));
		// The server gives the last page when the asked page is past the end (after a retry).
		if (data.start != null) this.page_no = Math.floor(data.start / this.page_length) + 1;
		await this.quietly(async () => {
			this.set_type_options(data.type_options || []);
		});
		// A timed read keeps the table while rows are ticked for Retry (round 2).
		const ticked = quiet && this.get_checked().length > 0;
		this.render(data, ticked);
	}

	set_type_options(options) {
		const control = this.filters.record_type;
		if (control.df.options.length > 1) return;
		control.df.options = [{ label: __("All"), value: "" }, ...options];
		control.refresh();
	}

	// ------------------------------------------------------------ render

	// A panel in place of the strip and the tabs: no connection, or a read that failed.
	show_panel(state) {
		this.$summary.hide();
		this.$tabs.hide();
		this.$alerts.empty();

		this.$panel.empty().append(frappe.ui.empty_state(state)).show();
	}

	hide_panel() {
		this.$panel.hide().empty();
		this.$summary.show();
		this.$tabs.show();
	}

	// The error state says what went wrong: the server message, or a plain sentence.
	render_error(error) {
		this.$body.removeClass("is-loading");
		// frappe.xcall shows the server message itself and often rejects with no value.
		// DOMParser reads the text of an HTML message and runs nothing in it.
		const raw = (error && (error.message || error.exc_type)) || "";
		const message = new DOMParser().parseFromString(String(raw), "text/html").body.textContent.trim() || __("ERPNext could not read the sync data. Try again.");
		this.show_panel({ icon: "circle-alert", title: __("The page could not load"), description: message, actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.refresh() }] });
	}

	render_empty_page(company) {
		const title = company ? __("{0} has no QuickBooks connection", [company]) : __("No QuickBooks company yet");
		this.show_panel({ icon: "plug", title, description: __("Set up QuickBooks first. Then the sync of each record shows here."), actions: [{ label: __("Add connection"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] });
	}

	render(data, keep_table) {
		this.hide_panel();
		const summary = data.summary;
		this.render_alerts(summary.alerts || []);
		this.render_summary(summary.tabs || {});
		this.export_button.set_state(data);
		if (keep_table) return;
		this.rows = data.rows || [];
		// The popover finds the row of a pill by its index.
		this.rows.forEach((row, i) => (row._index = i));
		this.render_table();
		const total_pages = Math.ceil((data.total || 0) / this.page_length);
		this.paginator.render({ page: this.page_no, total_pages, page_size: this.page_length });
		this.update_selection();
	}

	render_alerts(alerts) {
		this.$alerts.empty();
		alerts.forEach((alert) => {
			const opts = { title: alert.title, theme: alert.theme };
			if (alert.key === "paused") {
				// Resume is for a user who can change the connection; the others learn who can.
				if (this.data.can_write) opts.primary_action = { label: __("Resume"), variant: "outline", onclick: () => this.resume() };
				else opts.description = __("A QuickBooks Manager can resume it.");
			}
			if (alert.key === "poll" && alert.reconnect) opts.primary_action = { label: __("Reconnect"), variant: "outline", onclick: () => frappe.set_route("quickbooks-setup", { connection: this.connection, step: "connect" }) };
			this.$alerts.append(frappe.ui.alert(opts));
		});
	}

	// The cards in the order and the groups of the tabs. A count of zero is neutral: "0 failed" is
	// good news, so only a count above zero has the colour of its status.
	render_summary(tabs) {
		const label = (key) => QBS_SYNC_TABS.find((t) => t.key === key).label;
		const groups = QBS_SYNC_GROUPS.map((group) => ({
			label: group.label,
			cards: group.keys.map((key) => {
				const count = tabs[key] || 0;
				// The All group has one card, and its caption names it.
				// Each status keeps its colour, also at zero, as on TaxJar.
				return { label: key === "all" ? "" : label(key), value: count, value_key: key, indicator: QBS_SYNC_INDICATORS[key] || null };
			}),
		}));
		if (!this.summary) {
			this.summary = new quickbooks_integration.SummaryStrip({ $wrapper: this.$summary, groups, on_select: (card) => this.on_summary_select(card) });
		} else {
			this.summary.update(groups);
		}
		this.summary.set_active(this.tab);
	}

	// Each card counts one tab, so a click opens that tab. A click on the open card keeps it open.
	on_summary_select(card) {
		if (!card) return this.summary.set_active(this.tab);
		this.go_to_tab(card.value_key);
		this.refresh();
	}

	// The state of a tab change, from a click on a tab or on a card.
	select_tab(key, from_card) {
		this.tab = key;
		this.page_no = 1;
		this.summary?.set_active(key);
		this.popovers.forEach((p) => p.hide());
		if (!from_card) this.refresh();
	}

	// silent: the caller reads the page itself after the change.
	go_to_tab(key) {
		this.tabs.set_active(QBS_SYNC_TABS.findIndex((t) => t.key === key), { silent: true });
		this.select_tab(key, true);
	}

	// ------------------------------------------------------------ table

	// Each column has a default width. The table uses the "ratio" layout, where a width is a share
	// of the page width, so the columns keep these shares and still fill the row.
	get_columns() {
		const dash = '<span class="text-muted">-</span>';
		const esc = frappe.utils.escape_html;
		return [
			// The two dates fit their headers: when the app synced the record, then the date of the transaction.
			{ label: __("Activity Date"), fieldname: "last_synced", width: 115, _html: (value) => (value ? esc(frappe.datetime.str_to_user(value.slice(0, 10))) : dash) },
			{ label: __("Transaction Date"), fieldname: "transaction_date", width: 138, _html: (value) => (value ? esc(frappe.datetime.str_to_user(String(value).slice(0, 10))) : dash) },
			// The activity right after the date: when, then which way, then what. A narrow column of
			// the two marks and the arrow, centred; the words are in the desk tooltip.
			{ label: __("Activity"), fieldname: "origin", width: 80, fixed: true, align: "center", _html: (value, row) => this.activity_cell(row) },
			// The ERPNext type on every row; the tooltip gives the QuickBooks words.
			{ label: __("Type"), fieldname: "type", width: 150, _html: (value, row) => `<span class="qbs-record-type" tabindex="0" data-qbo-type="${esc(__("QuickBooks: {0}", [row.qbo_type || ""]))}">${esc(value || "")}</span>` },
			{ label: __("Party"), fieldname: "party", width: 180, _html: (value) => (value ? esc(value) : dash) },
			{ label: __("Amount"), fieldname: "amount", width: 110, align: "right", _html: (value, row) => (value == null ? dash : esc(format_currency(value, row.currency))) },
			// The state of the ERPNext document, then the state of its sync, as on TaxJar.
			{ label: __("Transaction Status"), fieldname: "doc_status", width: 150, _html: (value) => (value ? frappe.ui.badge.html({ label: value, theme: QBS_DOC_THEMES[value] || "gray" }) : dash) },
			{ label: __("Sync Status"), fieldname: "status", width: 130, _html: (value, row) => this.status_cell(row) },
		];
	}

	// The same columns on each tab (W8). Each tab keeps its own table, because the tick column is
	// fixed when the table is made.
	render_table() {
		const key = this.tab;
		const $panel = this.panels[key];
		if (!this.tables[key]) {
			this.tables[key] = new quickbooks_integration.DataTableManager({
				$wrapper: $panel,
				columns: this.get_columns(),
				data: this.rows,
				// Each column has a search box; the server searches each one (monitor.search_of).
				// A search box on every column, as on TaxJar; the server searches each one, also Party and
				// Transaction Status, which come from the documents (monitor.search_of).
				searchable: ["last_synced", "transaction_date", "origin", "type", "party", "amount", "doc_status", "status"],
				// No `fit`: the columns share the width of the page, as on the TaxJar page.
				options: {
					// The ticks show only where Retry can act on them.
					checkboxColumn: this.can_retry_here(),
					layout: "ratio",
					noDataMessage: __("No records found"),
				},
				on_check_row: () => this.update_selection(),
				on_filter_change: (search) => {
					this.search[key] = search;
					this.page_no = 1;
					this.refresh();
				},
			});
			this.bind_popover($panel);
		} else {
			this.tables[key].refresh(this.rows);
		}
		// One set of actions and one paginator move to the open tab, in the padding of its table.
		this.$tab_actions.prependTo($panel);
		this.paginator.$wrapper.appendTo($panel);
	}

	get table() {
		return this.tables[this.tab];
	}

	// The Activity column (owner decision of 14 Dec 2026): the two marks in the order of the sync,
	// with the arrow. Each mark opens the record in its own system, and its tooltip names the record.
	// A mark whose system does not have the record yet is not a link.
	activity_cell(row) {
		const esc = frappe.utils.escape_html;
		if (!QBS_ACTIVITY[row.origin]) return '<span class="text-muted">-</span>';
		const mark = (system) => {
			const erpnext = system === "ERPNext";
			const logo = erpnext ? "/assets/erpnext/images/erpnext-logo.svg" : "/assets/quickbooks_integration/images/quickbooks-logo.svg";
			const img = `<img class="qbs-activity-logo" src="${logo}" alt="">`;
			const href = erpnext ? row.document_name && `/desk/${frappe.router.slug(row.document_type)}/${encodeURIComponent(row.document_name)}` : row.qbo_url;
			if (!href) return `<span class="qbs-open-off">${img}</span>`;
			const label = erpnext
				? __("Open {0} {1} in ERPNext", [__(row.document_type), row.document_label || row.document_name])
				: row.qbo_id
					? __("Open {0} {1} in QuickBooks", [row.qbo_type, row.qbo_id])
					: __("Open {0} in QuickBooks", [row.qbo_type]);
			return `<a class="qbs-open-link" href="${esc(href)}" ${erpnext ? "" : 'target="_blank" rel="noopener noreferrer"'} aria-label="${esc(label)}">${img}</a>`;
		};
		const [from, to] = row.origin === "ERPNext" ? ["ERPNext", "QuickBooks"] : ["QuickBooks", "ERPNext"];
		return `<span class="qbs-activity qbs-activity-links">${mark(from)}${frappe.utils.icon("arrow-right", "xs")}${mark(to)}</span>`;
	}



	// The pill, and an info icon where a reason waits behind the status. A synced row opens its
	// time on the pill itself. A row with nothing to say has no popover.
	status_cell(row) {
		const index = row._index;
		if (!this.has_card(row)) return frappe.ui.badge.html({ label: row.label, theme: row.theme });
		// The icon follows the Sync Status (server: show_info), so two rows in one state look the same.
		if (!row.show_info) return frappe.ui.badge.html({ label: row.label, theme: row.theme, css_class: "qbs-status-trigger", attrs: { "data-row": index } });
		const pill = frappe.ui.badge.html({ label: row.label, theme: row.theme });
		return `${pill}<button type="button" class="qbs-status-icon qbs-status-trigger" data-row="${index}" aria-label="${frappe.utils.escape_html(__("Details"))}">${frappe.utils.icon("info", "sm")}</button>`;
	}

	has_card(row) {
		return !!(row.reason || row.text || row.last_synced || row.review_item || row.qbo_id || (row.api_logs || []).length);
	}

	bind_popover($panel) {
		this.popovers.push(
			new quickbooks_integration.StatusPopover({
				$wrapper: $panel,
				selector: ".qbs-status-trigger",
				content: ($trigger) => {
					const row = this.rows[+$trigger.attr("data-row")];
					return row ? this.status_card(row) : null;
				},
			})
		);
	}

	// The reason or the time of the sync, then one menu row for each place to go (P12-S11): the
	// review item, the API log, and the record in QuickBooks. Each row has its icon, as the rows of
	// a desk dropdown; a row that leaves the desk ends in the external-link icon.
	status_card(row) {
		const $card = $("<div></div>");
		const text = row.reason || row.text || (row.status === "Synced" && row.last_synced ? __("Synced {0}", [qbs_when(row.last_synced)]) : "");
		if (text) $('<div class="qbs-status-text"></div>').text(text).appendTo($card);
		const $links = $('<div class="qbs-status-links"></div>').appendTo($card);
		const link = (href, label, mark, external) => {
			const $a = $('<a class="qbs-status-link"></a>').attr("href", href).appendTo($links);
			$a.append(mark, $("<span></span>").text(label));
			if (external) $a.attr({ target: "_blank", rel: "noopener noreferrer" }).append($('<span class="qbs-status-ext"></span>').html(frappe.utils.icon("external-link", "xs")));
		};
		const icon = (name) => $('<span class="qbs-card-mark"></span>').html(frappe.utils.icon(name, "xs"));
		// A row in review is fixed on its review item: that link comes first.
		if (row.review_item) link(`/desk/quickbooks-review-item/${encodeURIComponent(row.review_item)}`, __("Open the review item"), icon("circle-alert"));
		// The calls of this record only (14 Dec 2026): one call opens its log, more open the list of
		// those calls. A record with no call of its own has no link: the list of every call around
		// the sync was not about it.
		const logs = row.api_logs || [];
		if (logs.length === 1) link(`/desk/quickbooks-api-log/${encodeURIComponent(logs[0])}`, __("API log"), icon("scroll-text"));
		else if (logs.length) link(`/desk/quickbooks-api-log?name=${encodeURIComponent(JSON.stringify(["in", logs]))}`, __("API log ({0})", [logs.length]), icon("scroll-text"));
		if (row.qbo_id && row.qbo_url) link(row.qbo_url, __("Open in QuickBooks"), $('<img class="qbs-status-logo" alt="">').attr("src", "/assets/quickbooks_integration/images/quickbooks-logo.svg"), true);
		if (!$links.children().length) $links.remove();
		return $card;
	}

	// ------------------------------------------------------------ selection and actions

	can_retry_here() {
		return !!(this.data && this.data.can_write) && ["all", "failed"].includes(this.tab);
	}

	get_checked() {
		return this.table?.get_checked_items().filter(Boolean) || [];
	}

	// The count of ticked rows beside Retry; the count that Retry acts on is in its confirm. A tab
	// with no ticks has no selection controls; Export stays.
	update_selection() {
		if (!this.can_retry_here()) return this.$selection.hide();
		this.$selection.show();
		const checked = this.get_checked();
		this.$selected.text(checked.length ? __("{0} selected", [checked.length]) : "");
		const tabs = (this.data && this.data.summary && this.data.summary.tabs) || {};
		let reason = "";
		// A queued record that waits too long (Not sent) can be retried too.
		if (!checked.length) reason = tabs.failed === 0 && !tabs.queued ? __("No record failed, so there is nothing to retry.") : __("Select the failed records to retry.");
		else if (!checked.some((row) => row.can_retry)) reason = __("Only a failed record can be tried again.");
		this.retry_button.disabled_title = reason;
		this.retry_button.toggle_disabled(!!reason);
	}

	// Retry sends records to QuickBooks: the confirm names the count it acts on, which can be less
	// than the ticked rows (only a failed record, or a queued one with no job, can be tried again).
	retry() {
		const names = this.get_checked()
			.filter((row) => row.can_retry)
			.map((row) => row.name);
		if (!names.length) return;
		const question = names.length === 1 ? __("Retry 1 record with QuickBooks?") : __("Retry {0} records with QuickBooks?", [names.length]);
		frappe.confirm(question, () => this.send_retry(names));
	}

	send_retry(names) {
		return frappe
			.xcall(`${QBS_SYNC_PAGE}.retry_rows`, { connection: this.connection, names })
			.then((r) => {
				const n = (r && r.queued) || 0;
				// The rows changed after the page read them: none waits for a retry now.
				if (!n) return frappe.ui.toast({ message: __("Only a failed record can be tried again."), type: "warning" });
				// Blue: the retry is queued, not done. The rows change when the job ends.
				frappe.ui.toast({ message: n === 1 ? __("QuickBooks tries 1 record again.") : __("QuickBooks tries {0} records again.", [n]), type: "info" });
				// The ticks go, so the next read draws the new statuses (round 3).
				this.table?.clear_checked_items();
				this.refresh(true);
			})
			.catch(() => {});
	}

	resume() {
		return frappe
			.xcall(`${QBS_SYNC_PAGE}.resume_sync`, { connection: this.connection })
			.then(() => {
				frappe.ui.toast({ message: __("Sync runs again."), type: "success" });
				this.refresh(true);
			})
			.catch(() => {});
	}
}
