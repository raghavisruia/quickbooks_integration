// Connections: the step "Move Your Data to ERPNext" before the move (design of 20 Dec 2026).
// Loaded through page_js, after steps_migrate.js.
// - Check Your Data: one card. Its head says when ERPNext checked, with a button that checks again.
//   The rows stand under headings (setup/check_groups.py): the title, then the count, then an arrow
//   that opens the names, the stock fix, or the screen of the row. Open rows come first.
// - Under the card, one line says if the move can start, and the footer holds Back and
//   "Start Migration". The answers of the flow and the matches are under "More options".

class QuickBooksSetupCheckStep {
	render_review() {
		this.$root.find(".qbs-lede").text(__("ERPNext read your QuickBooks data before the move. Choose a fix for each pattern now, or later on the Exceptions page.")).removeClass("hide");
		this.render_migrate();
	}

	paint_before($holder, view) {
		this.set_next_label(__("Start Migration"));
		// A failed job before the start (the match search) shows its reason (round 1 of phase 11).
		if (view.failure) this.error_alert($holder, __("A job of this step stopped"), view.failure);
		const $card = $('<div class="qbd-card qbs-check-card"></div>').appendTo($holder);
		const $head = $('<div class="qbs-check-head"></div>').appendTo($card);
		$("<b></b>").text(__("Check Your Data")).appendTo($head);
		const $right = $('<div class="qbs-check-right"></div>').appendTo($head);
		if (view.checked_on) $('<span class="qbd-small"></span>').text(__("Checked {0}", [frappe.datetime.prettyDate(view.checked_on)])).appendTo($right);
		if ((view.check_notes || []).length) $right.append(this.check_notes(view.check_notes));
		if (!view.readiness_running) $right.append(frappe.ui.button({ icon: "refresh-cw", variant: "ghost", tooltip: __("Check again"), onclick: () => this.check_again() }));
		const $body = $('<div class="qbs-check-body"></div>').appendTo($card);
		if (view.readiness_running) {
			[1, 2].forEach(() => $body.append(frappe.ui.skeleton({ width: "100%", height: "28px" })));
			this.note($body, __("ERPNext reads your QuickBooks lists…"));
			this.set_gate(__("Wait until the check of your data ends."));
		} else if (!view.readiness) {
			$body.append(frappe.ui.empty_state({ icon: "clipboard-check", title: __("Your data is not checked yet"), actions: [{ label: __("Check My Data"), variant: "outline", onclick: () => this.check_again() }] }));
			this.set_gate(__("Check your data first."));
		} else if (view.readiness.failed) {
			// No "Try again" button: the refresh button of the card head runs the check again.
			this.error_alert($body, __("The check of your data did not end"), __("ERPNext could not read QuickBooks, so click the refresh button to check again."));
			this.set_gate(__("Run the check of your data again."));
		} else {
			this.paint_check_groups($body, view);
		}
		if (view.readiness && !view.readiness.failed && !view.readiness_running) this.paint_check_note($holder, view);
		const $more = this.disclosure($holder, __("More Options"));
		this.render_answers_in($more);
		if (view.needs_match) this.paint_match($more, view);
		const options = this.render_attachment_options($more);
		// A choice there that holds the move opens the section, so its reason is in view.
		if (view.needs_match && !view.match_accepted && view.pairs && view.pairs.length) $more.removeClass("hide");
		this.save_step = () => this.start_migration(view, options());
	}

	// The groups of the check, with a done row for the stock fix, and one done row when nothing
	// needs the user.
	paint_check_groups($body, view) {
		const P = quickbooks_integration.parts;
		const groups = (view.check_groups || []).map((g) => ({ ...g, rows: [...g.rows] }));
		if (view.stock_fix) this.add_stock_fix_row(groups, view.stock_fix);
		if (!groups.length) {
			P.check_row($body, { state: "done", text: __("Nothing needs your attention."), count: "" });
			return;
		}
		groups.forEach((group) => {
			// No "Done" on the heading (owner, 23 Dec 2026): the check marks of the rows say it.
			P.band($body, { label: group.label, hint: group.why, flush: true });
			group.rows.forEach((row) => {
				P.check_row($body, { state: row.open ? "open" : "done", text: row.title, rule: row.rule, count: row.count, action: row.action, onclick: row.action ? () => this.open_check(row, view) : null });
			});
		});
		const shortages = view.readiness.actions.filter((item) => item.key === "stock_shortage" && item.shortage);
		if (shortages.length) this.set_gate(__("Fix the stock that goes below zero first."));
		// ERPNext rounds the rate on save, so the decimals of the prices hold the move (OI-9).
		if (groups.some((g) => g.rows.some((r) => r.holds))) this.set_gate(__("Choose a fix for the unit prices first."));
	}

