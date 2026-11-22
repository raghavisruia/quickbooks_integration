// QuickBooks Setup: the Migrate step (phase 3: masters). Loaded through page_js.
// The masters run as a background job. The step reads the state again on each progress
// event, and polls while a run is open, so the bars move without a reload.

const MIGRATE_EVENT = "qbo_migrate_progress";

const OPENING_STEP_LABELS = {
	"opening:ledger": __("Ledger"),
	"opening:invoices": __("Open invoices"),
	"opening:bills": __("Open bills"),
	"opening:parties": __("Other party balances"),
	"opening:stock": __("Stock"),
	"opening:history": __("History import"),
	"opening:extras": __("Budgets, recurring templates, and attachments"),
};

class QuickBooksSetupMigrateStep {
	render_migrate() {
		this.watch_migrate();
		const $holder = $('<div class="qbs-migrate"></div>').appendTo(this.$body);
		$holder.append(frappe.ui.skeleton({ width: "100%", height: "72px" }));
		this.save_step = () =>
			this.call("migrate_masters", { connection: this.connection }).then(() => {
				frappe.ui.toast({ message: __("The masters migration started.") });
				this.refresh_migrate();
				return null;
			});
		this.refresh_migrate($holder);
	}

	refresh_migrate($holder) {
		$holder = $holder || this.$body.find(".qbs-migrate");
		if (!$holder.length) return;
		clearTimeout(this.migrate_timer);
		return Promise.all([
			this.call("get_migrate_state", { connection: this.connection }),
			this.call("get_reconcile_state", { connection: this.connection }),
		])
			.then(([state, opening]) => {
				if (this.cur !== "migrate") return;
				// Build the new view apart, and swap it in only when it is complete. A render
				// error then shows as an alert, not as an empty card.
				const $next = $('<div class="qbs-migrate-view"></div>');
				try {
					if (state.failure) $next.append(frappe.ui.alert({ title: __("The last job stopped"), description: state.failure, theme: "red" }));
					const stopped = !state.job_running && (state.masters || []).some((r) => r.status === "Running");
					if (stopped) $next.append(frappe.ui.alert({ title: __("A run stopped before its end. Use Migrate masters to resume it."), theme: "yellow" }));
					if (state.job_running) $next.append(frappe.ui.alert({ title: __("The masters migration is running. The rows update as it goes."), theme: "blue" }));
					if (state.needs_match) this.render_match($next, state.pairs);
					this.render_masters($next, state.masters || []);
					this.render_r1($next, state.r1);
					this.render_opening($next, state, opening);
				} catch (e) {
					console.error(e);
					$next.empty().append(frappe.ui.alert({ title: __("The migration state could not show"), description: String(e), theme: "red" }));
				}
				$holder.empty().append($next.children());
				// Poll while the job runs, in case a realtime event does not arrive.
				if (state.job_running) {
					this.migrate_timer = setTimeout(() => this.refresh_migrate(), 3000);
				}
			})
			.catch((e) => console.error(e));
	}

	watch_migrate() {
		if (this.migrate_watched) return;
		this.migrate_watched = true;
		frappe.realtime.on(MIGRATE_EVENT, (data) => {
			if (data.connection === this.connection && this.cur === "migrate") this.refresh_migrate();
		});
	}

	render_match($holder, pairs) {
		const find = () =>
			this.call("find_matches", { connection: this.connection })
				.then(() => frappe.ui.toast({ message: __("The match search started. The pairs show here when it ends.") }))
				.catch(() => {});
		const $card = this.card_in($holder, __("Match existing records"), frappe.ui.button({ label: __("Find matches"), variant: "outline", onclick: find }));
		this.note($card, __("Path 2 pairs QuickBooks accounts, customers, suppliers, and items with ERPNext records of the same name. The migration creates only the records with no pair."));
		if (!pairs) {
			$card.append(frappe.ui.empty_state({ icon: "git-merge", title: __("No match search yet"), actions: [{ label: __("Find matches"), variant: "solid", onclick: find }] }));
			return;
		}
		// Accepting no pair is a decision too: the migration then creates every record as new.
		const accept_keys = (keys) =>
			this.call("accept_matches", { connection: this.connection, keys })
				.then((r) => {
					frappe.ui.toast({ message: __("{0} pairs accepted.", [r.accepted]) });
					this.refresh_migrate();
				})
				.catch(() => {});
		if (!pairs.length) {
			this.note($card, __("The search found no pairs. The migration creates every record."));
			$('<div class="qbs-actions"></div>').append(frappe.ui.button({ label: __("Create all as new"), variant: "solid", onclick: () => accept_keys([]) })).appendTo($card);
			return;
		}
		const $table = $("<div></div>").appendTo($card);
		const table = new frappe.DataTable($table.get(0), {
			columns: [__("Type"), __("QuickBooks name"), __("ERPNext record")].map((name) => ({ name, editable: false })),
			// The names come from QuickBooks and from users, so each cell is escaped.
			data: pairs.map((p) => [__(p.entity), p.qbo_name, p.name].map((v) => frappe.utils.escape_html(v))),
			checkboxColumn: true,
			layout: "fluid",
		});
		const accept = () => {
			const keys = table.rowmanager.getCheckedRows().map((i) => pairs[+i]).map((p) => ({ entity: p.entity, qbo_id: p.qbo_id }));
			if (keys.length) return accept_keys(keys);
			frappe.confirm(__("No pair is selected, so every QuickBooks record becomes a new record. Continue?"), () => accept_keys([]));
		};
		$('<div class="qbs-actions"></div>').append(frappe.ui.button({ label: __("Accept selected pairs"), variant: "solid", onclick: accept })).appendTo($card);
	}

