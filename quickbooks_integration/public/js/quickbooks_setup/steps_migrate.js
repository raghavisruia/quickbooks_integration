// Connections: the screens of the Move phase (design "QuickBooks Migration v2", 4 Dec 2026, and the
// design of 20 Dec 2026). Loaded through page_js.
// - Review ("Move Your Data to ERPNext"): steps_check.js draws Check Your Data; this file has the
//   parts it uses (the stock fix, the matches, the attachments, the answers, the start).
// - Move ("Moving your books…"): a checklist of the parts with their counts while the move runs.
//   When it ends, steps_done.js draws the screen before the sync. Recurring documents and the
//   supplier tax IDs are here too.
// The jobs send "qbo_setup_progress"; the screens also poll while a job runs.

const CHECKLIST_ICON = { done: "circle-check", running: "loader", waiting: "circle", failed: "circle-x", skipped: "minus" };


class QuickBooksSetupMigrateStep {
	// ------------------------------------------------------------ Review

	refresh_review() {
		return this.refresh_migrate();
	}

	// The answers as one card (owner decision of 14 Dec 2026): the head shows the move, from the
	// QuickBooks company to the ERPNext company, and the rows list the answers in the order of the
	// steps. Each row has an Edit link that shows on hover and on focus, and opens its step.
	render_answers() {
		const doc = this.doc();
		const date = (d) => (d ? frappe.datetime.str_to_user(d) : "—");
		const direction = doc.direction || "qb";
		const after = {
			qb: __("Sync QuickBooks to ERPNext, keep working in QuickBooks"),
			both: __("Sync both ways, work in either system"),
			none: __("No sync, work only in ERPNext"),
		}[direction];
		const speed = doc.sync_speed === "Instantly" ? __("changes come in at once") : __("ERPNext checks every 15 minutes");
		const company = doc.company_path === "Existing Company" ? __("Use existing: {0}", [doc.company || ""]) : __("Create new: {0}", [doc.company || doc.new_company_name || ""]);
		const maps = (this.state.tax_maps || []).filter((t) => t.status === "Mapped" || t.status === "Ignored").length;
		const rows = [
			["company", __("Company"), company],
			["sync", __("After the move"), direction === "none" ? after : `${after} · ${speed}`],
			["history", __("Go-live date"), date(doc.cutover_date)],
			["history", __("History"), doc.history_start_date ? __("Transactions from {0}", [date(doc.history_start_date)]) : __("Balances only")],
			["taxes", __("Taxes"), maps === 1 ? __("1 tax code mapped") : __("{0} tax codes mapped", [maps])],
			["fields", __("Custom fields"), "…"],
		];
		const go = (key) => () => this.go(this.step_keys().indexOf(key));
		const edit = (key, label) => $('<button type="button" class="qbs-sum-edit"></button>').text(__("Edit")).attr("aria-label", __("Edit {0}", [label])).on("click", go(key));

		const $card = $('<div class="qbs-sum-card qbs-sum-move"></div>').appendTo(this.$body);
		const $flow = $('<div class="qbs-sum-flow"></div>').appendTo($card);
		const side = (logo, label, shape, name, fact) => {
			const $side = $('<div class="qbs-sum-side"></div>');
			$side.append(frappe.ui.avatar({ image: logo, label, size: "md", shape }));
			const $text = $('<div class="qbs-sum-side-text"></div>').appendTo($side);
			$('<b class="qbs-sum-name"></b>').text(name).appendTo($text);
			$('<span class="qbs-sum-fact"></span>').text(fact).appendTo($text);
			return $side;
		};
		$flow.append(
			side("/assets/quickbooks_integration/images/quickbooks-logo.svg", "QuickBooks", undefined, doc.qbo_company_name || __("QuickBooks"), [__("QuickBooks"), doc.environment === "Production" ? __("Production") : __("Sandbox")].join(" · ")),
			// The move always goes into ERPNext; "Sync both ways" also sends changes back.
			$('<span class="qbs-sum-arrow" role="img"></span>')
				.attr("aria-label", direction === "both" ? __("Both ways") : __("Into ERPNext"))
				.html(frappe.utils.icon(direction === "both" ? "arrow-left-right" : "arrow-right", "md")),
			side("/assets/erpnext/images/erpnext-logo.svg", "ERPNext", "square", doc.company || doc.new_company_name || __("ERPNext"), [__("ERPNext"), doc.home_currency].filter(Boolean).join(" · "))
		);
		const $rows = $('<dl class="qbs-sum-rows"></dl>').appendTo($card);
		rows.forEach(([key, label, value]) => {
			const $row = $('<div class="qbs-sum-row"></div>').attr("data-key", key).appendTo($rows);
			$("<dt></dt>").text(label).appendTo($row);
			$("<dd></dd>").text(value).appendTo($row);
			$row.append(edit(key, label));
		});
		// The count of the maps comes from its own read.
		frappe.xcall(`${FIELD_METHOD}.get_field_maps`, { connection: this.connection }).then((state) => {
			const n = (state.maps || []).length;
			$rows.find('[data-key="fields"] dd').text(n ? (n === 1 ? __("1 field mapped") : __("{0} fields mapped", [n])) : __("None mapped"));
		});
	}

