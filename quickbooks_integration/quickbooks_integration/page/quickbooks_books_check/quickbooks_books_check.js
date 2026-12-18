// Reconciliation (the "Books check" design of 4 Dec 2026): does ERPNext agree with QuickBooks? It replaces the
// QuickBooks Reconciliation report. Desk components only, except the grouped comparison list,
// which the component explorer does not have (approved by the owner on 4 Dec 2026):
// - the page head: breadcrumbs "Connections / Reconciliation";
// - the header row (owner design of 18 Dec 2026): the company picker and "Last checked …" on the
//   left; an icon button with the earlier checks and "Check again" (the one solid button) on the right;
// - the verdict: a desk alert, green or yellow, with the two counts in its footer;
// - the tabs: desk tab buttons with no count, alone on their row;
// - a tab with balances as of today: an "As of" menu, on its own row on the right; today is the default;
// - the list: group headers, one row for each record type, account, party, or item, and a yellow
//   desk alert under a row that has a note. A filter button in the Difference header shows only
//   the rows that differ.

const BOOKS_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_books_check.quickbooks_books_check";
const BOOKS_FIRST_COLUMN = {
	records: __("Record type"),
	balances: __("Account"),
	parties: __("Customer or supplier"),
	stock: __("Item"),
	other: __("Check"),
};

frappe.pages["quickbooks-books-check"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Reconciliation"), single_column: true });
	wrapper.books_check = new QuickBooksBooksCheck(page);
};

frappe.pages["quickbooks-books-check"].on_page_show = function (wrapper) {
	wrapper.books_check.on_show();
};

class QuickBooksBooksCheck {
	constructor(page) {
		this.page = page;
		this.tab = "records";
		this.view = "today";
		this.only_diff = false;
		this.show_empty = false;
		this.$body = $('<div class="qbs-books"></div>').appendTo(page.main);
		// The shared company selector: at the top of the body, next to the run picker.
		this.picker = new quickbooks_integration.CompanyPicker({ on_change: (c) => this.open({ connection: c.name, run: null }) });
	}

	on_show() {
		const options = frappe.route_options || {};
		frappe.route_options = null;
		if (options.connection && options.connection !== this.connection) Object.assign(this, { connection: options.connection, run: null });
		this.refresh();
	}