	add_stock_fix_row(groups, fix) {
		const kind = fix.method === "bill" ? (fix.count === 1 ? __("1 bill") : __("{0} bills", [fix.count])) : fix.count === 1 ? __("1 adjustment") : __("{0} adjustments", [fix.count]);
		const row = { key: "stock_fix", title: __("Stock Never Goes Below Zero"), count: kind, open: false, rule: __("Added in QuickBooks on {0}", [frappe.datetime.str_to_user(fix.on.slice(0, 10))]), action: __("See the Fix"), target: { type: "stock_fix" } };
		const group = groups.find((g) => g.key === "stock");
		if (group) group.rows.push(row);
		else groups.push({ key: "stock", label: __("Items and Stock"), why: __("Stock that ERPNext cannot post as it is."), rows: [row] });
	}

	// What the arrow of a row opens.
	open_check(row, view) {
		const target = row.target || {};
		if (target.type === "names") return this.show_names({ title: row.title, names: row.names || [], detail: row.detail });
		if (target.type === "shortages") return this.shortage_dialog(view.readiness.actions.filter((item) => item.key === "stock_shortage" && item.shortage));
		if (target.type === "stock_fix") return this.show_fix(view.stock_fix);
		if (target.type === "check") return this.check_again();
		if (target.type === "rate_precision") return this.show_rate_precision(row);
		if (target.type === "pattern_rule") return this.show_pattern_rule(row);
		if (target.type === "route") return frappe.set_route(...target.route, target.options || {});
	}

	// The line under the card: the move can start, and what waits on the Exceptions page.
	paint_check_note($holder, view) {
		const open = (view.check_groups || []).some((g) => g.rows.some((r) => r.open));
		const text = open ? __("You can start now. The records of a pattern with no fix wait on the Exceptions page, and the rest of the move goes on.") : __("Each pattern has a rule. The move posts every record.");
		$('<div class="qbs-check-note"></div>').text(text).appendTo($holder);
	}

	// The notes of the check (payroll, bundles, the book close date…) under an information icon.
	check_notes(notes) {
		const $notes = $('<button type="button" class="qbs-check-notes"></button>').text(notes.length === 1 ? __("1 Note") : __("{0} Notes", [notes.length]));
		$notes.append(frappe.utils.icon("info", "xs"));
		frappe.ui.hover_card($notes, {
			side: "bottom",
			align: "end",
			open_delay: 200,
			close_delay: 150,
			content: () => {
				const $list = $('<div class="qbs-notes-card"></div>');
				notes.forEach((note) => {
					const $note = $('<div class="qbs-note"></div>').appendTo($list);
					$("<b></b>").text(note.title).appendTo($note);
					$("<p></p>").text(note.detail || "").appendTo($note);
				});
				return $list;
			},
		});
		return $notes;
	}

	// The items that go below zero, in a dialog: the table with the history of each item, Fix, and
	// "Move balances only" (Part 3, section 9).
	shortage_dialog(items) {
		const dialog = new frappe.ui.Dialog({ title: __("Stock Goes Below Zero"), size: "extra-large", fields: [{ fieldtype: "HTML", fieldname: "table" }] });
		dialog.$wrapper.addClass("qbs-short-dialog");
		this.paint_shortages(dialog.fields_dict.table.$wrapper, items);
		// A Fix opens its own dialog; this one closes, and the check runs again after the fix.
		dialog.$wrapper.on("click", ".es-button", (e) => {
			if (!$(e.currentTarget).closest(".qbs-short-history").length) dialog.hide();
		});
		dialog.$wrapper.on("click", ".qbs-short-foot a", () => dialog.hide());
		dialog.show();
	}

	// Unit prices with more decimals than ERPNext keeps (OI-9): examples from QuickBooks, the rate
	// that ERPNext keeps today and the rate with the new decimals. Accept sets the decimals.
	show_rate_precision(row) {
		const P = quickbooks_integration.parts;
		const dialog = new frappe.ui.Dialog({ title: __("Unit Prices With More Decimals Than ERPNext Keeps"), size: "large", fields: [{ fieldtype: "HTML", fieldname: "card" }] });
		const $holder = dialog.fields_dict.card.$wrapper;
		const rows = (row.examples || []).map((p) => ({
			left: { text: p.name || p.doc, note: p.doc && p.name ? p.doc : "" },
			right: { old: row.holds ? format_number(p.price, null, row.site) : "", text: format_number(p.price, null, Math.max(p.d, row.site)) },
		}));
		if (!row.holds) {
			P.compare_rows($holder, { left_caption: __("QuickBooks"), right_caption: __("ERPNext"), rows });
			$('<p class="qbd-small"></p>').text(row.rule).appendTo($holder);
			return dialog.show();
		}
		P.resolve_card($holder, {
			heading: __("Prices in QuickBooks"),
			left_caption: __("QuickBooks"),
			right_caption: __("ERPNext"),
			rows,
			open: true,
			suggested: {
				title: __("Keep {0} Decimals in Rates", [row.decimals]),
				why: __("ERPNext rounds each rate to {0} decimals when it saves, so the totals differ from QuickBooks. Amounts keep 2 decimals. Forms and prints show rates with {1} decimals.", [row.site, row.decimals]),
			},
			on_choose: () =>
				this.call("accept_rate_precision", { connection: this.connection }).then(() => {
					dialog.hide();
					this.refresh_migrate();
					return null;
				}),
		});
		dialog.show();
	}