	// ------------------------------------------------------------ Move

	render_migrate() {
		const $holder = $('<div class="qbs-migrate"></div>').appendTo(this.$body);
		// The skeleton has about the height of the two cards, so the footer moves little.
		[["100%", "188px"], ["100%", "128px"]].forEach(([width, height]) => $holder.append(frappe.ui.skeleton({ width, height })));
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
		if (!["review", "migrate"].includes(this.cur)) return;
		const $holder = this.$body.find(".qbs-migrate").empty();
		// Outline: the footer keeps the one solid button of the screen.
		$holder.append(frappe.ui.empty_state({ icon: "circle-alert", title: __("The step could not load"), description: __("Read the message, then try again."), actions: [{ label: __("Try again"), variant: "outline", onclick: () => this.render() }] }));
		this.set_gate(__("The step could not load. Try again."));
	}

	paint_migrate(view) {
		if (!["review", "migrate"].includes(this.cur)) return;
		// The Move screen before the start, and the Review screen after it, open the right one.
		if (this.cur === "migrate" && !view.started) return this.go(this.step_keys().indexOf("review"));
		this.migrate_view = view;
		const $holder = this.$body.find(".qbs-migrate").empty();
		this.set_gate(null);
		// Before the paint: a search that ended shows its result, not the searching state.
		if ((view.pairs !== null && view.pairs !== undefined) || view.failure) this.match_searching = false;
		if (this.cur === "migrate") this.paint_running($holder, view);
		else if (view.started) this.paint_started($holder, view);
		else this.paint_before($holder, view);
		const waiting = view.readiness_running || view.job_running || view.tax_loading || (view.needs_match && this.match_searching);
		if (waiting) this.poll(() => this.refresh_migrate(), 4000);
	}

	// ------------------------------------------------------------ before the start

	// After the start this step has nothing of its own (owner, 21 Dec 2026: it showed a blank page):
	// it opens the Move step, which shows the progress, or the done screen at the end.
	paint_started($holder, view) {
		const i = this.step_keys().indexOf("migrate");
		if (i >= 0 && !this.is_locked(i)) return this.go(i);
		this.set_next_label(__("See the Move"));
		this.save_step = () => "migrate";
	}

	// ------------------------------------------------------------ stock below zero

