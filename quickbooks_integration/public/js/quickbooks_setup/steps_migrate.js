// QuickBooks Setup: the step "Move data" (wireframe W5). Loaded through page_js.
// Before the start, the check of the data runs by itself. "Start migration" starts one chain of
// jobs on the server. While it runs, a checklist shows each part. At the end, a badge says
// whether the books match. The jobs send "qbo_setup_progress"; the step also polls while a job runs.

const CHECKLIST_ICON = { done: "check", running: "loader", waiting: "circle", failed: "x", skipped: "minus" };

class QuickBooksSetupMigrateStep {
	render_migrate() {
		const $holder = $('<div class="qbs-migrate"></div>').appendTo(this.$body);
		[["100%", "96px"], ["100%", "64px"]].forEach(([width, height]) => $holder.append(frappe.ui.skeleton({ width, height })));
		this.set_gate(__("Wait until the step loads."));
		// The first read queues the check of the data, once, when no result exists (P11-S08).
		// open_migrate gives a reader the view only; the server decides.
		this.call("open_migrate", { connection: this.connection })
			.then((view) => this.paint_migrate(view))
			.catch(() => this.migrate_error());
	}

	refresh_migrate() {
		return this.call("get_migrate_state", { connection: this.connection })
			.then((view) => this.paint_migrate(view))
			.catch(() => this.migrate_error());
	}