	// A pattern that the check found before the move, with a rule to accept: negative lines (OI-10)
	// and Bad Debt lines (Step 5.9). Examples from QuickBooks, then the ERPNext side before and after
	// (row.sides). The first fix is the suggestion; the choice is the rule of the pattern on the
	// Exceptions page, so the records that wait retry with it.
	show_pattern_rule(row) {
		const P = quickbooks_integration.parts;
		const dialog = new frappe.ui.Dialog({ title: frappe.utils.escape_html(row.title), size: "large", fields: [{ fieldtype: "HTML", fieldname: "card" }] });
		const [suggested, other] = row.options;
		const [before, after] = row.sides;
		const save = (fix) =>
			frappe
				.xcall("quickbooks_integration.quickbooks_integration.page.quickbooks_review.quickbooks_review.save_pattern", { connection: this.connection, pattern: row.pattern, fix })
				.then(() => {
					dialog.hide();
					this.refresh_migrate();
					return null;
				});
		const chosen = row.options.find((o) => o.id === row.fix);
		P.resolve_card(dialog.fields_dict.card.$wrapper, {
			heading: __("Lines in QuickBooks"),
			left_caption: __("QuickBooks"),
			right_caption: __("ERPNext"),
			open: true,
			rows: (row.examples || []).map((x) => ({
				left: { text: `${x.text} ${format_number(x.amount, null, 2)}`, note: x.doc },
				right: { old: before, text: after, note: x.account },
			})),
			foot: row.stock ? (row.stock === 1 ? __("1 line of a stock item stays for review.") : __("{0} lines of stock items stay for review.", [row.stock])) : "",
			suggested: { title: suggested.label, why: suggested.why },
			other: other ? { title: other.label, why: other.why } : null,
			done: chosen ? { title: chosen.label, text: "" } : null,
			on_choose: (choice) => save(choice === "suggested" ? suggested.id : other.id),
		});
		dialog.show();
	}

	// The fix that added stock in QuickBooks: what it added, and Undo.
	show_fix(fix) {
		const dialog = new frappe.ui.Dialog({
			title: __("Added in QuickBooks"),
			fields: [{ fieldtype: "HTML", fieldname: "list" }],
			primary_action_label: __("Undo the Fix"),
			primary_action: () => {
				dialog.hide();
				this.undo_fix(fix);
			},
		});
		const $table = $('<table class="qbs-fix-table"></table>').appendTo(dialog.fields_dict.list.$wrapper);
		const $hr = $("<tr></tr>").appendTo($table);
		[__("Item"), __("Date"), __("Quantity"), __("QuickBooks ID")].forEach((h) => $("<th></th>").text(h).appendTo($hr));
		fix.made.forEach((d) => {
			const $tr = $("<tr></tr>").appendTo($table);
			[d.item, frappe.datetime.str_to_user(d.date), format_number(d.qty), d.id].forEach((v) => $("<td></td>").text(v).appendTo($tr));
		});
		dialog.show();
	}

	show_names(item) {
		// The title can hold a QuickBooks name, and the dialog writes its title as HTML.
		const dialog = new frappe.ui.Dialog({ title: frappe.utils.escape_html(item.title), fields: [{ fieldtype: "HTML", fieldname: "names" }] });
		if (item.detail) $('<p class="text-muted"></p>').text(item.detail).appendTo(dialog.fields_dict.names.$wrapper);
		const $list = $('<ul class="qbs-names"></ul>');
		item.names.forEach((name) => $("<li></li>").text(name).appendTo($list));
		dialog.fields_dict.names.$wrapper.append($list);
		dialog.show();
	}

	// The answers of the flow, under "More options": the same card as before, with Edit on each row.
	render_answers_in($more) {
		const $body = this.$body;
		this.$body = $more;
		try {
			this.render_answers();
		} finally {
			this.$body = $body;
		}
	}
}

qbs_add_steps(QuickBooksSetupCheckStep);