	paint_shortages($check, items) {
		const rows = items.map((item) => item.shortage);
		const day = (d) => (d ? frappe.datetime.str_to_user(d) : "—");
		const $box = $('<div class="qbs-short"></div>').appendTo($check);
		const $head = $('<div class="qbs-ready-row qbs-short-head"></div>').appendTo($box);
		$head.append(frappe.utils.icon("triangle-alert", "sm"));
		const $text = $("<div></div>").appendTo($head);
		$("<b></b>").text(rows.length === 1 ? __("1 item goes below zero in QuickBooks history") : __("{0} items go below zero in QuickBooks history", [rows.length])).appendTo($text);
		$("<p></p>").text(__("ERPNext never lets stock go below zero, so the move cannot post these sales.")).appendTo($text);

		const $table = $('<div class="qbs-short-table"></div>').appendTo($box);
		const $th = $('<div class="qbs-short-row is-head"></div>').appendTo($table);
		[__("Item"), __("First below zero"), __("Lowest"), __("Cause"), "", ""].forEach((label) => $("<span></span>").text(label).appendTo($th));
		rows.forEach((row) => {
			const $row = $('<div class="qbs-short-row"></div>').appendTo($table);
			$("<span></span>").text(row.item).appendTo($row);
			$("<span></span>").text(day(row.first_date || row.date)).appendTo($row);
			$("<span></span>").text(format_number(row.lowest)).appendTo($row);
			$("<span></span>").text(row.first_document || row.document).appendTo($row);
			const $history = $('<div class="qbs-short-history hide"></div>');
			const toggle = $('<button type="button" class="btn btn-xs btn-link"></button>')
				.attr("aria-label", __("Show the history of {0}", [row.item]))
				.append(frappe.utils.icon("chevron-down", "sm"))
				.on("click", () => $history.toggleClass("hide"));
			$row.append(toggle);
			$row.append(frappe.ui.button({ label: __("Fix"), variant: "subtle", size: "sm", onclick: () => this.fix_dialog([row]) }));
			this.paint_history($history, row);
			$history.appendTo($table);
		});

		const $foot = $('<div class="qbs-short-foot"></div>').appendTo($box);
		$('<a href="#"></a>').text(__("Move balances only")).on("click", (e) => { e.preventDefault(); this.go(this.step_keys().indexOf("history")); }).appendTo($foot);
		$foot.append(frappe.ui.button({ label: rows.length === 1 ? __("Fix") : __("Fix all {0}", [rows.length]), variant: "subtle", onclick: () => this.fix_dialog(rows) }));
		this.set_gate(__("Fix the stock that goes below zero first."));
	}

	paint_history($holder, row) {
		const $table = $("<table></table>").appendTo($holder);
		const first = row.first_document;
		(row.history || []).forEach((h) => {
			const $tr = $("<tr></tr>").appendTo($table);
			const mark = h.document === first && h.balance < 0 ? __("first below zero") : h.balance === row.lowest && h.document === row.document ? __("lowest") : "";
			if (mark) $tr.addClass("is-mark");
			$("<td></td>").text(h.date ? frappe.datetime.str_to_user(h.date) : __("Before")).appendTo($tr);
			$("<td></td>").text(h.document).appendTo($tr);
			$("<td></td>").text(h.qty === null || h.qty === undefined ? "" : (h.qty > 0 ? "+" : "") + format_number(h.qty)).appendTo($tr);
			$("<td></td>").text(format_number(h.balance)).appendTo($tr);
			$("<td></td>").text(mark ? `← ${mark}` : "").appendTo($tr);
		});
	}

	fix_dialog(rows) {
		frappe.dom.freeze(__("Reading QuickBooks…"));
		this.call("get_stock_fix_options", { connection: this.connection })
			.then((options) => {
				frappe.dom.unfreeze();
				this.open_fix_dialog(rows, options);
			})
			.catch(() => frappe.dom.unfreeze());
	}

