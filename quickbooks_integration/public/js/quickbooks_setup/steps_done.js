// Connections: the Move screen when the move ended (design of 20 Dec 2026, canvas "Move Data").
// Loaded through page_js, after steps_migrate.js.
// - Before the sync starts: one card, "Before the Sync Starts", with numbered rows: 1 the records
//   that wait in Exceptions, 2 the books check (with "Show the Checks", grouped by date), and the
//   supplier tax IDs when QuickBooks hides some. Its foot says what holds the sync, with
//   "Start Sync" when both steps are done, or "Start with Differences…".
// - After the start: "The Sync Is On". With no sync chosen: "The Move Is Done".
// - Under it: the records that moved (folded), the recurring documents, and the short video.

class QuickBooksSetupDoneStep {
	paint_done($holder, view) {
		this.$root.find(".qbs-next").addClass("hide");
		this.save_step = null;
		const $card = $('<div class="qbs-done-holder"></div>').appendTo($holder);
		$card.append(frappe.ui.skeleton({ width: "100%", height: "188px" }));
		this.call("get_finish_state", { connection: this.connection })
			.then((state) => {
				if (this.cur !== "migrate") return;
				$card.empty();
				this.finish = state;
				if (state.sync_after_move === "Migrate") return this.paint_moved_only($card, view, state);
				if (this.state.setup_complete) this.paint_sync_on($card, state);
				else this.paint_before_sync($card, view, state);
				this.paint_moved($holder, view);
				if (this.state.setup_complete) this.render_repeats($holder, state.auto_repeats || []);
				this.paint_video($holder);
			})
			.catch(() => {
				$card.empty();
				this.error_alert($card, __("The step could not load"), __("Read the message, then try again."), () => this.render());
			});
	}

	set_done_head(title, lede) {
		this.$root.find(".qbs-title").text(title);
		this.$root.find(".qbs-lede").text(lede).removeClass("hide");
	}

	// The two steps before the sync. ready: no record waits in Exceptions and the books match.
	paint_before_sync($parent, view, state) {
		const P = quickbooks_integration.parts;
		const waiting = view.review_count || 0;
		const match = !!(view.result && view.result.match);
		const ready = !waiting && match;
		this.set_done_head(__("Your Records Are in ERPNext"), ready ? __("Everything is ready. Start the sync when you want.") : __("The sync starts when the books match. Do these steps first."));
		const $card = $('<div class="qbd-card qbs-done-card"></div>').appendTo($parent);
		const $head = $('<div class="qbs-check-head"></div>').appendTo($card);
		$("<b></b>").text(__("Before the Sync Starts")).appendTo($head);
		const done = (waiting ? 0 : 1) + (match ? 1 : 0);
		$('<span class="qbd-small"></span>').text(__("{0} of 2 done", [done])).appendTo($head);
		const open_exceptions = () => frappe.set_route("quickbooks-review", { connection: this.connection });
		P.step_row($card, waiting
			? { num: 1, state: "open", title: waiting === 1 ? __("1 record waits in Exceptions") : __("{0} records wait in Exceptions", [format_number(waiting, null, 0)]), line: __("Most book differences come from these records, so start here."), actions: [{ icon: "arrow-right", tooltip: __("Open Exceptions"), onclick: open_exceptions }] }
			: { num: 1, state: "done", title: __("Exceptions are resolved"), line: __("Each record has a fix or was skipped."), actions: [{ icon: "arrow-right", tooltip: __("Open Exceptions"), onclick: open_exceptions }] });
		this.paint_books_row($card, view, waiting);
		if (view.tax_ids && !view.tax_ids.state) this.paint_tax_id_row($card, view.tax_ids);
		const $foot = $('<div class="qbs-done-foot"></div>').appendTo($card);
		$('<span class="qbd-muted-6"></span>').text(ready ? __("Both steps are done.") : __("The sync stays off until both steps are done.")).appendTo($foot);
		if (ready) {
			$foot.append(frappe.ui.button({ label: __("Start Sync"), variant: "solid", onclick: () => this.start_sync() }));
		} else if (state.can_accept || (match && waiting)) {
			quickbooks_integration.parts.text_link({ label: __("Start with Differences…"), onclick: () => this.accept_dialog(view, state) }).appendTo($foot);
		}
	}

	paint_books_row($card, view, waiting) {
		const P = quickbooks_integration.parts;
		const result = view.result || { checks: [] };
		const open_check = () => frappe.set_route("quickbooks-books-check", { connection: this.connection });
		const actions = [{ icon: "refresh-cw", tooltip: __("Check the books again"), onclick: () => this.check_books_again() }, { icon: "arrow-right", tooltip: __("Open the books check"), onclick: open_check }];
		if (result.match) {
			const when = result.checked_on ? frappe.datetime.str_to_user(result.checked_on) : "";
			P.step_row($card, { num: 2, state: "done", title: __("The books match"), line: __("Checked {0}. Each account, customer and supplier equals QuickBooks.", [when]), actions });
			return;
		}
		const failed = result.checks.filter((c) => !c.ok);
		const differences = failed.reduce((n, c) => n + (c.differences || 0), 0);
		const dates = this.check_dates(result, failed);
		const line = [
			differences === 1 ? __("1 difference") : __("{0} differences", [format_number(differences, null, 0)]),
			failed.length === 1 ? __("in 1 check.") : __("in {0} checks.", [failed.length]),
			waiting ? __("Check again after step 1.") : __("Check again to see the result after your fixes."),
		].join(" ");
		P.step_row($card, {
			num: 2,
			state: "open",
			title: __("The books differ on {0}", [dates.join(__(" and "))]),
			line,
			actions,
			render_more: ($t) => this.paint_checks_detail($t, result, failed),
		});
	}