	render_masters($holder, runs) {
		const $card = this.card_in($holder, __("Masters"));
		if (!runs.some((r) => r.name)) {
			$card.append(frappe.ui.empty_state({ icon: "database", title: __("The masters are not migrated yet"), description: __("Use Migrate masters below. The run reads each QuickBooks list in dependency order.") }));
			return;
		}
		runs.forEach((r) => {
			const read = r.records_read || 0;
			const done = Math.min(+r.cursor || 0, read);
			const $row = $('<div class="qbs-migrate-row"></div>').appendTo($card);
			$row.append(`<div class="qbs-migrate-name"><b>${frappe.utils.escape_html(__(r.entity))}</b></div>`);
			const bar = new frappe.ui.Progress({ value: read ? (done / read) * 100 : r.name ? 100 : 0, size: "sm" });
			$row.append(bar.$el);
			const counts = __("{0} of {1}: {2} created, {3} updated, {4} skipped, {5} failed", [done, read, r.records_created || 0, r.records_updated || 0, r.records_skipped || 0, r.records_failed || 0]);
			$row.append($('<div class="qbs-migrate-counts text-muted"></div>').text(r.name ? counts : __("Not run")));
			if (r.status) $row.append(frappe.ui.badge({ label: __(r.status), theme: { Completed: r.records_failed ? "orange" : "green", Running: "blue", Failed: "red" }[r.status] || "gray" }));
			if (r.status === "Failed" && r.error) $card.append(frappe.ui.alert({ title: __("The masters job stopped"), description: r.error, theme: "red" }));
		});
	}

	render_r1($holder, r1) {
		const $card = this.card_in($holder, __("Counts check (R1)"));
		if (!r1) {
			this.note($card, __("The check runs at the end of each masters run. It compares the QuickBooks count of each list with the migrated records."));
			return;
		}
		$card.append(frappe.ui.badge({ label: __(r1.result), theme: r1.result === "PASS" ? "green" : "red" }));
		(r1.rows || []).filter((row) => !row.ok).forEach((row) => {
			this.note($card, __("{0}: {1} in QuickBooks, {2} migrated.", [__(row.entity), row.qbo, row.erpnext]));
		});
	}

	render_opening($holder, state, opening) {
		const ready = state.r1 && state.r1.result === "PASS";
		const start = () =>
			this.call("migrate_opening", { connection: this.connection })
				.then(() => {
					frappe.ui.toast({ message: __("The opening balances migration started.") });
					this.refresh_migrate();
				})
				.catch(() => {});
		const $button = frappe.ui.button({
			label: __("Migrate opening balances"),
			variant: "solid",
			disabled: !ready || state.job_running,
			tooltip: !ready ? __("Check R1 must pass first.") : state.job_running ? __("A migration job is running.") : undefined,
			onclick: start,
		});
		const $card = this.card_in($holder, __("Opening balances"), $button);
		this.note($card, __("The ledger, the open invoices and bills, the other party balances, the employee balances, and the stock, as of the opening date. With a history start date, the history import follows."));
		(opening.opening || []).forEach((run) => {
			const label = OPENING_STEP_LABELS[run.step] || run.step;
			const counts = run.records_in_review
				? __("{0} created, {1} in review", [run.records_created || 0, run.records_in_review])
				: __("{0} created", [run.records_created || 0]);
			$card.append(`<div class="qbs-kv"><span>${frappe.utils.escape_html(label)}</span><span>${frappe.utils.escape_html(counts)}</span></div>`);
			(run.warnings || []).forEach((warning) => $card.append(frappe.ui.alert({ title: warning, theme: "yellow" })));
		});
		if (opening.migration_complete) $card.append(frappe.ui.alert({ title: __("The migration is complete. Continue to Reconcile."), theme: "green" }));
	}

	card_in($holder, title, $right) {
		const $card = $(`<div class="qbs-card"><div class="qbs-card-h"><b></b><div class="qbs-card-h-right"></div></div><div class="qbs-card-b"></div></div>`).appendTo($holder);
		$card.find(".qbs-card-h b").text(title);
		if ($right) $card.find(".qbs-card-h-right").append($right);
		return $card.find(".qbs-card-b");
	}
}

qbs_add_steps(QuickBooksSetupMigrateStep);
