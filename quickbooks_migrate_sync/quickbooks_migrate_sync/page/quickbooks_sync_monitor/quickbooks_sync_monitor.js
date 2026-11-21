// QuickBooks Sync Monitor (SPEC 8): the sync status of each record of a connection.
// Counts for each status tab, server-side filters and paging, an Excel export, a bulk retry,
// the call budget meter, the alerts, and a live refresh.

const QBS_MONITOR_METHOD = "quickbooks_migrate_sync.quickbooks_migrate_sync.page.quickbooks_sync_monitor.quickbooks_sync_monitor";
const QBS_MONITOR_TABS = ["All", "Queued", "Synced", "Failed", "In Review", "Conflict", "Excluded"];
const QBS_STATUS_THEME = { Synced: "green", Failed: "red", "In Review": "orange", Conflict: "red", Excluded: "gray", Queued: "blue" };
const QBS_PAGE = 50;

frappe.pages["quickbooks-sync-monitor"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("QuickBooks Sync Monitor"), single_column: true });
	wrapper.qbs_monitor = new QuickBooksSyncMonitor(page);
};

frappe.pages["quickbooks-sync-monitor"].on_page_show = function (wrapper) {
	wrapper.qbs_monitor && wrapper.qbs_monitor.start_timer();
	wrapper.qbs_monitor && wrapper.qbs_monitor.refresh();
};

class QuickBooksSyncMonitor {
	constructor(page) {
		this.page = page;
		this.status = "All";
		this.start = 0;
		this.selected = new Set();
		this.make_filters();
		this.$body = $('<div class="qbs-monitor"></div>').appendTo(page.main);
		this.$alerts = $('<div class="qbs-monitor-alerts"></div>').appendTo(this.$body);
		this.$cards = $('<div class="qbs-monitor-cards"></div>').appendTo(this.$body);
		this.$tabs = $('<div class="qbs-monitor-tabs"></div>').appendTo(this.$body);
		this.$table = $('<div class="qbs-monitor-table"></div>').appendTo(this.$body);
		this.$pager = $('<div class="qbs-monitor-pager"></div>').appendTo(this.$body);
		page.set_primary_action(__("Refresh"), () => this.refresh(), "refresh-cw");
		page.add_inner_button(__("Export to Excel"), () => this.export());
		this.retry_button = page.add_inner_button(__("Retry selected"), () => this.retry());
		// Live refresh while the page is open; the timer stops when the user leaves the page.
		$(this.page.wrapper).on("hide", () => clearInterval(this.timer));
	}

	start_timer() {
		clearInterval(this.timer);
		this.timer = setInterval(() => document.visibilityState === "visible" && this.refresh(true), 30000);
	}

