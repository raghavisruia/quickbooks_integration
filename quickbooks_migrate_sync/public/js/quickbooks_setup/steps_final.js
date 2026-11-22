// QuickBooks Setup: the Final Move step (phase 9, D29). Loaded through page_js.
// The migration made each QuickBooks recurring template a draft with a disabled Auto Repeat.
// The step lists them. The user selects the ones that ERPNext must run, and enables them.

class QuickBooksSetupFinalStep {
	render_final() {
		const $holder = $('<div class="qbs-final"></div>').appendTo(this.$body);
		$holder.append(frappe.ui.skeleton({ width: "100%", height: "72px" }));
		this.save_step = () => this.enable_selected();
		this.refresh_final($holder);
	}

	refresh_final($holder) {
		$holder = $holder || this.$body.find(".qbs-final");
		if (!$holder.length) return;
		return this.call("get_final_state", { connection: this.connection })
			.then((state) => {
				if (this.cur !== "final") return;
				// The DataTable measures its cells, so it renders in the page, not in a detached element.
				$holder.empty();
				try {
					this.render_repeats($holder, state);
				} catch (e) {
					console.error(e);
					$holder.empty().append(frappe.ui.alert({ title: __("The Final Move step could not show"), description: String(e), theme: "red" }));
				}
			})
			.catch((e) => console.error(e));
	}

	render_repeats($holder, state) {
		const rows = state.auto_repeats || [];
		const waiting = rows.filter((r) => r.disabled);
		const $card = this.card_in($holder, __("Recurring templates"), frappe.ui.badge({ label: __("{0} disabled", [waiting.length]), theme: waiting.length ? "yellow" : "green" }));
		this.note($card, __("Each QuickBooks recurring template is a draft document with an Auto Repeat. The Auto Repeat stays disabled, so ERPNext makes no document from it. Enable the ones that ERPNext must run, then stop the same templates in QuickBooks."));
		this.table_rows = [];
		if (!rows.length) {
			$card.append(frappe.ui.empty_state({ icon: "repeat", title: __("No recurring templates"), description: __("The migration found no recurring template in QuickBooks.") }));
			this.set_gate(__("No recurring template waits to be enabled."));
			return;
		}
		if (!waiting.length) this.set_gate(__("Each Auto Repeat is enabled."));
		this.syncing = ["One-way Sync", "Two-way Sync"].includes(state.mode);
		if (this.syncing && waiting.length) {
			$card.append(frappe.ui.alert({ title: __("QuickBooks sync is still on. If QuickBooks still runs the same templates, both systems make the same documents."), theme: "yellow" }));
		}
		const $table = $("<div></div>").appendTo($card);
		this.table_rows = rows;
		this.repeat_table = new frappe.DataTable($table.get(0), {
			columns: [__("Document"), __("Frequency"), __("Start date"), __("Total"), __("Status")].map((name) => ({ name, editable: false })),
			// The titles come from QuickBooks, so each cell is escaped.
			data: rows.map((r) =>
				[`${__(r.reference_doctype)} ${r.title}`, __(r.frequency), frappe.datetime.str_to_user(r.start_date), r.total == null ? "" : format_currency(r.total), __(r.status)].map((v) => frappe.utils.escape_html(String(v ?? "")))
			),
			checkboxColumn: true,
			layout: "fluid",
		});
	}

	enable_selected() {
		const checked = this.repeat_table ? this.repeat_table.rowmanager.getCheckedRows().map((i) => this.table_rows[+i]) : [];
		const names = checked.filter((r) => r.disabled).map((r) => r.name);
		if (!names.length) {
			frappe.ui.toast({ message: __("Select a disabled Auto Repeat first."), type: "warning" });
			return null;
		}
		const run = () =>
			this.call("enable_auto_repeats", { connection: this.connection, names }).then((r) => {
				frappe.ui.toast({ message: __("{0} Auto Repeat records are enabled.", [r.enabled]) });
				this.refresh_final();
				return null;
			});
		if (!this.syncing) return run();
		// While the sync runs, QuickBooks can still make the same documents (round 1 of phase 9).
		return new Promise((resolve) => {
			frappe.confirm(
				__("Stop these templates in QuickBooks first. Enable {0} Auto Repeat records now?", [names.length]),
				() => resolve(run()),
				() => resolve(null)
			);
		});
	}
}

qbs_add_steps(QuickBooksSetupFinalStep);