	// The dates of the checks that differ: the opening date, today, or both.
	check_dates(result, failed) {
		const dates = [];
		if (failed.some((c) => c.when !== "today") && result.opening_date) dates.push(frappe.datetime.str_to_user(result.opening_date));
		if (failed.some((c) => c.when === "today") && result.checked_on) dates.push(frappe.datetime.str_to_user(result.checked_on));
		return dates.length ? dates : [frappe.datetime.str_to_user(result.checked_on || result.opening_date || frappe.datetime.get_today())];
	}

	// "Show the Checks": the checks that differ, grouped by the day of the check.
	paint_checks_detail($t, result, failed) {
		const $detail = $('<div class="qbs-checks-detail hide"></div>');
		const label = failed.length === 1 ? __("Show the Check") : __("Show the {0} Checks", [failed.length]);
		const $link = quickbooks_integration.parts.text_link({ label, small: true, expanded: false, onclick: () => {
			const open = $detail.hasClass("hide");
			$detail.toggleClass("hide", !open);
			$link.text(open ? __("Hide the Checks") : label).attr("aria-expanded", open ? "true" : "false");
		} });
		$t.append($link, $detail);
		[["opening", __("On the Opening Date, {0}", [frappe.datetime.str_to_user(result.opening_date)])], ["today", __("Today, {0}", [frappe.datetime.str_to_user(result.checked_on)])]].forEach(([when, caption]) => {
			const rows = failed.filter((c) => (c.when || "opening") === when);
			if (!rows.length) return;
			const $group = $('<div class="qbs-checks-group"></div>').appendTo($detail);
			$('<span class="qbd-small"></span>').text(caption).appendTo($group);
			rows.forEach((c) => {
				const $row = $('<div class="qbs-checks-row"></div>').appendTo($group);
				$("<span></span>").text(c.check || c.label).appendTo($row);
				$('<span class="qbd-muted-6"></span>').text(c.differences === 1 ? __("1 difference") : __("{0} differences", [format_number(c.differences, null, 0)])).appendTo($row);
			});
		});
	}

	// The supplier tax IDs that QuickBooks hides: an optional third row, with Skip and Import.
	paint_tax_id_row($card, tax_ids) {
		quickbooks_integration.parts.step_row($card, {
			num: 3,
			state: "open",
			title: tax_ids.count === 1 ? __("1 supplier has a tax ID that QuickBooks hides") : __("{0} suppliers have a tax ID that QuickBooks hides", [tax_ids.count]),
			line: __("Optional. Import them from a QuickBooks report, or skip them."),
			render_more: ($t) => {
				const $a = $('<div class="qbs-row-actions"></div>').appendTo($t);
				$a.append(frappe.ui.button({ label: __("Import Tax IDs"), onclick: () => this.import_tax_ids() }));
				$a.append(frappe.ui.button({ label: __("Skip"), variant: "ghost", onclick: () => this.call("skip_tax_ids", { connection: this.connection }).then(() => this.refresh_migrate()) }));
			},
		});
	}

	check_books_again() {
		return frappe
			.xcall("quickbooks_integration.quickbooks_integration.page.quickbooks_books_check.quickbooks_books_check.check_again", { connection: this.connection })
			.then(() => {
				frappe.ui.toast({ message: __("The books check runs again. This screen shows the result when it ends.") });
				this.poll(() => this.refresh_migrate(), 4000);
			})
			.catch(() => {});
	}

	// Both steps are done: Start Sync finishes the setup, and the sync starts (D2).
	start_sync() {
		return this.call("finish_setup", { connection: this.connection, auto_repeats: [] })
			.then(() => {
				this.state.setup_complete = true;
				frappe.ui.toast({ message: __("The sync is on."), type: "success" });
				this.render();
			})
			.catch(() => {});
	}

