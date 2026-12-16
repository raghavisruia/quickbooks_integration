// Reconciliation (the "Books check" design of 4 Dec 2026): does ERPNext agree with QuickBooks? It replaces the
// QuickBooks Reconciliation report. Desk components only, except the grouped comparison list,
// which the component explorer does not have (approved by the owner on 4 Dec 2026):
// - the page head: breadcrumbs "Connections / Reconciliation", and "Check again" as the primary
//   action;
// - two pickers (subtle buttons with a desk dropdown): the company and the stored run;
// - the verdict: a desk alert, green or yellow, with the two counts in its footer;
// - the tabs: desk tab buttons with the number of rows that differ; "Only differences" is a switch;
// - a check with a run as of today also has an "As of" switch;
// - the list: group headers, one row for each record type, account, party, or item, and a yellow
//   desk alert under a row that has a note.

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
		this.view = "opening";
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
		this.page.clear_primary_action();
		if (!data.connection) {
			return this.render_state({ icon: "plug", title: __("No QuickBooks company yet"), description: __("Set up QuickBooks first. Then the reconciliation shows here."), actions: [{ label: __("Add connection"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] });
		}
		// "Check again" needs a finished migration and the right to change the connection.
		if (data.can_write && data.migration_complete) this.page.set_primary_action(__("Check again"), () => this.check_again(), "refresh-cw");
		this.render_pickers();
		if (!data.run) {
			return this.render_state({ icon: "scale", title: __("The books are not checked yet"), description: __("The check runs at the end of the migration, on the Move data step of the company setup.") });
		}
		this.render_verdict();
		if (!data.tabs.some((t) => t.key === this.tab)) this.tab = data.tabs[0]?.key;
		this.render_toolbar();
		this.render_list();
	}

	render_state(state) {
		this.$body.append($('<div class="qbs-books-state"></div>').append(frappe.ui.empty_state(state)));
	}

	// The pickers of the body: the company, then the run. Each is a subtle button that opens a desk
	// dropdown.
	render_pickers() {
		const data = this.data;
		const $row = $('<div class="qbs-books-pickers"></div>').appendTo(this.$body);
		this.picker.set(data.connection, $row);
		if (!data.runs.length) return;
		const when = (r) => frappe.datetime.str_to_user(r.checked_on);
		const $run = frappe.ui.button({ label: when(data.run || data.runs[0]), icon: "history", icon_right: "chevron-down", variant: "subtle", size: "sm" }).appendTo($row);
		this.dropdown($run, data.runs.map((r) => ({ label: `${when(r)} · ${r.match ? __("Match") : __("Differs")}`, onclick: () => this.open({ run: r.name }) })));
	}

	dropdown($trigger, options) {
		const dropdown = new frappe.ui.Dropdown({ trigger: $trigger[0], align: "start", options });
		$trigger.on("click", () => dropdown.open());
	}

	open(changes) {
		Object.assign(this, changes);
		this.refresh();
	}

	// The verdict: a desk alert, with the counts of the two main checks in its footer.
	render_verdict() {
		const data = this.data;
		const checked = frappe.datetime.prettyDate(data.run.checked_on) || frappe.datetime.str_to_user(data.run.checked_on);
		const stats = $('<div class="qbs-books-stats"></div>');
		data.stats.forEach((s) => {
			const $stat = $('<div class="qbs-books-stat"></div>').appendTo(stats);
			$('<div class="qbs-books-stat-value"></div>').text(`${s.ok}/${s.total}`).appendTo($stat);
			$('<div class="qbs-books-stat-label"></div>').text(s.label).appendTo($stat);
		});
		const title = data.match ? __("Your books match") : data.differs === 1 ? __("1 thing does not match yet") : __("{0} things do not match yet", [data.differs]);
		const description = data.match ? __("QuickBooks and ERPNext agree on every record and balance. Checked {0}.", [checked]) : __("Fix the rows that differ, then check again. Checked {0}.", [checked]);
		this.$body.append(frappe.ui.alert({ title, description, theme: data.match ? "green" : "yellow", footer: stats }));
	}

	render_toolbar() {
		const tab = this.current_tab();
		const $bar = $('<div class="qbs-books-toolbar"></div>').appendTo(this.$body);
		frappe.ui
			.tab_buttons({
				label: __("Checks"),
				value: this.tab,
				options: this.data.tabs.map((t) => ({ label: t.label, value: t.key, suffix: () => $('<span class="qbs-books-tab-count"></span>').text(t.differs ? String(t.differs) : "") })),
				on_change: (value) => this.open({ tab: value, view: "opening" }),
			})
			.appendTo($bar);
		const $right = $('<div class="qbs-books-toolbar-right"></div>').appendTo($bar);
		// A check that also ran as of today: a switch between the two dates.
		if (tab.views.today) {
			frappe.ui
				.tab_buttons({
					label: __("As of"),
					value: this.view,
					options: [
						{ label: __("Opening date"), value: "opening" },
						{ label: __("Today"), value: "today" },
					],
					on_change: (value) => this.open({ view: value }),
				})
				.appendTo($right);
		}
		const toggle = frappe.ui.form.make_control({ df: { fieldtype: "Switch", fieldname: "only_diff", label: __("Only differences"), change: () => this.open({ only_diff: !!toggle.get_value() }) }, parent: $('<div class="qbs-books-switch"></div>').appendTo($right), render_input: true });
		toggle.refresh();
		toggle.set_input(this.only_diff ? 1 : 0);
	}

	current_tab() {
		return this.data.tabs.find((t) => t.key === this.tab) || this.data.tabs[0];
	}

	// The grouped comparison list: the one part that the component explorer has no component for.
	render_list() {
		const tab = this.current_tab();
		const groups = tab.views[this.view] || tab.views.opening;
		const $list = $('<div class="qbs-books-list" role="table"></div>').appendTo(this.$body);
		const $head = $('<div class="qbs-books-row qbs-books-head" role="row"></div>').appendTo($list);
		const logo = (image, label, shape) => frappe.ui.avatar({ image, label, size: "xs", shape });
		$head.append(
			$("<span></span>").text(BOOKS_FIRST_COLUMN[tab.key] || ""),
			$('<span class="qbs-books-num"></span>').append(logo("/assets/quickbooks_integration/images/quickbooks-logo.svg", "QuickBooks"), $("<span></span>").text(__("QuickBooks"))),
			$('<span class="qbs-books-num"></span>').append(logo("/assets/erpnext/images/erpnext-logo.svg", "ERPNext", "square"), $("<span></span>").text(__("ERPNext"))),
			$('<span class="qbs-books-num"></span>').text(__("Difference"))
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