	open_fix_dialog(rows, options) {
		const methods = [];
		if (options.can_adjust) methods.push({ value: "adjustment", label: __("Inventory adjustment, quantity only, no supplier") });
		methods.push({ value: "bill", label: __("Bill from a supplier") });
		const dialog = new frappe.ui.Dialog({
			title: rows.length === 1 ? __("Fix {0} in QuickBooks", [rows[0].item]) : __("Fix {0} items in QuickBooks", [rows.length]),
			size: "large",
			fields: [
				{ fieldtype: "HTML", fieldname: "intro" },
				{ fieldtype: "Select", fieldname: "method", label: __("Add stock with"), options: methods, default: options.default_method, reqd: 1 },
				{ fieldtype: "Select", fieldname: "vendor", label: __("Supplier"), options: [{ value: "", label: "" }, ...options.vendors], depends_on: "eval:doc.method === 'bill'" },
				{ fieldtype: "HTML", fieldname: "rows" },
				{ fieldtype: "Select", fieldname: "account", label: __("Adjustment account"), options: options.accounts, default: options.default_account, depends_on: "eval:doc.method === 'adjustment'" },
				{ fieldtype: "HTML", fieldname: "warning" },
			],
			primary_action_label: __("Add in QuickBooks"),
			primary_action: (values) => {
				const lines = rows.map((row, i) => ({ item_id: row.item_id, item: row.item, date: row.first_date || row.date, qty: flt($qty[i].val()), cost: row.cost }));
				dialog.disable_primary_action();
				this.call("fix_stock_shortages", { connection: this.connection, rows: lines, method: values.method, account: values.account, vendor: values.vendor })
					.then(() => {
						dialog.hide();
						frappe.show_alert({ message: __("Stock added in QuickBooks. The check runs again."), indicator: "green" });
						this.refresh_migrate();
					})
					.catch(() => dialog.enable_primary_action());
			},
		});
		$("<p class='text-muted'></p>").text(__("The app adds stock in QuickBooks on the first day each item goes below zero. Then the check runs again.")).appendTo(dialog.fields_dict.intro.$wrapper);
		const $table = $('<table class="qbs-fix-table"></table>').appendTo(dialog.fields_dict.rows.$wrapper);
		const $hr = $("<tr></tr>").appendTo($("<thead></thead>").appendTo($table));
		[__("Item"), __("Date"), __("Quantity"), __("Cost each"), __("Value")].forEach((h) => $("<th></th>").text(h).appendTo($hr));
		const $body = $("<tbody></tbody>").appendTo($table);
		const $qty = [];
		const $value = [];
		const $total = $('<td class="qbs-fix-total" colspan="5"></td>');
		const money = (v) => format_currency(v, "USD");
		const totals = () => {
			let sum = 0;
			rows.forEach((row, i) => {
				const value = flt($qty[i].val()) * flt(row.cost);
				sum += value;
				$value[i].text(money(value));
			});
			$total.text(__("Total {0}", [money(sum)]));
		};
		rows.forEach((row) => {
			const $tr = $("<tr></tr>").appendTo($body);
			$("<td></td>").text(row.item).appendTo($tr);
			$("<td></td>").text(frappe.datetime.str_to_user(row.first_date || row.date)).appendTo($tr);
			const $input = $('<input type="number" min="0" step="any" class="form-control input-xs">').val(Math.ceil(-row.lowest)).on("input", totals);
			$qty.push($input);
			$("<td></td>").append($input).appendTo($tr);
			$("<td></td>").text(money(row.cost)).appendTo($tr);
			const $v = $("<td></td>").appendTo($tr);
			$value.push($v);
		});
		$("<tr></tr>").append($total).appendTo($body);
		totals();
		dialog.fields_dict.warning.$wrapper.append(
			frappe.ui.alert({ title: __("This writes {0} documents to QuickBooks", [rows.length]), description: __("They stay in QuickBooks after the move, so your QuickBooks books change too. You can undo them until the move starts.") })
		);
		dialog.show();
	}

	undo_fix(fix) {
		frappe.confirm(__("Delete the {0} documents of the fix in QuickBooks? The check then runs again.", [fix.count]), () => {
			this.call("undo_stock_fix", { connection: this.connection }).then(() => {
				frappe.show_alert({ message: __("The fix is deleted in QuickBooks. The check runs again."), indicator: "green" });
				this.refresh_migrate();
			});
		});
	}

	check_again() {
		return this.call("run_readiness", { connection: this.connection })
			.then(() => this.refresh_migrate())
			.catch(() => {});
	}