	make_filters() {
		const route = frappe.route_options || {};
		this.fields = {
			connection: this.page.add_field({ fieldname: "connection", label: __("Connection"), fieldtype: "Link", options: "QuickBooks Connection", default: route.connection, change: () => this.reset() }),
			entity: this.page.add_field({ fieldname: "entity", label: __("QuickBooks Entity"), fieldtype: "Data", change: () => this.reset() }),
			origin: this.page.add_field({ fieldname: "origin", label: __("Origin"), fieldtype: "Select", options: ["", "QuickBooks", "ERPNext"], change: () => this.reset() }),
			from_date: this.page.add_field({ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", change: () => this.reset() }),
			to_date: this.page.add_field({ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", change: () => this.reset() }),
		};
		frappe.route_options = null;
	}

	args() {
		const values = {};
		Object.entries(this.fields).forEach(([key, field]) => (values[key] = field.get_value() || null));
		return values;
	}

	reset() {
		this.start = 0;
		this.selected.clear();
		this.refresh();
	}

	async refresh(quiet) {
		const args = this.args();
		if (!args.connection) {
			const first = await frappe.db.get_value("QuickBooks Connection", {}, "name");
			if (first?.message?.name) return this.fields.connection.set_value(first.message.name);
			this.$table.html(frappe.ui.empty_state({ icon: "plug", title: __("No connection yet"), description: __("Make a connection in QuickBooks Setup first.") }));
			return;
		}
		if (!quiet) this.$table.html(frappe.ui.skeleton({ width: "100%", height: "240px" }));
		// frappe.ui.stat_cards and its style are in a lazy desk bundle.
		await frappe.require(["desk_charts.bundle.js", "desk_charts.bundle.css"]);
		const data = await frappe.xcall(`${QBS_MONITOR_METHOD}.get_monitor`, { ...args, status: this.status, start: this.start });
		this.data = data;
		// Rule 4.4.6: an action that the user cannot run stays visible, disabled, with the reason.
		this.retry_button.prop("disabled", !data.can_write || this.status !== "Failed");
		this.retry_button.attr("title", !data.can_write ? __("A QuickBooks Manager can retry.") : this.status !== "Failed" ? __("Open the Failed tab to select records.") : "");
		this.render_alerts(data.summary);
		this.render_cards(data.summary);
		this.render_tabs(data.summary.counts);
		this.render_rows(data);
	}

	render_alerts(summary) {
		this.$alerts.empty();
		if (summary.paused) this.$alerts.append(frappe.ui.alert({ title: __("The connection is paused, so no poll runs."), theme: "yellow" }));
		(summary.alerts || []).forEach((alert) => this.$alerts.append(frappe.ui.alert({ title: alert.title, theme: alert.theme })));
	}

	render_cards(summary) {
		const counts = summary.counts;
		const budget = summary.budget || {};
		const meter = budget.budget
			? frappe.ui.progress({ value: Math.min(100, Math.round((budget.ratio || 0) * 100)), label: __("{0} of {1} calls", [budget.used, budget.budget]), hint: true })
			: __("No budget set");
		this.$cards.empty().append(
			frappe.ui.stat_cards({
				items: [
					{ label: __("Synced"), value: counts.Synced, dot: "var(--green-500)" },
					{ label: __("Failed"), value: counts.Failed, dot: "var(--red-500)", onclick: () => this.set_status("Failed") },
					{ label: __("In Review"), value: counts["In Review"], dot: "var(--orange-500)", onclick: () => this.set_status("In Review") },
					{ label: __("Last poll"), value: summary.last_poll ? frappe.datetime.prettyDate(summary.last_poll) : null, caption: summary.mode },
					{ label: __("Call budget this month"), value: meter },
				],
			})
		);
	}

	set_status(status) {
		this.status = status;
		this.reset();
	}

	render_tabs(counts) {
		this.$tabs.empty().append(
			frappe.ui.tab_buttons({
				label: __("Status"),
				type: "underline",
				value: this.status,
				options: QBS_MONITOR_TABS.map((status) => ({
					label: __(status),
					value: status,
					suffix: () => $('<span class="text-muted"></span>').text(` ${counts[status] || 0}`),
				})),
				on_change: (value) => this.set_status(value),
			})
		);
	}

	render_rows(data) {
		if (!data.rows.length) {
			this.datatable = null;
			this.$table.html(frappe.ui.empty_state({ icon: "list", title: __("No records"), description: __("No record has this status under the filters.") }));
			this.$pager.empty();
			return;
		}
		const esc = frappe.utils.escape_html;
		const link = (href, text) => `<a href="${esc(href)}">${esc(text)}</a>`;
		const columns = [
			{ id: "qbo_entity", name: __("Entity"), width: 150 },
			{ id: "qbo_id", name: __("QuickBooks"), width: 110, format: (value, row, column, data) => `<a target="_blank" rel="noopener" href="${esc(data.qbo_url)}">${esc(value)}</a>` },
			{ id: "document_name", name: __("Document"), width: 240, format: (value, row, column, data) => (value ? link(frappe.utils.get_form_link(data.document_type, value), `${__(data.document_type)} ${value}`) : "") },
			{ id: "status", name: __("Status"), width: 110, format: (value) => frappe.ui.badge.html({ label: __(value), theme: QBS_STATUS_THEME[value] || "gray" }) },
			{ id: "reason", name: __("Reason"), width: 280, format: (value) => esc(value || "") },
			{ id: "last_synced", name: __("Last synced"), width: 160, format: (value) => (value ? esc(frappe.datetime.str_to_user(value)) : "") },
			{
				id: "log",
				name: __("Log"),
				width: 90,
				format: (value, row, column, data) => (data.log_from ? `<a href="#" class="qbs-log-link" data-name="${esc(data.name)}">${esc(__("API log"))}</a>` : ""),
			},
		].map((c) => ({ editable: false, dropdown: false, sortable: false, ...c }));
		this.$table.empty();
		this.datatable = new frappe.DataTable(this.$table[0], {
			columns,
			data: data.rows,
			layout: "fixed",
			checkboxColumn: !!data.can_write && this.status === "Failed",
			serialNoColumn: false,
			noDataMessage: __("No records"),
			disableReorderColumn: true,
		});
		this.$table.off("click", ".qbs-log-link").on("click", ".qbs-log-link", (e) => {
			e.preventDefault();
			const row = this.data.rows.find((r) => r.name === $(e.currentTarget).attr("data-name"));
			frappe.set_route("List", "QuickBooks API Log", { connection: this.args().connection, creation: ["between", [row.log_from, row.log_to]] });
		});
		this.render_pager(data);
	}

	checked() {
		if (!this.datatable || !this.data) return [];
		return this.datatable.rowmanager.getCheckedRows().map((index) => this.data.rows[index].name);
	}

	render_pager(data) {
		const last = Math.min(this.start + QBS_PAGE, data.total);
		this.$pager.empty().append($('<span class="text-muted"></span>').text(__("{0} to {1} of {2}", [this.start + 1, last, data.total])));
		const prev = frappe.ui.button({ label: __("Previous"), size: "sm", disabled: !this.start, onclick: () => this.page_to(this.start - QBS_PAGE) });
		const next = frappe.ui.button({ label: __("Next"), size: "sm", disabled: last >= data.total, onclick: () => this.page_to(this.start + QBS_PAGE) });
		this.$pager.append(prev, next);
	}

	page_to(start) {
		this.start = Math.max(0, start);
		this.refresh();
	}

	export() {
		const args = { ...this.args(), status: this.status };
		const query = new URLSearchParams(Object.entries(args).filter(([, v]) => v)).toString();
		window.open(`/api/method/${QBS_MONITOR_METHOD}.export_rows?${query}`);
	}

	async retry() {
		this.selected = new Set(this.checked());
		if (!this.selected.size) {
			frappe.ui.toast({ message: __("Select the failed records to retry first."), theme: "yellow" });
			return;
		}
		await frappe.xcall(`${QBS_MONITOR_METHOD}.retry_rows`, { connection: this.args().connection, names: [...this.selected] });
		frappe.ui.toast({ message: __("The retry of {0} records runs as a job. Refresh to see the result.", [this.selected.size]) });
		this.reset();
	}
}