	async refresh() {
		let data;
		try {
			data = await frappe.xcall(`${BOOKS_METHOD}.get_books_check`, { connection: this.connection || null, run: this.run || null });
		} catch (e) {
			return this.render_state({ icon: "circle-alert", title: __("The reconciliation could not load"), description: __("Read the message, then try again."), actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.refresh() }] });
		}
		this.data = data;
		this.connection = data.connection;
		this.run = data.run && data.run.name;
		this.render();
	}

	render() {
		const data = this.data;
		// After the desk sets the page title, so the crumb of the setup stays.
		this.page.set_breadcrumbs([{ label: __("Connections"), onclick: () => frappe.set_route("quickbooks-setup") }, { label: __("Reconciliation") }]);
		this.$body.empty();
		if (!data.connection) {
			return this.render_state({ icon: "plug", title: __("No QuickBooks company yet"), description: __("Set up QuickBooks first. Then the reconciliation shows here."), actions: [{ label: __("Add connection"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] });
		}
		this.render_header();
		if (!data.run) {
			return this.render_state({ icon: "scale", title: __("The books are not checked yet"), description: __("The check runs at the end of the migration, on the Move data step of the company setup.") });
		}
		this.render_verdict();
		if (!data.tabs.some((t) => t.key === this.tab)) this.tab = data.tabs[0]?.key;
		this.render_toolbar();
		this.render_date_menu();
		this.render_list();
	}

	render_state(state) {
		this.$body.append($('<div class="qbs-books-state"></div>').append(frappe.ui.empty_state(state)));
	}

	// The header row: the company and when the books were last checked on the left; the earlier
	// checks (an icon button) and "Check again" on the right.
	render_header() {
		const data = this.data;
		const $row = $('<div class="qbs-books-header"></div>').appendTo(this.$body);
		const $left = $('<div class="qbs-books-header-left"></div>').appendTo($row);
		this.picker.set(data.connection, $left);
		const latest = data.runs[0];
		if (latest) $('<span class="qbs-books-checked"></span>').text(__("Last checked {0}", [this.when(latest)])).appendTo($left);
		const $right = $('<div class="qbs-books-header-right"></div>').appendTo($row);
		if (data.runs.length) {
			const $history = frappe.ui.button({ icon: "history", variant: "subtle", tooltip: __("Earlier checks") }).appendTo($right);
			this.dropdown($history, [{ group: __("Earlier checks"), options: data.runs.map((r, i) => this.run_option(r, i === 0)) }], "end");
		}
		// "Check again" needs a finished migration and the right to change the connection.
		if (data.can_write && data.migration_complete) {
			frappe.ui.button({ label: __("Check again"), icon: "refresh-cw", variant: "solid", onclick: () => this.check_again() }).appendTo($right);
		}
		// An earlier check is open: say so, with the way back to the latest.
		if (data.run && !data.latest) {
			const $older = $('<div class="qbs-books-older"></div>').appendTo(this.$body);
			$("<span></span>").text(__("Showing the check of {0}", [frappe.datetime.str_to_user(data.run.checked_on)])).appendTo($older);
			frappe.ui.button({ label: __("Back to latest"), variant: "ghost", size: "sm", onclick: () => this.open({ run: null }) }).appendTo($older);
		}
	}

	when(run) {
		return frappe.datetime.prettyDate(run.checked_on) || frappe.datetime.str_to_user(run.checked_on);
	}

	run_option(run, latest) {
		const result = run.match ? __("Match") : run.differs === 1 ? __("1 differs") : __("{0} differ", [run.differs || 0]);
		return {
			label: frappe.datetime.str_to_user(run.checked_on),
			description: latest ? __("{0} · latest", [result]) : result,
			selected: this.data.run && run.name === this.data.run.name,
			onclick: () => this.open({ run: run.name }),
		};
	}

	dropdown($trigger, options, align = "start") {
		const dropdown = new frappe.ui.Dropdown({ trigger: $trigger[0], align, options });
		$trigger.on("click", () => dropdown.open());
	}

	open(changes) {
		Object.assign(this, changes);
		this.refresh();
	}

	// The verdict: a desk alert, with the counts of the two main checks in its footer.
	render_verdict() {
		const data = this.data;
		const stats = $('<div class="qbs-books-stats"></div>');
		data.stats.forEach((s) => {
			const $stat = $('<div class="qbs-books-stat"></div>').appendTo(stats);
			$('<div class="qbs-books-stat-value"></div>').text(`${s.ok}/${s.total}`).appendTo($stat);
			$('<div class="qbs-books-stat-label"></div>').text(s.label).appendTo($stat);
		});
		const title = data.match ? __("Your books match") : data.differs === 1 ? __("1 thing does not match yet") : __("{0} things do not match yet", [data.differs]);
		const description = data.match ? __("QuickBooks and ERPNext agree on every record and balance.") : __("Fix the rows that differ, then check again.");
		this.$body.append(frappe.ui.alert({ title, description, theme: data.match ? "green" : "yellow", footer: stats }));
	}

	// The tabs, alone on their row.
	render_toolbar() {
		const $bar = $('<div class="qbs-books-toolbar"></div>').appendTo(this.$body);
		frappe.ui
			.tab_buttons({
				label: __("Checks"),
				value: this.tab,
				// No count on a tab (owner decision of 18 Dec 2026): the verdict above gives the numbers.
				options: this.data.tabs.map((t) => ({ label: t.label, value: t.key })),
				on_change: (value) => this.open({ tab: value }),
			})
			.appendTo($bar);
	}

	// The day the balances are compared on: a menu on its own row, on the right, for a tab that
	// also has balances as of today.
	view_of(tab) {
		return tab.views.today && this.view === "today" ? "today" : "opening";
	}

	render_date_menu() {
		const tab = this.current_tab();
		if (!tab.views.today) return;
		const dates = this.data.dates || {};
		const day = (key) => (dates[key] ? frappe.datetime.str_to_user(dates[key]) : "");
		const view = this.view_of(tab);
		const label = view === "today" ? __("As of today · {0}", [day("today")]) : __("As of the opening date · {0}", [day("opening")]);
		const $row = $('<div class="qbs-books-date"></div>').appendTo(this.$body);
		const $menu = frappe.ui.button({ label, icon_right: "chevron-down", variant: "subtle", size: "sm" }).appendTo($row);
		this.dropdown(
			$menu,
			[
				{ label: __("Opening date · {0}", [day("opening")]), description: __("The balances the move started from"), selected: view === "opening", onclick: () => this.open({ view: "opening" }) },
				{ label: __("Today · {0}", [day("today")]), description: __("After every copied transaction"), selected: view === "today", onclick: () => this.open({ view: "today" }) },
			],
			"end"
		);
	}

	current_tab() {
		return this.data.tabs.find((t) => t.key === this.tab) || this.data.tabs[0];
	}

	// The grouped comparison list: the one part that the component explorer has no component for.
	render_list() {
		const tab = this.current_tab();
		const groups = tab.views[this.view_of(tab)];
		const $list = $('<div class="qbs-books-list" role="table"></div>').appendTo(this.$body);
		const $head = $('<div class="qbs-books-row qbs-books-head" role="row"></div>').appendTo($list);
		const logo = (image, label, shape) => frappe.ui.avatar({ image, label, size: "xs", shape });
		$head.append(
			$("<span></span>").text(BOOKS_FIRST_COLUMN[tab.key] || ""),
			$('<span class="qbs-books-num"></span>').append(logo("/assets/quickbooks_integration/images/quickbooks-logo.svg", "QuickBooks"), $("<span></span>").text(__("QuickBooks"))),
			$('<span class="qbs-books-num"></span>').append(logo("/assets/erpnext/images/erpnext-logo.svg", "ERPNext", "square"), $("<span></span>").text(__("ERPNext"))),
			$('<span class="qbs-books-num"></span>').append(
				$("<span></span>").text(__("Difference")),
				// The filter of the column: show only the rows that differ.
				frappe.ui.button({
					icon: "funnel",
					variant: this.only_diff ? "subtle" : "ghost",
					size: "sm",
					tooltip: this.only_diff ? __("Show all rows") : __("Show only differences"),
					onclick: () => this.open({ only_diff: !this.only_diff }),
				}).attr("aria-pressed", this.only_diff ? "true" : "false")
			)
		);
		let hidden = 0;
		let shown = 0;
		groups.forEach((group) => {
			let rows = group.rows;
			if (this.only_diff) rows = rows.filter((r) => !r.ok);
			if (!this.show_empty && !this.only_diff) {
				hidden += rows.filter((r) => r.empty && r.ok).length;
				rows = rows.filter((r) => !r.empty || !r.ok);
			}
			if (!rows.length) return;
			shown += rows.length;
			const differs = group.rows.filter((r) => !r.ok).length;
			const $group = $('<div class="qbs-books-group"></div>').appendTo($list);
			$group.append($("<span></span>").text(group.name), $('<span class="qbs-books-group-note"></span>').text(differs === 1 ? __("1 differs") : differs ? __("{0} differ", [differs]) : group.rows.length === 1 ? __("1 matches") : __("{0} match", [group.rows.length])));
			rows.forEach((row) => this.render_row($list, row));
		});
		if (!shown) $list.append($('<div class="qbs-books-empty"></div>').text(this.only_diff ? __("No differences. Everything here matches.") : __("This check has no rows.")));
		if (tab.key === "records" && !this.only_diff && (hidden || this.show_empty)) {
			this.$body.append(
				frappe.ui.button({
					label: this.show_empty ? __("Hide empty lists") : __("{0} empty lists hidden (0 in both)", [hidden]),
					icon: this.show_empty ? "chevron-up" : "chevron-down",
					variant: "ghost",
					size: "sm",
					onclick: () => this.open({ show_empty: !this.show_empty }),
				})
			);
		}
	}

	render_row($list, row) {
		const value = (n) => (row.integer ? format_number(n, null, 0) : format_currency(n, this.data.currency));
		const $row = $(`<div class="qbs-books-row ${row.ok ? "" : "is-diff"}" role="row"></div>`).appendTo($list);
		$('<span class="qbs-books-name"></span>').append(frappe.utils.icon(row.ok ? "check" : "circle-alert", "sm"), $("<span></span>").text(row.name)).appendTo($row);
		$('<span class="qbs-books-num"></span>').text(value(row.qbo)).appendTo($row);
		$('<span class="qbs-books-num"></span>').text(value(row.erpnext)).appendTo($row);
		$('<span class="qbs-books-num qbs-books-diff"></span>').text(row.difference ? value(row.difference) : "—").appendTo($row);
		if (!row.note) return;
		const action = row.action === "review" ? { label: __("Review"), variant: "outline", onclick: () => frappe.set_route("quickbooks-review", { connection: this.connection }) } : undefined;
		$('<div class="qbs-books-note"></div>').append(frappe.ui.alert({ title: row.note, theme: "yellow", primary_action: action })).appendTo($list);
	}

	// The check runs as a job. The page reads the runs again until the new run is stored.
	check_again() {
		const before = this.data.runs[0]?.name;
		frappe
			.xcall(`${BOOKS_METHOD}.check_again`, { connection: this.connection })
			.then(() => {
				frappe.ui.toast({ message: __("ERPNext checks the books again. The result shows here when the check ends."), type: "info" });
				let tries = 0;
				const poll = () =>
					frappe.xcall(`${BOOKS_METHOD}.get_books_check`, { connection: this.connection }).then((data) => {
						if (data.runs[0]?.name !== before) return this.open({ run: data.runs[0].name });
						if (++tries < 40) setTimeout(poll, 5000);
					});
				setTimeout(poll, 5000);
			})
			.catch(() => {});
	}
}