	// "Start with Differences…": what stays as it is, a tick, and Start Sync.
	accept_dialog(view, state) {
		const waiting = view.review_count || 0;
		const differs = state.differs || 0;
		const items = [];
		if (waiting) items.push(waiting === 1 ? __("1 record stays in Exceptions. It does not sync until you fix it.") : __("{0} records stay in Exceptions. They do not sync until you fix them.", [format_number(waiting, null, 0)]));
		if (differs) items.push(differs === 1 ? __("1 difference between the books stays.") : __("{0} differences between the books stay.", [format_number(differs, null, 0)]));
		const dialog = new frappe.ui.Dialog({
			title: __("Start the Sync with Differences?"),
			fields: [
				{ fieldtype: "HTML", fieldname: "list" },
				{ fieldtype: "Check", fieldname: "accept", label: __("I accept these differences") },
			],
			primary_action_label: __("Start Sync"),
			primary_action: () => {
				dialog.hide();
				// Rows that differ need the accept call, which keeps a note of who accepted them.
				const call = differs && state.can_accept ? this.call("accept_differences", { connection: this.connection }) : this.call("finish_setup", { connection: this.connection, auto_repeats: [] });
				call.then(() => {
					this.state.setup_complete = true;
					frappe.ui.toast({ message: __("The sync is on. The differences stay, with a note of who accepted them."), type: "success" });
					this.render();
				}).catch(() => {});
			},
			secondary_action_label: __("Cancel"),
			secondary_action: () => dialog.hide(),
		});
		const $list = dialog.fields_dict.list.$wrapper;
		$("<p></p>").text(__("The sync starts now. These stay as they are:")).appendTo($list);
		const $ul = $('<ul class="qbs-accept-list"></ul>').appendTo($list);
		items.forEach((text) => $("<li></li>").text(text).appendTo($ul));
		$('<p class="text-muted"></p>').text(__("From now on, changes sync. You can still fix the differences later. ERPNext keeps a note of who started the sync.")).appendTo($list);
		const $primary = dialog.get_primary_btn().prop("disabled", true);
		dialog.fields_dict.accept.$input.on("change", (e) => $primary.prop("disabled", !e.target.checked));
		dialog.show();
	}

	paint_sync_on($parent, state) {
		this.set_done_head(__("Your Books Are in ERPNext"), __("The move is done, and the sync is on."));
		const accepted = !state.reconciled;
		$parent.append(
			frappe.ui.alert({
				title: __("The Sync Is On"),
				description: accepted ? __("You started it with differences. ERPNext keeps a note of who accepted them. Open Exceptions or Reconciliation to fix them later.") : __("Changes sync between QuickBooks and ERPNext. Activity shows each change."),
				theme: "green",
				variant: "outline",
			})
		);
	}

	// No sync was chosen: the setup ends by itself when the move ends, as before.
	paint_moved_only($card, view, state) {
		this.set_done_head(__("Your Books Are in ERPNext"), __("The move is done. Your team works only in ERPNext."));
		const finished = this.state.setup_complete ? Promise.resolve() : this.call("finish_setup", { connection: this.connection, auto_repeats: [] }).then(() => (this.state.setup_complete = true));
		$card.append(frappe.ui.alert({ title: __("The Move Is Done"), description: __("There is no sync. QuickBooks keeps its data as it is."), theme: "green", variant: "outline" }));
		const $holder = $card.parent();
		this.paint_moved($holder, view);
		finished.then(() => this.render_repeats($holder, state.auto_repeats || [])).catch(() => {});
		this.paint_video($holder);
	}

	// The records that moved, folded: the total, then each part with its count.
	paint_moved($holder, view) {
		const rows = (view.checklist || []).filter((r) => r.key !== "reconcile" && r.status === "done" && r.records);
		if (!rows.length) return;
		const total = rows.reduce((n, r) => n + r.records, 0);
		const $card = $('<div class="qbd-card qbs-moved"></div>').appendTo($holder);
		const $toggle = $('<button type="button" class="qbs-moved-toggle" aria-expanded="false"></button>').appendTo($card);
		$toggle.append(frappe.utils.icon("check", "sm"));
		const $text = $('<span class="qbs-moved-text"></span>').appendTo($toggle);
		$("<b></b>").text(total === 1 ? __("1 record moved") : __("{0} records moved", [format_number(total, null, 0)])).appendTo($text);
		$('<span class="qbd-small"></span>').text(" · " + rows.map((r) => r.label.toLowerCase()).join(", ")).appendTo($text);
		$toggle.append(quickbooks_integration.parts.chevron(false));
		const $list = $('<div class="qbs-moved-list hide"></div>').appendTo($card);
		rows.forEach((r) => {
			const $row = $('<div class="qbs-checks-row"></div>').appendTo($list);
			$("<span></span>").text(r.label).appendTo($row);
			$('<span class="qbd-muted-6"></span>').text(this.checklist_text(r)).appendTo($row);
		});
		$toggle.on("click", () => {
			const open = $list.hasClass("hide");
			$list.toggleClass("hide", !open);
			$toggle.attr("aria-expanded", open ? "true" : "false").find(".qbd-chev").toggleClass("open", open);
		});
	}

	paint_video($holder) {
		const $video = $('<div class="qbs-done-video"></div>').appendTo($holder);
		this.video_tile($video, { video_id: QBS_DONE_VIDEO_ID, title: __("Working with the Sync"), description: __("A short tour of Activity, Exceptions and Reconciliation.") });
	}
}

qbs_add_steps(QuickBooksSetupDoneStep);
