// Errors (design of 4 Dec 2026; the route stays quickbooks-review): the open review items of a
// connection, grouped by cause. Each group says why its records stopped and has one fix button;
// each row shows the direction, the record and its amount, the detail, Open, its first action,
// and the other actions in a "⋯" menu. The server decides which actions fit a row. A user who
// cannot write the connection reads the rows with no actions. While the page is visible it reads
// again every 30 s.
//
// Desk components: breadcrumbs, buttons, the dropdown, avatars, alerts, dialogs, and the empty
// state. The grouped list is the page's own (owner decision of 4 Dec 2026), in the card box style
// of QuickBooks Setup.

const QBS_REVIEW_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_review.quickbooks_review";
const QBS_REVIEW_BULK_DONE = "qbo_review_bulk_done";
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
// Why the records of a group stopped, and what fixes them.
const QBS_CATEGORY_WHY = {
	"Unsupported Structure": __("ERPNext cannot hold these records as they are in QuickBooks. Edit them in QuickBooks, or skip them."),
	"Tax Not Mapped": __("These documents use a tax that has no match in the other system. Map it once, and each document that uses it can sync."),
	"Total Mismatch": __("The total in ERPNext differs from the total in QuickBooks. Check the lines and the taxes, then try again."),
	Conflict: __("The record changed in both systems. Keep one of the two versions."),
	"Edit Held": __("These documents changed in QuickBooks after posting, and they have payments in ERPNext, so the change cannot apply by itself. Update them in ERPNext, then try again."),
	"Closed Period": __("These records fall in a closed accounting period. Open the period, or post them as a journal entry."),
	"Missing Mapping": __("An account of these records has no match in ERPNext. Map it, then try again."),
	"Region Limit": __("ERPNext does not support these records for the country of this company. Skip them, or post them as a journal entry."),
};
const qbs_category_label = (category) => QBS_CATEGORY_LABELS[category] || __(category);
// The groups in the order of the design: the cause with one fix for many records first.
const QBS_GROUP_ORDER = ["Tax Not Mapped", "Missing Mapping", "Edit Held", "Conflict", "Total Mismatch", "Closed Period", "Unsupported Structure", "Region Limit"];
const QBS_ACTIONS = {
	journal: "Post as Journal Entry",
	link: "Link to an existing document",
	ignore: "Ignore with a reason",
	retry: "Try again",
	keep_qbo: "Keep QuickBooks",
	keep_erpnext: "Keep ERPNext",
};
// The row buttons. An ellipsis says that a dialog asks for more first.
const QBS_ACTION_LABELS = {
	[QBS_ACTIONS.retry]: __("Try again"),
	[QBS_ACTIONS.journal]: __("Post as Journal Entry"),
	[QBS_ACTIONS.link]: __("Link…"),
	[QBS_ACTIONS.ignore]: __("Skip…"),
	[QBS_ACTIONS.keep_qbo]: __("Keep QuickBooks"),
	[QBS_ACTIONS.keep_erpnext]: __("Keep ERPNext"),
};
const QBS_ERRORS_PAGE_LENGTH = 500;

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
		this.item = null;
		// The connection of the page: the company picker in the head sets it.
		const self = this;
		this.connection = {
			value: null,
			get_value: () => self.connection.value,
			set_value: (value) => {
				self.connection.value = value;
				self.reset();
				return Promise.resolve();
			},
		};
		const $head = $('<div class="qbs-errors-head"></div>').appendTo($(page.custom_actions).removeClass("hide"));
		// The shared company selector: in the body, below the heading.
		this.picker = new quickbooks_integration.CompanyPicker({ on_change: (c) => this.connection.set_value(c.name) });
		$head.append(frappe.ui.button({ icon: "refresh-cw", tooltip: __("Refresh"), variant: "ghost", size: "sm", onclick: () => this.refresh() }));
		this.$body = $('<div class="qbs-errors"></div>').appendTo(page.main);
		this.$body.on("click", ".qbs-review-more", (e) => this.open_more(e.currentTarget));
		frappe.ui.Tooltip.delegate(this.$body, ".qbs-review-more", { text: __("More actions") });
		frappe.realtime.on(QBS_REVIEW_BULK_DONE, (result) => this.bulk_done(result));
	}

	// A link can name the connection, the category, or one item (the form of a review item).
	on_show() {
		const route = frappe.route_options || {};
		frappe.route_options = null;
		if (route.connection) this.connection.value = route.connection;
		this.item = route.item || null;
		this.focus = route.category || null;
		clearInterval(this.timer);
		this.timer = setInterval(() => document.visibilityState === "visible" && this.refresh(true), 30000);
		this.refresh();
	}

	on_hide() {
		clearInterval(this.timer);
	}

	reset() {
		Object.assign(this, { item: null, data: null });
		this.refresh();
	}

	show_all() {
		this.item = null;
		this.refresh();
	}

	// No row is ticked on this page, so a timed read waits only while a dialog is open.
	checked_rows() {
		return [];
	}

	async refresh(quiet) {
		if (!this.connection.get_value()) await this.pick_connection();
		const connection = this.connection.get_value();
		if (!connection) return this.render_state({ icon: "plug", title: __("No QuickBooks company yet"), description: __("Set up QuickBooks first. Then the records that need you show here."), actions: [{ label: __("Add connection"), variant: "solid", onclick: () => frappe.set_route("quickbooks-setup") }] });
		if (quiet && window.cur_dialog?.display) return;
		const request = (this.request = (this.request || 0) + 1);
		let data;
		try {
			data = await frappe.xcall(`${QBS_REVIEW_METHOD}.get_review`, { connection, category: "All", start: 0, item: this.item || null, page_length: QBS_ERRORS_PAGE_LENGTH });
		} catch (e) {
			if (request !== this.request) return;
			const raw = (e && (e.message || e.exc_type)) || "";
			const reason = new DOMParser().parseFromString(String(raw), "text/html").body.textContent.trim();
			return this.render_state({ icon: "circle-alert", title: __("The errors did not load"), description: reason || __("ERPNext could not read the review items. Try again."), actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.refresh() }] });
		}
		if (request !== this.request) return;
		this.data = data;
		this.item = data.item;
		this.render();
	}

	async pick_connection() {
		const first = await frappe.db.get_value("QuickBooks Connection", {}, "name");
		this.connection.value = first?.message?.name || null;
	}

	render_state(state) {
		this.$body.empty().append($('<div class="qbs-errors-state"></div>').append(frappe.ui.empty_state(state)));
	}

	render() {
		const data = this.data;
		this.page.set_breadcrumbs([{ label: __("QuickBooks"), onclick: () => frappe.set_route("quickbooks") }, { label: __("Exceptions") }]);
		this.$body.empty();
		// The company selector first, then the heading with no count (owner decision of 14 Dec 2026).
		this.render_picker();
		$('<div class="qbs-errors-title"></div>').append($("<h2></h2>").text(__("Exceptions"))).appendTo(this.$body);
		this.render_notes(data);
		if (!data.rows.length) {
			return this.$body.append(frappe.ui.empty_state({ icon: "circle-check", title: __("Nothing to fix"), description: __("Each record went through, or its item is closed."), actions: [{ label: __("Open Activity"), variant: "outline", onclick: () => frappe.set_route("quickbooks-sync-monitor", { connection: this.connection.get_value() }) }] }));
		}
		QBS_GROUP_ORDER.forEach((category) => {
			const rows = data.rows.filter((r) => r.category === category);
			if (rows.length) this.render_group(category, rows);
		});
		if (this.focus) {
			this.$body.find(`[data-category="${this.focus}"]`)[0]?.scrollIntoView({ block: "start" });
			this.focus = null;
		}
	}

	render_picker() {
		this.picker.set(this.connection.get_value(), $('<div class="qbs-page-company"></div>').appendTo(this.$body));
	}

	render_notes(data) {
		if (data.item) this.$body.append(frappe.ui.alert({ title: __("This page shows one item: {0}.", [data.item]), theme: "blue", primary_action: { label: __("Show all errors"), variant: "outline", onclick: () => this.show_all() } }));
		if (!data.can_act) this.$body.append(frappe.ui.alert({ title: __("You can read the errors. A QuickBooks Manager runs the actions.") }));
		if (data.unsynced_fields?.length) this.render_fields_note(data.unsynced_fields);
	}

	// D38, P9-S08: the custom fields with no Field Map row. A dismissal lasts until the count changes.
	render_fields_note(fields) {
		const key = `qbs_fields_note:${this.connection.get_value()}`;
		if (localStorage.getItem(key) === String(fields.length)) return;
		const opts = {
			title: fields.length === 1 ? __("1 custom field is not synced.") : __("{0} custom fields are not synced.", [fields.length]),
			icon: "info",
			dismissible: true,
			on_dismiss: () => localStorage.setItem(key, String(fields.length)),
		};
		if (frappe.model.can_create("QuickBooks Field Map")) opts.primary_action = { label: __("Map fields"), variant: "outline", onclick: () => frappe.set_route("quickbooks-setup", { connection: this.connection.get_value(), step: "fields" }) };
		this.$body.append(frappe.ui.alert(opts));
	}

	// One cause: its title and count, why its records stopped, its one fix, and its rows.
	render_group(category, rows) {
		const $section = $('<section class="qbs-errors-group"></section>').attr("data-category", category).appendTo(this.$body);
		const $head = $('<div class="qbs-errors-group-head"></div>').appendTo($section);
		const $text = $('<div class="qbs-errors-group-text"></div>').appendTo($head);
		const $title = $('<div class="qbs-errors-group-title"></div>').append($("<span></span>").text(qbs_category_label(category))).appendTo($text);
		// Why the records stopped: in the desk tooltip of an info icon, so the page stays quiet.
		if (QBS_CATEGORY_WHY[category]) {
			const $why = $('<span class="qbs-errors-why" tabindex="0" role="img"></span>').attr("aria-label", QBS_CATEGORY_WHY[category]).html(frappe.utils.icon("info", "sm")).appendTo($title);
			frappe.ui.tooltip($why, { text: QBS_CATEGORY_WHY[category], text_align: "start" });
		}
		// A table: the same columns in every group, so each row reads the same way.
		const $box = $('<div class="qbs-errors-box" role="table"></div>').appendTo($section);
		const $head_row = $('<div class="qbs-errors-row qbs-errors-head" role="row"></div>').appendTo($box);
		[__("Activity"), __("Record"), __("Transaction ID"), __("Amount"), __("Reason"), ""].forEach((label) => $('<span role="columnheader"></span>').text(label).appendTo($head_row));
		rows.forEach((row) => this.render_row($box, row));
	}

	// "Changed after posting": the steps to fix it in ERPNext, then the same Try again.
	how_to_fix(retry_rows) {
		const dialog = new frappe.ui.Dialog({
			title: __("How to fix a change after posting"),
			fields: [{ fieldtype: "HTML", fieldname: "steps" }],
			primary_action_label: !retry_rows.length ? __("Close") : retry_rows.length === 1 ? __("Try again") : __("Try all again"),
			primary_action: () => {
				dialog.hide();
				if (retry_rows.length) this.confirm_retry(retry_rows, 0);
			},
		});
		const $list = $('<ol class="qbs-errors-steps"></ol>');
		[
			__("Open the document in ERPNext and cancel its payment."),
			__("Amend the document with the change from QuickBooks, and submit it."),
			__("Submit the payment again against the new document."),
			__("Click Try again. ERPNext then links the record to QuickBooks."),
		].forEach((step) => $("<li></li>").text(step).appendTo($list));
		dialog.fields_dict.steps.$wrapper.append($list);
		dialog.show();
	}

	// One row of the table: the activity, the record, its transaction ID, its amount, the reason,
	// and the actions (open, then the first action and the ⋯ menu).
	render_row($box, row) {
		const $row = $('<div class="qbs-errors-row" role="row"></div>').appendTo($box);
		const cell = (css, text) => $(`<span class="${css}" role="cell"></span>`).text(text || "").appendTo($row);
		$('<span class="qbs-errors-activity" role="cell"></span>').html(quickbooks_integration.activity_html(row.direction === "Outbound" ? "ERPNext" : "QuickBooks", this.activity_of(row))).appendTo($row);
		cell("qbs-errors-type", row.type_label || "");
		cell("qbs-errors-id", this.record_label(row, false) || "—");
		const amount = row.qbo_total || row.erpnext_total;
		cell("qbs-errors-amount", amount ? format_currency(amount, row.currency) : "—");
		cell("qbs-errors-detail", row.summary || "");
		const $acts = $('<span class="qbs-errors-actions" role="cell"></span>').appendTo($row);
		const open = this.open_target(row);
		if (open) $acts.append(frappe.ui.button({ icon: "arrow-up-right", variant: "ghost", size: "sm", tooltip: open.tooltip, onclick: () => open.go() }));
		if (this.data.can_act) $acts.append(this.action_cell(row));
	}

	// The activity in a fixed set of words, so the same kind of row always says the same thing.
	activity_of(row) {
		if (row.direction === "Outbound") return __("Send to QuickBooks");
		return row.category === "Edit Held" || row.category === "Conflict" ? __("Update in ERPNext") : __("Copy to ERPNext");
	}

	// Open the document where it is: in ERPNext when it has one, else in QuickBooks.
	open_target(row) {
		if (row.document_name) return { tooltip: __("Open in ERPNext"), go: () => frappe.set_route("Form", row.document_type, row.document_name) };
		if (row.qbo_url) return { tooltip: __("Open in QuickBooks"), go: () => window.open(row.qbo_url, "_blank", "noopener") };
		return null;
	}

	// The fix of the row's cause as its one button (Map taxes, How to fix, Skip), and every action of
	// the row, Try again first, in the "⋯" menu beside it.
	action_cell(row) {
		const $acts = $('<div class="qbs-review-acts"></div>');
		const fix = this.row_fix(row);
		if (fix) $acts.append(frappe.ui.button({ ...fix, variant: "subtle", size: "sm" }));
		if (row.actions.length) $acts.append(frappe.ui.button.html({ icon: "ellipsis", variant: "ghost", size: "sm", css_class: "qbs-review-more", attrs: { "data-name": row.name, "aria-label": __("More actions") } }));
		return $acts;
	}

	// The fix of one row, from its cause. A cause with no fix of its own has only the menu.
	row_fix(row) {
		if (row.category === "Tax Not Mapped") return { label: __("Map taxes"), icon: "arrow-right-left", onclick: () => frappe.set_route("quickbooks-setup", { connection: this.connection.get_value(), step: "taxes" }) };
		if (row.category === "Edit Held") return { label: __("How to fix"), icon: "book-open", onclick: () => this.how_to_fix(row.actions.includes(QBS_ACTIONS.retry) ? [row] : []) };
		if (["Unsupported Structure", "Region Limit"].includes(row.category) && row.actions.includes(QBS_ACTIONS.ignore)) return { label: __("Skip"), icon: "circle-slash", onclick: () => this.ignore([row]) };
		return null;
	}

	// The menu is made on the first press.
	open_more(trigger) {
		if ($(trigger).data("es-dropdown")) return;
		const row = (this.data?.rows || []).find((r) => r.name === trigger.getAttribute("data-name"));
		if (!row) return;
		const dropdown = new frappe.ui.Dropdown({
			trigger,
			align: "end",
			sheet_on_mobile: true,
			sheet_title: () => this.record_label(row),
			options: row.actions.map((action) => ({ label: QBS_ACTION_LABELS[action], onclick: () => this.act(row, action, $(trigger)) })),
		});
		$(trigger).data("es-dropdown", dropdown);
		dropdown.open({ motion: "instant", focus: "first" });
	}

	// "Invoice ACC-SINV-2026-00109", or "Invoice #163" for a record that is only in QuickBooks. Without
	// the type: "ACC-SINV-2026-00109", or "#163".
	record_label(row, with_type) {
		const type = row.type_label || "";
		if (row.document_name) return with_type ? `${type} ${row.document_name}`.trim() : row.document_name;
		if (!row.qbo_id) return with_type ? type : "";
		return with_type ? __("{0} #{1}", [type, row.qbo_id]) : `#${row.qbo_id}`;
	}

	act(row, action, $button) {
		if (action === QBS_ACTIONS.link) return this.link(row);
		if (action === QBS_ACTIONS.ignore) return this.ignore([row]);
		if (action === QBS_ACTIONS.keep_qbo || action === QBS_ACTIONS.keep_erpnext) return this.confirm_keep(row, action, $button);
		this.run(row, action, {}, $button);
	}

	// The button shows that the action runs, so a second press cannot start it again.
	async run(row, action, extra = {}, $button = null) {
		$button?.prop("disabled", true).attr("aria-busy", "true");
		let result;
		try {
			result = await frappe.xcall(`${QBS_REVIEW_METHOD}.review_action`, { name: row.name, action, ...extra });
		} catch (e) {
			// frappe.xcall shows the server message. The item can have changed, so read it again.
			return this.refresh();
		} finally {
			$button?.prop("disabled", false).removeAttr("aria-busy");
		}
		frappe.ui.toast(this.result_toast(action, result));
		this.refresh();
	}

	async run_bulk(action, rows, reason) {
		const names = rows.map((r) => r.name);
		try {
			await frappe.xcall(`${QBS_REVIEW_METHOD}.review_bulk`, { names, action, reason });
		} catch (e) {
			return this.refresh();
		}
		frappe.ui.toast({ message: names.length === 1 ? __("The action runs on 1 item as a job. The page shows the result when the job ends.") : __("The action runs on {0} items as a job. The page shows the result when the job ends.", [names.length]), type: "info" });
		this.refresh();
	}
}


{% include "quickbooks_integration/quickbooks_integration/page/quickbooks_review/quickbooks_review_dialogs.js" %}
