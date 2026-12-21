// The Resolve guide of one record (design of 20 Dec 2026): the record, then three numbered steps
// that walk to the end: see the cause, choose the fix, run it. The fixes are the actions that the
// server accepts for the record (review_actions.actions_of), and the step of the setup that fixes
// the cause, where there is one. The last step runs the fix and says what happened; a record that
// goes through ends the guide with "Done".
// The page script includes this file and adds these methods to QuickBooksReview.

const QBS_GUIDE_TEXT = {
	[QBS_ACTIONS.retry]: [__("Try Again"), __("ERPNext reads the record from QuickBooks again and posts it."), __("Try Again")],
	[QBS_ACTIONS.journal]: [__("Post as a Journal Entry"), __("ERPNext posts the amounts of the record on their accounts as one Journal Entry."), __("Post Journal Entry")],
	[QBS_ACTIONS.link]: [__("Link to an ERPNext Document"), __("Pick the ERPNext document that holds this record already."), __("Link")],
	[QBS_ACTIONS.ignore]: [__("Skip the Record"), __("The record stays out of ERPNext, and its item closes with your reason."), __("Skip")],
	[QBS_ACTIONS.keep_qbo]: [__("Keep QuickBooks"), __("ERPNext takes the QuickBooks version of the record."), __("Keep QuickBooks")],
	[QBS_ACTIONS.keep_erpnext]: [__("Keep ERPNext"), __("ERPNext keeps its own version of the record."), __("Keep ERPNext")],
	map_taxes: [__("Map the Tax Code in the Taxes Step"), __("The setup opens on the Taxes step. Map the code once, then come back and try again."), __("Open the Taxes Step")],
};
// The steps to fix a change after posting, from the old "How to fix" dialog.
const QBS_EDIT_HELD_STEPS = [
	__("Open the document in ERPNext and cancel its payment."),
	__("Amend the document with the change from QuickBooks, and submit it."),
	__("Submit the payment again against the new document."),
	__("Try again. ERPNext then links the record to QuickBooks."),
];