	// An existing company: the QuickBooks records with the same name as ERPNext records.
	paint_match($holder, view) {
		const $card = this.card(__("Records that are already in ERPNext"), null, $holder);
		if ((view.pairs === null || view.pairs === undefined) && this.match_searching) {
			$card.append(frappe.ui.skeleton({ width: "100%", height: "28px" }));
			this.note($card, __("ERPNext looks for matching records…"));
			this.set_gate(this.gate_message || __("Wait until the search for matching records ends."));
			return;
		}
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
				// The card shows the search while it runs, so no toast says it again.
				this.match_searching = true;
				return this.refresh_migrate();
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

	// The migration copies attachments, so their settings are under "More options" here.
	render_attachment_options($more) {
		const doc = this.doc();
		const copy = this.control($more, { fieldtype: "Check", fieldname: "attachments_enabled", label: __("Copy attachments") }, doc.attachments_enabled);
		const size = this.control($more, { fieldtype: "Int", fieldname: "attachment_size_limit_mb", label: __("Largest attachment (MB)") }, doc.attachment_size_limit_mb);
		return () => ({ attachments_enabled: copy.get_value() ? 1 : 0, attachment_size_limit_mb: size.get_value() });
	}

	start_migration(view, options) {
		// With no pair found, the decision is "make each record new".
		const decide = view.needs_match && view.pairs && !view.pairs.length && !view.match_accepted ? this.call("accept_matches", { connection: this.connection, keys: [] }) : Promise.resolve();
		return decide
			.then(() => this.call("start_migration", { connection: this.connection, options }))
			// No toast: the Move screen that shows the running part is the confirmation.
			.then(() => "migrate");
	}

	// ------------------------------------------------------------ running and done

	paint_running($holder, view) {
		this.set_next_label(__("Continue"));
		const done = view.result && !view.job_running && !view.failure;
		// The end of the move: the done screen of steps_done.js (design of 20 Dec 2026).
		if (done) return this.paint_done($holder, view);
		this.paint_move_head($holder, view);
		// A stopped chain: the alert gives the reason, and the one footer button is Resume.
		if (view.failure) {
			$holder.append(frappe.ui.alert({ title: __("The migration stopped"), description: view.failure, theme: "red" }));
		}
		const $list = $('<div class="qbs-move-list"></div>').appendTo($holder);
		view.checklist.forEach((row) => {
			const $row = $(`<div class="qbs-list-row is-${row.status}"></div>`).appendTo($list);
			$('<span class="qbs-list-icon"></span>').html(frappe.utils.icon(CHECKLIST_ICON[row.status], "sm")).appendTo($row);
			$('<span class="qbs-list-label"></span>').text(row.label).appendTo($row);
			$('<span class="qbs-list-count text-muted"></span>').text(this.checklist_text(row)).appendTo($row);
		});
		if (view.job_running) this.note($list, __("You can leave this page. The migration continues."));
		// The supplier tax IDs that QuickBooks hides: they can come in once the suppliers are here.
		if (view.tax_ids && !view.tax_ids.state && view.checklist.length && view.checklist[0].status === "done") this.paint_tax_ids($list, view.tax_ids);
		if (view.failure) {
			this.set_next_label(__("Resume"));
			if (view.tax_loading) this.set_gate(__("Wait until the tax codes load. Then resume."));
			this.save_step = () => this.resume().then(() => null);
			return;
		}
		this.set_gate(__("Wait until the migration ends."));
		this.save_step = null;
	}

	paint_tax_ids($list, tax_ids) {
		const $row = $('<div class="qbs-list-row"></div>').appendTo($list);
		$('<span class="qbs-list-icon"></span>').html(frappe.utils.icon("triangle-alert", "sm")).appendTo($row);
		$('<span class="qbs-list-label"></span>').text(
			tax_ids.count === 1
				? __("Supplier tax IDs: 1 supplier has one in QuickBooks, but QuickBooks hides it from other apps.")
				: __("Supplier tax IDs: {0} suppliers have one in QuickBooks, but QuickBooks hides them from other apps.", [tax_ids.count])
		).appendTo($row);
		$row.append(frappe.ui.button({ label: __("Skip"), variant: "ghost", size: "sm", onclick: () => this.call("skip_tax_ids", { connection: this.connection }).then(() => this.refresh_migrate()) }));
		$row.append(frappe.ui.button({ label: __("Import tax IDs"), variant: "subtle", size: "sm", onclick: () => this.import_tax_ids() }));
	}

	// The same import as the QuickBooks menu of the connection: the user exports the Vendor Contact
	// List, which shows each tax ID in full, and uploads it. The server checks the last four digits.
	import_tax_ids() {
		const method = "quickbooks_integration.setup.tax_ids";
		frappe.xcall(`${method}.tax_id_status`, { connection: this.connection }).then((status) => {
			const dialog = new frappe.ui.Dialog({
				title: __("Import Supplier Tax IDs"),
				fields: [
					{ fieldtype: "HTML", fieldname: "steps" },
					{ fieldtype: "Attach", fieldname: "file_url", label: __("Vendor Contact List"), reqd: 1 },
				],
				primary_action_label: __("Import"),
				primary_action: (values) => {
					dialog.hide();
					frappe.xcall(`${method}.import_tax_ids`, { connection: this.connection, file_url: values.file_url }).then((result) => {
						frappe.show_alert({ message: __("{0} tax IDs imported.", [result.applied || 0]), indicator: result.applied ? "green" : "orange" });
						this.refresh_migrate();
					});
				},
			});
			const $steps = dialog.fields_dict.steps.$wrapper;
			$("<p></p>").text(__("QuickBooks has a tax ID for {0} suppliers. {1} of them have no tax ID in ERPNext.", [(status.rows || []).length, status.missing || 0])).appendTo($steps);
			const $ol = $("<ol></ol>").appendTo($steps);
			$("<li></li>").append($('<a target="_blank" rel="noopener"></a>').attr("href", status.report_url).text(__("Open the Vendor Contact List in QuickBooks"))).appendTo($ol);
			$("<li></li>").text(__("Click Customize, add the column Tax ID, and run the report.")).appendTo($ol);
			$("<li></li>").text(__("Export it as CSV or Excel, then attach the file here.")).appendTo($ol);
			$('<p class="text-muted small"></p>').text(__("ERPNext checks the last four digits of each tax ID against QuickBooks, and does not keep the file.")).appendTo($steps);
			dialog.show();
		});
	}

	// Recurring documents: under "More options", because most companies have none to turn on.
	render_repeats($parent, repeats) {
		if (!repeats.length) return;
		const $more = this.disclosure($parent, __("More options"));
		this.note($more, __("Recurring documents. Turn these on only after you stop them in QuickBooks."));
		const checks = repeats.map((r) => {
			const total = r.total == null ? "" : ` · ${format_currency(r.total)}`;
			const label = `${r.title} · ${__(r.frequency)}${total}`;
			// The titles come from QuickBooks, and the control writes its label as HTML.
			return { name: r.name, control: this.control($more, { fieldtype: "Check", fieldname: `repeat_${r.name}`, label: frappe.utils.escape_html(label) }) };
		});
		$more.append(frappe.ui.button({ label: __("Turn on selected"), variant: "outline", onclick: () => this.turn_on_repeats(checks) }));
	}

	// QuickBooks can still run the same templates (round 1 of phase 9), so the user confirms.
	turn_on_repeats(checks) {
		const selected = checks.filter((c) => c.control.get_value()).map((c) => c.name);
		if (!selected.length) return frappe.ui.toast({ message: __("Select a recurring document first."), type: "warning" });
		frappe.confirm(selected.length === 1 ? __("Stop this template in QuickBooks first. Turn it on in ERPNext now?") : __("Stop these {0} templates in QuickBooks first. Turn them on in ERPNext now?", [selected.length]), () =>
			this.call("finish_setup", { connection: this.connection, auto_repeats: selected })
				.then((r) => frappe.ui.toast({ message: r.enabled === 1 ? __("1 recurring document is on.") : __("{0} recurring documents are on.", [r.enabled]), type: "success" }))
				.then(() => this.render())
				.catch(() => {})
		);
	}

	// The head of the Move screen while the move runs: the two marks with the flow between them. The
	// screen after the move is in steps_done.js.
	paint_move_head($holder, view) {
		this.$root.find(".qbs-hero").remove();
		const $head = $('<div class="qbs-move-head"></div>').prependTo($holder);
		$head.append(qbs_logos("arrow-right", "lg"));
		$head.toggleClass("is-running", !!view.job_running);
	}

	checklist_text(row) {
		if (row.status === "running") return __("Moving…");
		if (row.status === "failed") return __("Stopped");
		if (row.status === "skipped") return __("Not selected");
		if (row.status === "done" && row.records) return row.records === 1 ? __("1 record") : __("{0} records", [format_number(row.records, null, 0)]);
		return "";
	}

	// The alert goes and the stopped part shows as running: that is the confirmation.
	resume() {
		return this.call("start_migration", { connection: this.connection }).then(() => this.refresh_migrate());
	}
}

qbs_add_steps(QuickBooksSetupMigrateStep);
