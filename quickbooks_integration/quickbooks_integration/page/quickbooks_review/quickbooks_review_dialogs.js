// The dialogs, the confirmations, and the result toasts of the Exceptions page (the ⋯ menu of a
// record row). The page script includes this file and adds these methods to QuickBooksReview.

Object.assign(QuickBooksReview.prototype, {
	// The toast says what happened to this record, read back from the server (blue: queued).
	result_toast(action, r) {
		if (r.result === "Failed") return { message: __("The record failed again."), description: r.reason || "", type: "error", duration: 10000 };
		if (r.result === "Queued") return { message: action === QBS_ACTIONS.keep_erpnext ? __("The ERPNext version is queued for QuickBooks.") : __("The document is queued for QuickBooks."), type: "info" };
		if (r.status === "Open") return { message: __("The record is still in review."), description: r.summary || "", type: "warning", duration: 10000 };
		if (r.result === "In Review") return { message: __("The record is in review again."), type: "warning", duration: 10000 };
		if (r.result === "Excluded" && action === QBS_ACTIONS.retry) return { message: __("The record is excluded now."), type: "info" };
		if (action === QBS_ACTIONS.journal) return { message: __("Journal Entry {0} is posted.", [r.document]), type: "success", action: { label: __("Open"), onclick: () => frappe.set_route("Form", "Journal Entry", r.document) } };
		const done = {
			[QBS_ACTIONS.link]: __("The record is linked to {0}.", [r.document]),
			[QBS_ACTIONS.ignore]: __("The item is ignored."),
			[QBS_ACTIONS.keep_qbo]: __("The QuickBooks version is kept."),
		};
		return { message: done[action] || __("The record went through."), type: "success" };
	},

	confirm_keep(row, action, $button) {
		const name = frappe.utils.escape_html(this.record_label(row));
		const question = action === QBS_ACTIONS.keep_qbo ? __("Keep the QuickBooks version of {0}? It replaces the ERPNext change.", [name]) : __("Keep the ERPNext version of {0}? It goes to QuickBooks and replaces the QuickBooks change.", [name]);
		frappe.confirm(question, () => this.run(row, action, {}, $button));
	},

	// Only the document types that the server accepts, and only submitted documents of the company.
	link(row) {
		const company = this.data.company;
		const dialog = new frappe.ui.Dialog({
			title: __("Link {0}", [this.record_label(row)]),
			fields: [
				{ fieldname: "doctype", label: __("Document Type"), fieldtype: "Select", options: row.link_doctypes, default: row.link_doctypes[0], reqd: 1, onchange: () => dialog.set_value("docname", "") },
				{ fieldname: "docname", label: __("Document"), fieldtype: "Dynamic Link", options: "doctype", reqd: 1, description: __("A submitted document of {0} that no other QuickBooks record holds.", [company]), get_query: () => ({ filters: { docstatus: 1, company } }) },
			],
			primary_action_label: __("Link"),
			primary_action: (values) => {
				dialog.hide();
				this.run(row, QBS_ACTIONS.link, values);
			},
		});
		dialog.show();
	},

	// The reason dialog is the confirmation: its title has the count, its text the effect.
	ignore(rows) {
		const effects = [...new Set(rows.map((r) => this.ignore_effect(r)))];
		const lines = [effects.length === 1 ? effects[0] : __("Each record stays as it is now, and its item closes.")];
		frappe.prompt(
			{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1, description: lines.join(" ") },
			({ reason }) => this.run(rows[0], QBS_ACTIONS.ignore, { reason }),
			__("Skip with a Reason"),
			__("Skip")
		);
	},

	ignore_effect(row) {
		if (row.direction === "Outbound" && row.record_map) return __("The document stays out of QuickBooks.");
		if (row.category === "Edit Held") return __("ERPNext keeps the current document and does not apply the QuickBooks change.");
		return __("The record stays out of ERPNext.");
	},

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
		if (frappe.model.can_create("QuickBooks Field Map")) opts.primary_action = { label: __("Map Fields"), variant: "outline", onclick: () => frappe.set_route("quickbooks-setup", { connection: this.connection.get_value(), step: "fields" }) };
		this.$body.append(frappe.ui.alert(opts));
	},

	async continue_sync() {
		try {
			await frappe.xcall(`${QBS_REVIEW_METHOD}.continue_sync`, { connection: this.connection.get_value() });
		} catch (e) {
			return this.refresh();
		}
		frappe.ui.toast({ message: __("The sync is on again."), type: "success" });
		this.refresh();
	},

	// The end of a bulk job (engine/review_retry.outcome): the counts, and the first failure.
	bulk_done(r) {
		const ignored = r.action === QBS_ACTIONS.ignore;
		const parts = [
			r.closed && (ignored ? (r.closed === 1 ? __("1 item is ignored.") : __("{0} items are ignored.", [r.closed])) : r.closed === 1 ? __("1 item went through.") : __("{0} items went through.", [r.closed])),
			r.queued && (r.queued === 1 ? __("1 document is queued for QuickBooks.") : __("{0} documents are queued for QuickBooks.", [r.queued])),
			r.open && (r.open === 1 ? __("1 item is still in review.") : __("{0} items are still in review.", [r.open])),
			r.failed && (r.failed === 1 ? __("1 item failed.") : __("{0} items failed.", [r.failed])),
		].filter(Boolean);
		const type = r.failed ? "error" : r.open ? "warning" : r.queued ? "info" : "success";
		frappe.ui.toast({ message: parts.join(" "), description: r.error || "", type, duration: type === "success" ? 5000 : 10000 });
		if (this.connection.get_value() && this.screen === "list") this.refresh(true);
	},
});