Object.assign(QuickBooksReview.prototype, {
	open_guide(row) {
		this.screen = "guide";
		const category = (this.data.categories || []).find((c) => c.id === row.category) || {};
		const fixes = [...(row.category === "Tax Not Mapped" ? ["map_taxes"] : []), ...row.actions];
		this.guide = { row, category, fixes, pick: fixes[0], values: {} };
		this.render_guide();
	},

	render_guide() {
		const { row, category } = this.guide;
		const P = quickbooks_integration.parts;
		this.set_crumbs(__("Resolve {0}", [this.record_label(row)]));
		this.$body.empty();
		const $wrap = $('<div class="qbr-guide"></div>').appendTo(this.$body);
		const $intro = $('<div class="qbr-intro"></div>').appendTo($wrap);
		$('<h1 class="qbr-title"></h1>').text(__("Resolve {0} {1}", [row.type_label || "", this.record_label(row)])).appendTo($intro);
		$('<p class="qbr-lede"></p>').text(category.why || "").appendTo($intro);
		const amount = row.qbo_total || row.erpnext_total;
		const $rec = $('<div class="qbd-card qbr-guide-record"></div>').appendTo($wrap);
		$('<span class="qbd-muted-7"></span>').text(row.type_label || "").appendTo($rec);
		$("<span></span>").append(P.record_link(this.record_target(row))).appendTo($rec);
		$('<span class="qbd-er-amount"></span>').text(amount ? format_currency(amount, row.currency) : "—").appendTo($rec);
		$('<span class="qbd-muted-6"></span>').text(row.summary || "").appendTo($rec);
		this.$guide_done = $('<div></div>');
		P.checklist($wrap, { steps: [this.step_cause(), this.step_choose(), this.step_run()] });
		this.$guide_done.appendTo($wrap);
	},

	step_cause() {
		const { row } = this.guide;
		return {
			title: __("See the Cause"),
			summary: this.guide.category.label || "",
			render: ($b, next) => {
				$('<span class="qbd-muted-7"></span>').text(row.summary || "").appendTo($b);
				if (row.lines && row.lines.length) this.table($b, [__("Account"), __("Amount")], row.lines.map(([a, v]) => [a, format_currency(v, row.currency)]));
				if (row.category === "Edit Held") {
					const $ol = $('<ol class="qbr-steps"></ol>').appendTo($b);
					QBS_EDIT_HELD_STEPS.forEach((text) => $("<li></li>").text(text).appendTo($ol));
				}
				frappe.ui.button({ label: __("Continue"), variant: "solid", onclick: next }).appendTo($("<div></div>").appendTo($b));
			},
		};
	},

	step_choose() {
		// The summary of the step is the fix the user chose; the list paints it when the step is done.
		const step = {
			title: __("Choose the Fix"),
			summary: "",
			render: ($b, next) => {
				const g = this.guide;
				qbs_radio_cards($b, {
					label: __("Choose the Fix"),
					value: g.pick,
					css_class: "qbs-radio-row qbr-choices",
					options: g.fixes.map((f) => ({ value: f, title: QBS_GUIDE_TEXT[f][0], description: f === QBS_ACTIONS.ignore ? this.ignore_effect(g.row) : QBS_GUIDE_TEXT[f][1] })),
					on_change: (value) => (g.pick = value),
				});
				frappe.ui
					.button({
						label: __("Continue"),
						variant: "solid",
						onclick: () => {
							step.summary = QBS_GUIDE_TEXT[g.pick][0];
							next();
						},
					})
					.appendTo($("<div></div>").appendTo($b));
			},
		};
		return step;
	},

	step_run() {
		return {
			title: __("Run the Fix"),
			summary: __("Done"),
			render: ($b, next) => {
				const g = this.guide;
				const [title, text, button] = QBS_GUIDE_TEXT[g.pick];
				$('<span class="qbd-muted-7"></span>').text(g.pick === QBS_ACTIONS.ignore ? this.ignore_effect(g.row) : text).appendTo($b);
				const read = this.guide_inputs($b, g);
				const $note = $("<div></div>").appendTo($b);
				frappe.ui
					.button({
						label: button,
						variant: "solid",
						onclick: async () => {
							const values = read();
							if (values === null) return;
							if (g.pick === "map_taxes") return frappe.set_route("quickbooks-setup", { connection: this.connection.get_value(), step: "taxes" });
							const result = await this.run(g.row, g.pick, values);
							if (!result) return;
							const toast = this.result_toast(g.pick, result);
							if (result.status === "Open" || result.result === "Failed") {
								$note.empty().append(frappe.ui.alert({ title: toast.message, description: toast.description || "", theme: "amber" }));
								return;
							}
							next();
							this.guide_done(title, toast.message);
						},
					})
					.appendTo($("<div></div>").appendTo($b));
			},
		};
	},

	// The inputs that a fix needs: the document to link, or the reason to skip. Returns a reader
	// that gives the values, or null when one is missing (the control says which).
	guide_inputs($b, g) {
		const control = (df) => {
			const c = frappe.ui.form.make_control({ df, parent: $('<div class="qbr-input"></div>').appendTo($b), render_input: true });
			c.refresh();
			return c;
		};
		if (g.pick === QBS_ACTIONS.link) {
			const company = this.data.company;
			const types = g.row.link_doctypes || [];
			const doctype = control({ fieldname: "doctype", label: __("Document Type"), fieldtype: "Select", options: types, default: types[0], reqd: 1 });
			doctype.set_value(types[0]);
			const docname = control({ fieldname: "docname", label: __("Document"), fieldtype: "Link", options: types[0], reqd: 1, get_query: () => ({ filters: { docstatus: 1, company } }) });
			doctype.$input.on("change", () => {
				docname.df.options = doctype.get_value();
				docname.set_value("");
			});
			return () => (docname.get_value() ? { doctype: doctype.get_value(), docname: docname.get_value() } : (frappe.ui.toast({ message: __("Pick the document to link."), type: "warning" }), null));
		}
		if (g.pick === QBS_ACTIONS.ignore) {
			const reason = control({ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 });
			return () => ((reason.get_value() || "").trim() ? { reason: reason.get_value() } : (frappe.ui.toast({ message: __("Enter a reason to skip the record."), type: "warning" }), null));
		}
		return () => ({});
	},

	// The end of the guide: what the fix did, and the way back to the list.
	guide_done(title, text) {
		const $card = $('<div class="qbd-card qbr-done"></div>').appendTo(this.$guide_done.empty());
		const $text = $('<div class="qbr-stack"></div>').appendTo($card);
		$('<span class="qbd-done"></span>').append(quickbooks_integration.parts.icon("check", "xs"), $("<span></span>").text(__("Done"))).appendTo($text);
		$('<span class="qbd-action-title"></span>').text(title).appendTo($text);
		$('<span class="qbd-muted-6"></span>').text(text).appendTo($text);
		frappe.ui.button({ label: __("Back to Exceptions"), onclick: () => this.back() }).appendTo($card);
	},
});