	migrate_error() {
		if (this.cur !== "migrate") return;
		const $holder = this.$body.find(".qbs-migrate").empty();
		$holder.append(frappe.ui.empty_state({ icon: "circle-alert", title: __("The step could not load"), description: __("Read the message, then try again."), actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.render() }] }));
		this.set_gate(__("The step could not load. Try again."));
	}

	paint_migrate(view) {
		if (this.cur !== "migrate") return;
		this.migrate_view = view;
		const $holder = this.$body.find(".qbs-migrate").empty();
		this.set_gate(null);
		if (view.started) this.paint_running($holder, view);
		else this.paint_before($holder, view);
		if ((view.pairs !== null && view.pairs !== undefined) || view.failure) this.match_searching = false;
		const waiting = view.readiness_running || view.job_running || view.tax_loading || (view.needs_match && this.match_searching);
		if (waiting) this.poll(() => this.refresh_migrate(), 4000);
	}

	// ------------------------------------------------------------ before the start

	paint_before($holder, view) {
		this.set_next_label(__("Start migration"));
		// A failed job before the start (the match search) shows its reason (round 1 of phase 11).
		if (view.failure) this.error_alert($holder, __("A job of this step stopped"), view.failure);
		const checked = view.checked_on ? __("Checked {0}", [frappe.datetime.prettyDate(view.checked_on)]) : "";
		const $right = $('<div class="qbs-checked"></div>').append($("<span class='text-muted'></span>").text(checked));
		if (!view.readiness_running) {
			$right.append(frappe.ui.button({ icon: "refresh-cw", label: __("Check again"), variant: "ghost", size: "sm", onclick: () => this.check_again() }));
		}
		const $check = this.card(__("Check your data"), $right, $holder);
		if (view.readiness_running) {
			[1, 2].forEach(() => $check.append(frappe.ui.skeleton({ width: "100%", height: "28px" })));
			this.note($check, __("ERPNext reads your QuickBooks lists. This takes a minute."));
			this.set_gate(__("Wait until the check of your data ends."));
		} else if (!view.readiness) {
			$check.append(frappe.ui.empty_state({ icon: "clipboard-check", title: __("Your data is not checked yet"), actions: [{ label: __("Check my data"), variant: "outline", onclick: () => this.check_again() }] }));
			this.set_gate(__("Check your data first."));
		} else if (view.readiness.failed) {
			this.error_alert($check, __("The check of your data did not end"), __("ERPNext could not read QuickBooks. Try again."), () => this.check_again());
			this.set_gate(__("Run the check of your data again."));
		} else {
			this.paint_readiness($check, view.readiness);
		}
		if (view.needs_match) this.paint_match($holder, view);
		this.save_step = () => this.start_migration(view);
	}

	paint_readiness($check, readiness) {
		readiness.actions.forEach((item) => {
			const $row = $('<div class="qbs-ready-row"></div>').appendTo($check);
			$row.append(frappe.utils.icon("triangle-alert", "sm"));
			$('<span class="qbs-ready-text"></span>').text(item.detail ? `${item.title}. ${item.detail}` : item.title).appendTo($row);
			if ((item.names || []).length) {
				$row.append(frappe.ui.button({ label: __("See names"), variant: "outline", size: "sm", onclick: () => this.show_names(item) }));
			}
		});
		const $ok = $('<div class="qbs-ready-row"></div>').appendTo($check);
		$ok.append(frappe.utils.icon("check", "sm"));
		$('<span class="qbs-ready-text"></span>').text(readiness.actions.length ? __("Nothing else needs your attention.") : __("Nothing needs your attention.")).appendTo($ok);
		if (readiness.notes.length) {
			const $notes = $('<a href="#" class="qbs-notes" onclick="return false"></a>').text(readiness.notes.length === 1 ? __("1 note") : __("{0} notes", [readiness.notes.length]));
			$notes.append(frappe.utils.icon("info", "xs"));
			frappe.ui.hover_card($notes, {
				side: "bottom",
				align: "end",
				open_delay: 200,
				close_delay: 150,
				content: () => {
					const $list = $('<div class="qbs-notes-card"></div>');
					readiness.notes.forEach((note) => {
						const $note = $('<div class="qbs-note"></div>').appendTo($list);
						$("<b></b>").text(note.title).appendTo($note);
						$("<p></p>").text(note.detail || "").appendTo($note);
					});
					return $list;
				},
			});
			$ok.append($notes);
		}
	}

	show_names(item) {
		// The title can hold a QuickBooks name, and the dialog writes its title as HTML.
		const dialog = new frappe.ui.Dialog({ title: frappe.utils.escape_html(item.title), fields: [{ fieldtype: "HTML", fieldname: "names" }] });
		const $list = $('<ul class="qbs-names"></ul>');
		item.names.forEach((name) => $("<li></li>").text(name).appendTo($list));
		dialog.fields_dict.names.$wrapper.append($list);
		dialog.show();
	}

	check_again() {
		return this.call("run_readiness", { connection: this.connection })
			.then(() => this.refresh_migrate())
			.catch(() => {});
	}

	// An existing company: the QuickBooks records with the same name as ERPNext records.
	paint_match($holder, view) {
		const $card = this.card(__("Records that are already in ERPNext"), null, $holder);
		if (view.pairs === null || view.pairs === undefined) {
			this.note($card, __("ERPNext looks for customers, suppliers, items, and accounts with the same name in both systems."));
			$('<div class="qbs-actions"></div>').append(frappe.ui.button({ label: __("Find matching records"), variant: "outline", onclick: () => this.find_matches() })).appendTo($card);
			this.set_gate(this.gate_message || __("Find the matching records first."));
			return;
		}
		if (!view.pairs.length) {
			this.note($card, __("No QuickBooks record matches an ERPNext record. ERPNext makes each record new."));
			return;
		}
		const $row = $('<div class="qbs-ready-row"></div>').appendTo($card);
		$('<span class="qbs-ready-text"></span>').text(view.pairs.length === 1 ? __("1 QuickBooks record matches an ERPNext record.") : __("{0} QuickBooks records match ERPNext records.", [view.pairs.length])).appendTo($row);
		if (view.match_accepted) $row.append(frappe.ui.badge({ label: __("Reviewed"), theme: "green" }));
		$row.append(frappe.ui.button({ label: __("Review pairs"), variant: "outline", size: "sm", onclick: () => this.review_pairs(view.pairs) }));
		if (!view.match_accepted) this.set_gate(this.gate_message || __("Review the pairs first."));
	}

	find_matches() {
		return this.call("find_matches", { connection: this.connection })
			.then(() => {
				this.match_searching = true;
				frappe.ui.toast({ message: __("ERPNext looks for matching records. The result shows here.") });
				this.poll(() => this.refresh_migrate(), 4000);
			})
			.catch(() => {});
	}

	review_pairs(pairs) {
		const dialog = new frappe.ui.Dialog({
			title: __("Records that are already in ERPNext"),
			size: "large",
			fields: [
				{ fieldtype: "HTML", fieldname: "intro" },
				{ fieldtype: "HTML", fieldname: "table" },
			],
			primary_action_label: __("Use selected pairs"),
			primary_action: () => {
				const keys = table.rowmanager.getCheckedRows().map((i) => pairs[+i]).map((p) => ({ entity: p.entity, qbo_id: p.qbo_id }));
				this.call("accept_matches", { connection: this.connection, keys })
					.then((r) => {
						dialog.hide();
						frappe.ui.toast({ message: r.accepted === 1 ? __("1 pair is linked. ERPNext makes the other records new.") : __("{0} pairs are linked. ERPNext makes the other records new.", [r.accepted]) });
						this.refresh_migrate();
					})
					.catch(() => {});
			},
		});
		dialog.fields_dict.intro.$wrapper.append($('<p class="text-muted"></p>').text(__("Select the pairs that are the same record. ERPNext links them, and makes each other record new.")));
		dialog.show();
		const table = new frappe.DataTable(dialog.fields_dict.table.$wrapper.get(0), {
			columns: [__("Type"), __("QuickBooks name"), __("ERPNext record")].map((name) => ({ name, editable: false })),
			// The names come from QuickBooks and from users, so each cell is escaped.
			data: pairs.map((p) => [__(p.entity), p.qbo_name, p.name].map((v) => frappe.utils.escape_html(v))),
			checkboxColumn: true,
			layout: "fluid",
		});
	}

	start_migration(view) {
		// With no pair found, the decision is "make each record new".
		const decide = view.needs_match && view.pairs && !view.pairs.length && !view.match_accepted ? this.call("accept_matches", { connection: this.connection, keys: [] }) : Promise.resolve();
		return decide
			.then(() => this.call("start_migration", { connection: this.connection }))
			.then(() => {
				frappe.ui.toast({ message: __("The migration started.") });
				return this.refresh_migrate();
			})
			.then(() => null);
	}

	// ------------------------------------------------------------ running and done

	paint_running($holder, view) {
		this.set_next_label(__("Continue"));
		// A stopped chain: the alert gives the reason, and the one footer button is Resume.
		if (view.failure) {
			$holder.append(frappe.ui.alert({ title: __("The migration stopped"), description: view.failure, theme: "red" }));
		}
		const $list = this.card(null, null, $holder).addClass("qbs-steps-list");
		view.checklist.forEach((row) => {
			const $row = $(`<div class="qbs-list-row is-${row.status}"></div>`).appendTo($list);
			$('<span class="qbs-list-icon"></span>').html(frappe.utils.icon(CHECKLIST_ICON[row.status], "sm")).appendTo($row);
			$('<span class="qbs-list-label"></span>').text(row.label).appendTo($row);
			$('<span class="qbs-list-count text-muted"></span>').text(this.checklist_text(row)).appendTo($row);
		});
		if (view.job_running) this.note($list, __("You can leave this page. The migration continues."));
		if (view.result) this.paint_result($holder, view);
		const done = view.result && !view.job_running && !view.failure;
		if (view.failure) {
			this.set_next_label(__("Resume"));
			if (view.tax_loading) this.set_gate(__("Wait until the tax codes load. Then resume."));
			this.save_step = () => this.resume().then(() => null);
			return;
		}
		if (!done) this.set_gate(__("Wait until the migration ends."));
		this.save_step = () => "go_live";
	}

	checklist_text(row) {
		if (row.status === "running") return __("Moving…");
		if (row.status === "failed") return __("Stopped");
		if (row.status === "skipped") return __("Not selected");
		if (row.status === "done" && row.records) return row.records === 1 ? __("1 record") : __("{0} records", [format_number(row.records, null, 0)]);
		return "";
	}

	paint_result($holder, view) {
		const result = view.result;
		const $card = this.card(null, null, $holder);
		const $head = $('<div class="qbs-result-head"></div>').appendTo($card);
		$head.append(frappe.ui.badge({ label: result.match ? __("Books match") : __("Books do not match"), theme: result.match ? "green" : "red", icon: result.match ? "check" : "x", size: "lg" }));
		const date = result.opening_date ? frappe.datetime.str_to_user(result.opening_date) : "";
		// The checks run on the opening date, and again today after older transactions.
		const checked = result.checked_on ? frappe.datetime.str_to_user(result.checked_on) : "";
		// The opening date is the day before the older transactions (final UX pass).
		const when = result.today ? __("on the opening date ({0}, the day before the older transactions) and on {1}", [date, checked]) : __("on the opening date ({0})", [date]);
		$('<span class="qbs-result-text"></span>').text(result.match ? __("ERPNext agrees with QuickBooks {0}.", [when]) : __("Some values in ERPNext differ from QuickBooks {0}.", [when])).appendTo($head);
		// Only the checks that differ show here; "See the full check" opens every row (W5).
		const differ = result.checks.filter((check) => !check.ok);
		if (differ.length) {
			const $checks = $('<ul class="qbs-check-results"></ul>').appendTo($card);
			differ.forEach((check) => {
				const $li = $('<li class="is-bad"></li>').appendTo($checks);
				$li.append(frappe.utils.icon("x", "xs"));
				$("<span></span>").text(check.differences === 1 ? __("{0}: 1 difference", [check.label]) : __("{0}: {1} differences", [check.label, check.differences])).appendTo($li);
			});
		}
		const $actions = $('<div class="qbs-actions"></div>').appendTo($card);
		const count = view.review_count || 0;
		$('<span class="qbs-review-text"></span>').text(count === 1 ? __("1 record needs review.") : count ? __("{0} records need review.", [count]) : __("No record needs review.")).appendTo($actions);
		if (count) $actions.append(frappe.ui.button({ label: __("Open review"), variant: "outline", size: "sm", onclick: () => frappe.set_route("quickbooks-review", { connection: this.connection }) }));
		$actions.append(frappe.ui.button({ label: __("See the full check"), variant: "outline", size: "sm", onclick: () => frappe.set_route("query-report", "QuickBooks Reconciliation", { connection: this.connection }) }));
	}

	resume() {
		return this.call("start_migration", { connection: this.connection }).then(() => {
			frappe.ui.toast({ message: __("The migration continues from the part that stopped.") });
			this.refresh_migrate();
		});
	}
}

qbs_add_steps(QuickBooksSetupMigrateStep);
