// QuickBooks Sync (SPEC Phase 12, wireframe W8): the sync status of each record of one company.
// The layout and the components are the same as the TaxJar Transaction Sync page: a row of
// labelled filters, a summary strip in captioned groups, the desk tabs, and on each tab a table
// (DataTableManager) with the selection, Retry and Export above it and the pages under it.
// The head has "Checked {time}" and a refresh icon. Alerts show only when sync is paused, when the
// last check failed, or when the call budget is above 90 %. The server gives the status words, the
// same words as the document form. The page reads the data again every 30 seconds while it is
// visible, and when a retry job ends.

const QBS_SYNC_PAGE = "quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor.quickbooks_sync_monitor";
// The same event name as UPDATE_EVENT in engine/monitor_rows.py (a test keeps them equal).
const QBS_SYNC_PAGE_EVENT = "qbo_sync_monitor_update";
// The same labels as TAB_LABELS in engine/monitor_rows.py (a test keeps them equal). The tabs and
// the cards of the strip have the same order and the same groups, so a card is above its tab.
const QBS_SYNC_TABS = [
	{ key: "all", label: __("All") },
	{ key: "failed", label: __("Failed"), group_start: true },
	{ key: "in_review", label: __("In review") },
	{ key: "queued", label: __("Queued"), group_start: true },
	{ key: "synced", label: __("Synced"), group_start: true },
	{ key: "excluded", label: __("Excluded") },
];
// The colour of a count: the colour of its status badge.
const QBS_SYNC_INDICATORS = { failed: "red", in_review: "orange", queued: "blue", synced: "green" };
const QBS_SYNC_GROUPS = [
	{ label: __("All"), keys: ["all"] },
	{ label: __("Needs attention"), keys: ["failed", "in_review"] },
	{ label: __("In progress"), keys: ["queued"] },
	{ label: __("Done"), keys: ["synced", "excluded"] },
];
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
		const $actions = $(this.page.custom_actions).removeClass("hide");
		// The shared company selector: the first item on the right of the page head, as on Errors and
		// Reconciliation. It replaces the Company filter, which stays hidden and holds no value.
		this.picker = new quickbooks_integration.CompanyPicker({
			page: this.page,
			on_change: async (c) => {
				this.connection = c.name;
				await this.quietly(() => this.filters.company.set_value(""));
				this.reset();
			},
		});
		this.$checked = $('<span class="qbs-sync-checked text-muted"></span>');
		// The icon reads the page again; it does not start a check of QuickBooks.
		const $refresh = frappe.ui.button({ icon: "refresh-cw", tooltip: __("Refresh"), variant: "ghost", size: "sm", onclick: () => this.refresh() });
		$actions.append($('<div class="qbs-sync-head"></div>').append(this.$checked, $refresh));
		// A phone hides the head actions; the page menu holds them too.
		this.page.add_menu_item(__("Refresh"), () => this.refresh());
		this.page.add_menu_item(__("Export"), () => this.export_button.download());
		// The records behind this page, and the API log: not in the sidebar, so the menu links them.
		[
			["QuickBooks Record Map", __("Record Map")],
			["QuickBooks Sync Run", __("Sync Runs")],
			["QuickBooks Review Item", __("Review Items")],
			["QuickBooks Webhook Event", __("Webhook Events")],
			["QuickBooks Tax Map", __("Tax Maps")],
			["QuickBooks Connection", __("Connections")],
			["QuickBooks API Log", __("API log")],
		].forEach(([doctype, label]) => {
			// The connection list has no connection field; the other lists filter on it.
			const filter = () => (this.connection && doctype !== "QuickBooks Connection" ? { connection: this.connection } : {});
			this.page.add_menu_item(label, () => frappe.set_route("List", doctype, filter()), false, null, true, __("Lists"));
		});
		// The log settings (how long the API log keeps its rows): no longer in the sidebar.
		if (frappe.model.can_read("QuickBooks Settings")) this.page.add_menu_item(__("Log settings"), () => frappe.set_route("Form", "QuickBooks Settings"));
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
			// Kept for links that name a company; the company selector of the head replaces it.
			company: field({ fieldtype: "Link", fieldname: "company", label: __("Company"), options: "Company", hidden: 1 }),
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
		quickbooks_integration.activity_tooltips(this.$body, QBS_ACTIVITY);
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
		this.retry_button = new quickbooks_integration.ActionButton({ $wrapper: this.$selection, label: __("Retry"), icon: "rotate-ccw" });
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
		if (values.company) values.connection = null;
		return values;
	}

	// The search boxes as JSON for the server. A full date in the user format goes as YYYY-MM-DD.
	search_args() {
		const search = { ...(this.search[this.tab] || {}) };
		if (!Object.keys(search).length) return null;
		const date = search.last_synced && frappe.datetime.user_to_obj(search.last_synced);
		if (date && moment(date).isValid() && search.last_synced.length === (frappe.sys_defaults?.date_format || "mm-dd-yyyy").length) search.last_synced = moment(date).format("YYYY-MM-DD");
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
		this.picker.set(data.connection);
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
		this.$checked.text("");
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
		this.show_panel({ icon: "plug", title, description: __("Set up QuickBooks first. Then the sync of each record shows here."), actions: [{ label: __("Add company"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] });
	}

	render(data, keep_table) {
		this.hide_panel();
		const summary = data.summary;
		this.$checked.text(summary.last_poll ? __("Checked {0}", [qbs_when(summary.last_poll)]) : __("Not checked yet"));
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
				return { label: key === "all" ? "" : label(key), value: count, value_key: key, indicator: count > 0 ? QBS_SYNC_INDICATORS[key] : null };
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

	get_columns() {
		const dash = '<span class="text-muted">-</span>';
		const esc = frappe.utils.escape_html;
		return [
			{ label: __("Date"), fieldname: "last_synced", _html: (value) => (value ? esc(frappe.datetime.str_to_user(value.slice(0, 10))) : dash) },
			// The activity right after the date: when, then which way, then what. A narrow column of
			// the two marks and the arrow, centred; the words are in the desk tooltip.
			{ label: __("Activity"), fieldname: "origin", fixed: true, align: "center", _html: (value) => (QBS_ACTIVITY[value] ? quickbooks_integration.activity_html(value, QBS_ACTIVITY[value], true) : dash) },
			{ label: __("Record"), fieldname: "type", _html: (value) => esc(value || "") },
			{ label: __("Transaction ID"), fieldname: "document", _html: (value, row) => this.document_cell(row) },
			{ label: __("Amount"), fieldname: "amount", align: "right", _html: (value, row) => (value == null ? dash : esc(format_currency(value, row.currency))) },
			{ label: __("Status"), fieldname: "status", _html: (value, row) => this.status_cell(row) },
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
				searchable: ["last_synced", "origin", "type", "document", "amount", "status"],
				fit: true,
				options: {
					// The ticks show only where Retry can act on them.
					checkboxColumn: this.can_retry_here(),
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

	document_cell(row) {
		const esc = frappe.utils.escape_html;
		if (row.document_name) return `<a href="/desk/${frappe.router.slug(row.document_type)}/${encodeURIComponent(row.document_name)}">${esc(row.document_label || row.document_name)}</a>`;
		// A record with no ERPNext document: its type and QuickBooks number (UX round 2). It opens
		// QuickBooks in a new tab, so it has the arrow.
		const label = row.qbo_id ? __("{0} #{1} in QuickBooks", [row.type, row.qbo_id]) : __("{0} in QuickBooks", [row.type]);
		return `<a href="${esc(row.qbo_url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
	}

	// The pill, and an info icon where a reason waits behind the status. A synced row opens its
	// time on the pill itself. A row with nothing to say has no popover.
	status_cell(row) {
		const index = row._index;
		if (!this.has_card(row)) return frappe.ui.badge.html({ label: row.label, theme: row.theme });
		if (!row.reason) return frappe.ui.badge.html({ label: row.label, theme: row.theme, css_class: "qbs-status-trigger", attrs: { "data-row": index } });
		const pill = frappe.ui.badge.html({ label: row.label, theme: row.theme });
		return `${pill}<button type="button" class="qbs-status-icon qbs-status-trigger" data-row="${index}" aria-label="${frappe.utils.escape_html(__("Details"))}">${frappe.utils.icon("info", "sm")}</button>`;
	}

	has_card(row) {
		return !!(row.reason || row.text || row.last_synced || row.review_item || row.qbo_id);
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
		if (row.log_from) link(`/desk/quickbooks-api-log?connection=${encodeURIComponent(this.connection)}&creation=${encodeURIComponent(JSON.stringify(["between", [row.log_from, row.log_to]]))}`, __("API log"), icon("scroll-text"));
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
