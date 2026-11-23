// QuickBooks Review (SPEC 8, D19): the review queue of a connection. Tabs by category; each row
// shows the summary and the two totals, with the actions "Post as Journal Entry", "Link to an
// existing document", "Ignore with a reason", and "Try again". A bulk action works on the
// selected rows. A user who cannot write the connection sees the rows but no action.

const QBS_REVIEW_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_review.quickbooks_review";
const QBS_REVIEW_TABS = ["All", "Unsupported Structure", "Tax Not Mapped", "Total Mismatch", "Conflict", "Edit Held", "Closed Period", "Missing Mapping", "Region Limit"];
// The stored category, in plain words on the screen (closing UX review of phase 13).
const QBS_CATEGORY_LABELS = {
	All: __("All"),
	"Unsupported Structure": __("Cannot copy as is"),
	"Tax Not Mapped": __("Tax code not mapped"),
	"Total Mismatch": __("Totals differ"),
	Conflict: __("Changed on both sides"),
	"Edit Held": __("Changed after posting"),
	"Closed Period": __("Closed period"),
	"Missing Mapping": __("Account not mapped"),
	"Region Limit": __("Not supported in this country"),
};
const qbs_category_label = (category) => QBS_CATEGORY_LABELS[category] || __(category);
const QBS_ACTIONS = {
	journal: "Post as Journal Entry",
	link: "Link to an existing document",
	ignore: "Ignore with a reason",
	retry: "Try again",
	keep_qbo: "Keep QuickBooks",
	keep_erpnext: "Keep ERPNext",
};

frappe.pages["quickbooks-review"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("QuickBooks Review"), single_column: true });
	wrapper.qbs_review = new QuickBooksReview(page);
};

frappe.pages["quickbooks-review"].on_page_show = function (wrapper) {
	wrapper.qbs_review && wrapper.qbs_review.refresh();
};

class QuickBooksReview {
	constructor(page) {
		this.page = page;
		this.category = "All";
		this.start = 0;
		this.selected = new Set();
		const route = frappe.route_options || {};
		this.connection = page.add_field({ fieldname: "connection", label: __("Connection"), fieldtype: "Link", options: "QuickBooks Connection", default: route.connection, change: () => this.refresh() });
		frappe.route_options = null;
		this.$fields = $('<div class="qbs-review-fields"></div>').appendTo(page.main);
		this.$tabs = $('<div class="qbs-review-tabs"></div>').appendTo(page.main);
		this.$list = $('<div class="qbs-review-list"></div>').appendTo(page.main);
		this.$pager = $('<div class="qbs-review-pager"></div>').appendTo(page.main);
		// Refresh is not the main action of the page, so it is a plain button.
		page.set_secondary_action(__("Refresh"), () => this.refresh(), "refresh-cw");
		this.bulk = page.add_inner_button(__("Ignore selected"), () => this.bulk_ignore());
		this.bulk_retry = page.add_inner_button(__("Try selected again"), () => this.run_bulk(QBS_ACTIONS.retry));
	}

	async refresh() {
		let connection = this.connection.get_value();
		if (!connection) {
			const first = await frappe.db.get_value("QuickBooks Connection", {}, "name");
			if (first?.message?.name) return this.connection.set_value(first.message.name);
			this.$list.html(frappe.ui.empty_state({ icon: "plug", title: __("No connection yet"), description: __("Make a connection in QuickBooks Setup first.") }));
			return;
		}
		this.$list.html(frappe.ui.skeleton({ width: "100%", height: "200px" }));
		let data;
		try {
			data = await frappe.xcall(`${QBS_REVIEW_METHOD}.get_review`, { connection, category: this.category, start: this.start });
		} catch (e) {
			console.error(e);
			return this.show_error();
		}
		this.data = data;
		// Rule 4.4.6: an action that the user cannot run stays visible, disabled, with the reason.
		const reason = data.can_act ? "" : __("A QuickBooks Manager runs the actions.");
		[this.bulk, this.bulk_retry].forEach(($b) => $b.prop("disabled", !data.can_act).attr("title", reason));
		this.render_fields(data.unsynced_fields || []);
		this.render_tabs(data.counts);
		this.render_rows(data);
	}

	// D38, P9-S08: each custom field with no Field Map row shows once, not once for each document.
	render_fields(fields) {
		this.$fields.empty();
		if (!fields.length) return;
		const esc = frappe.utils.escape_html;
		const items = fields.map((f) => `<li>${esc(__(f.document_type))}: ${esc(__(f.label))}</li>`).join("");
		const $alert = frappe.ui.alert({
			title: fields.length === 1 ? __("1 custom field is not synced") : __("{0} custom fields are not synced", [fields.length]),
			description: __("QuickBooks gets no value of these fields. To sync one, add a field map on the Field Maps list."),
			theme: "yellow",
		});
		this.$fields.append($alert, $(`<ul class="qbs-review-field-list">${items}</ul>`));
	}

	render_tabs(counts) {
		this.$tabs.empty().append(
			frappe.ui.tab_buttons({
				label: __("Category"),
				type: "underline",
				value: this.category,
				options: QBS_REVIEW_TABS.filter((c) => c === "All" || counts[c]).map((c) => ({
					label: qbs_category_label(c),
					value: c,
					suffix: () => $('<span class="text-muted"></span>').text(` ${counts[c] || 0}`),
				})),
				on_change: (value) => {
					this.category = value;
					this.start = 0;
					this.selected.clear();
					this.refresh();
				},
			})
		);
	}

	render_rows(data) {
		this.$list.empty();
		this.datatable = null;
		if (!data.rows.length && this.start) {
			// An action emptied this page: step back to the page before.
			this.page_to(this.start - 50);
			return;
		}
		if (!data.rows.length) {
			this.$pager.empty();
			this.$list.append(
				frappe.ui.empty_state({
					icon: "check",
					title: __("No open review items"),
					description: __("Each QuickBooks record in this category posted or was closed."),
					actions: [{ label: __("Open QuickBooks Sync"), onclick: () => frappe.set_route("quickbooks-sync-monitor", { connection: this.connection.get_value() }) }],
				})
			);
			return;
		}
		if (!data.can_act) this.$list.append(frappe.ui.alert({ title: __("You can read the review items. A QuickBooks Manager runs the actions."), theme: "blue" }));
		const esc = frappe.utils.escape_html;
		// A held conflict (D17) has its own two actions: the user keeps one of the two versions.
		// An ERPNext document in review (outbound) takes Try again or Ignore with a reason.
		const choices = (category, direction, record_map) =>
			direction === "Outbound" && category !== "Conflict" && record_map
				? [
						[QBS_ACTIONS.ignore, __("Ignore")],
						[QBS_ACTIONS.retry, __("Try again")],
				  ]
				: category === "Conflict"
				? [
						[QBS_ACTIONS.keep_qbo, __("Keep QuickBooks")],
						[QBS_ACTIONS.keep_erpnext, __("Keep ERPNext")],
				  ]
				: [
						[QBS_ACTIONS.journal, __("Post as Journal Entry")],
						[QBS_ACTIONS.link, __("Link")],
						[QBS_ACTIONS.ignore, __("Ignore")],
						[QBS_ACTIONS.retry, __("Try again")],
				  ];
		const actions = (name, category, direction, record_map) =>
			choices(category, direction, record_map)
				.map(([action, label]) => {
					const off = data.can_act ? "" : ` disabled title="${esc(__("A QuickBooks Manager runs the actions."))}"`;
					return `<button class="btn btn-xs btn-default qbs-review-act" data-name="${esc(name)}" data-action="${esc(action)}"${off}>${esc(label)}</button>`;
				})
				.join(" ");
		const columns = [
			{ id: "category", name: __("Category"), width: 160, format: (value) => frappe.ui.badge.html({ label: qbs_category_label(value), theme: "orange" }) },
			{ id: "qbo_id", name: __("QuickBooks"), width: 130, format: (value, row, column, d) => esc(value ? `${d.type_label} ${value}` : `${__(d.document_type)} ${d.document_name}`) },
			{ id: "summary", name: __("Summary"), width: 240, format: (value) => `<span title="${esc(value)}">${esc(value)}</span>` },
			{ id: "qbo_total", name: __("QuickBooks Total"), width: 120, format: (value) => format_currency(value) },
			{ id: "erpnext_total", name: __("ERPNext Total"), width: 110, format: (value) => (value ? format_currency(value) : "") },
			{ id: "name", name: __("Actions"), width: 340, format: (value, row, column, d) => actions(value, d.category, d.direction, d.record_map) },
		].map((c) => ({ editable: false, dropdown: false, sortable: false, ...c }));
		const $host = $('<div class="qbs-review-table"></div>').appendTo(this.$list);
		this.datatable = new frappe.DataTable($host[0], {
			columns,
			data: data.rows,
			layout: "fixed",
			checkboxColumn: !!data.can_act,
			serialNoColumn: false,
			cellHeight: 40,
			disableReorderColumn: true,
		});
		this.$list.off("click", ".qbs-review-act").on("click", ".qbs-review-act", (e) => {
			const row = data.rows.find((r) => r.name === $(e.currentTarget).attr("data-name"));
			const action = $(e.currentTarget).attr("data-action");
			if (action === QBS_ACTIONS.link) return this.link(row);
			if (action === QBS_ACTIONS.ignore) return this.ignore([row.name]);
			this.run(row, action);
		});
		this.render_pager(data);
	}

	// The error state: the review items did not load (UX round 7 of phase 13).
	show_error() {
		// No old rows stay selectable: a bulk action needs rows that the user can see (round 8).
		this.datatable = null;
		this.data = null;
		[this.bulk, this.bulk_retry].forEach(($b) => $b.prop("disabled", true));
		this.$fields.empty();
		this.$tabs.empty();
		this.$pager.empty();
		this.$list.html(
			frappe.ui.empty_state({
				icon: "circle-alert",
				title: __("The review items did not load"),
				description: __("Check the connection, then try again."),
				actions: [{ label: __("Try again"), onclick: () => this.refresh() }],
			})
		);
	}

	checked() {
		if (!this.datatable || !this.data) return [];
		return this.datatable.rowmanager.getCheckedRows().map((index) => this.data.rows[index].name);
	}

	render_pager(data) {
		this.$pager.empty();
		const last = Math.min(this.start + data.rows.length, data.total);
		this.$pager.append($('<span class="text-muted"></span>').text(__("{0} to {1} of {2}", [this.start + 1, last, data.total])));
		this.$pager.append(
			frappe.ui.button({ label: __("Previous"), disabled: !this.start, onclick: () => this.page_to(this.start - 50) }),
			frappe.ui.button({ label: __("Next"), disabled: last >= data.total, onclick: () => this.page_to(this.start + 50) })
		);
	}

	page_to(start) {
		this.start = Math.max(0, start);
		this.selected.clear();
		this.refresh();
	}

	async run(row, action, extra = {}) {
		const result = await frappe.xcall(`${QBS_REVIEW_METHOD}.review_action`, { name: row.name, action, ...extra });
		const message = result.status === "Open" ? __("The record is still in review.") : __("The review item is closed.");
		frappe.ui.toast({ message, theme: result.status === "Open" ? "yellow" : "green" });
		this.refresh();
	}

	link(row) {
		const dialog = new frappe.ui.Dialog({
			title: __("Link to an existing document"),
			fields: [
				{ fieldname: "doctype", label: __("Document Type"), fieldtype: "Link", options: "DocType", reqd: 1 },
				{ fieldname: "docname", label: __("Document"), fieldtype: "Dynamic Link", options: "doctype", reqd: 1 },
			],
			primary_action_label: __("Link"),
			primary_action: (values) => {
				dialog.hide();
				this.run(row, QBS_ACTIONS.link, values);
			},
		});
		dialog.show();
	}

	ignore(names) {
		frappe.prompt(
			{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
			(values) => (names.length === 1 ? this.run({ name: names[0] }, QBS_ACTIONS.ignore, { reason: values.reason }) : this.run_bulk(QBS_ACTIONS.ignore, values.reason, names)),
			__("Ignore with a reason"),
			__("Ignore")
		);
	}

	bulk_ignore() {
		const names = this.checked();
		if (!names.length) return frappe.ui.toast({ message: __("Select the items first."), theme: "yellow" });
		this.ignore(names);
	}

	async run_bulk(action, reason, names) {
		names = names || this.checked();
		if (!names.length) return frappe.ui.toast({ message: __("Select the items first."), theme: "yellow" });
		await frappe.xcall(`${QBS_REVIEW_METHOD}.review_bulk`, { names, action, reason });
		this.selected.clear();
		frappe.ui.toast({ message: names.length === 1 ? __("The action runs on 1 item as a job. Refresh to see the result.") : __("The action runs on {0} items as a job. Refresh to see the result.", [names.length]) });
		this.refresh();
	}
}
