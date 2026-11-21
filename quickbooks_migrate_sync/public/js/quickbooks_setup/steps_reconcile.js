// QuickBooks Setup: the Reconcile step (phase 4). Loaded through page_js.
// The reconciliation runs as a job. The step shows the result of each check and the rows
// that differ, and it polls while the job runs.

class QuickBooksSetupReconcileStep {
	render_reconcile() {
		const $holder = $('<div class="qbs-migrate"></div>').appendTo(this.$body);
		$holder.append(frappe.ui.skeleton({ width: "100%", height: "72px" }));
		this.save_step = () =>
			this.call("run_reconciliation", { connection: this.connection }).then(() => {
				frappe.ui.toast({ message: __("The reconciliation started.") });
				this.refresh_reconcile();
				return null;
			});
		this.refresh_reconcile($holder);
	}

	refresh_reconcile($holder) {
		$holder = $holder || this.$body.find(".qbs-migrate");
		if (!$holder.length) return;
		clearTimeout(this.reconcile_timer);
		return this.call("get_reconcile_state", { connection: this.connection })
			.then((state) => {
				if (this.cur !== "reconcile") return;
				const $next = $("<div></div>");
				try {
					this.render_checks($next, state);
				} catch (e) {
					console.error(e);
					$next.empty().append(frappe.ui.alert({ title: __("The reconciliation could not show"), description: String(e), theme: "red" }));
				}
				$holder.empty().append($next.children());
				if (state.job_running) this.reconcile_timer = setTimeout(() => this.refresh_reconcile(), 3000);
			})
			.catch((e) => console.error(e));
	}

	render_checks($holder, state) {
		if (state.failure) $holder.append(frappe.ui.alert({ title: __("The last job stopped"), description: state.failure, theme: "red" }));
		if (state.job_running) $holder.append(frappe.ui.alert({ title: __("A migration job is running. The result shows when it ends."), theme: "blue" }));
		const result = state.reconciliation;
		const $card = this.card_in($holder, __("Reconciliation"), result ? frappe.ui.badge({ label: __(result.result), theme: result.result === "PASS" ? "green" : "red" }) : null);
		if (!result) {
			const actions = state.migration_complete && !state.job_running ? [{ label: __("Run reconciliation"), variant: "solid", onclick: () => this.save_step() }] : [];
			$card.append(frappe.ui.empty_state({ icon: "scale", title: __("No reconciliation yet"), description: __("The reconciliation compares the counts, the ledger, the parties, the stock, the opening account, and a second run."), actions }));
			return;
		}
		this.note($card, __("Last run: {0}. Open the QuickBooks Reconciliation report for every row.", [frappe.datetime.str_to_user(state.reconciled_on)]));
		(result.checks || []).forEach((check) => {
			const bad = (check.rows || []).filter((r) => !r.ok);
			const $row = $('<div class="qbs-migrate-row"></div>').appendTo($card);
			$row.append(`<div class="qbs-migrate-name"><b>${frappe.utils.escape_html(check.check)}</b></div>`);
			const rows = (check.rows || []).length;
			const counts = rows === 1 ? __("1 row, {0} differ", [bad.length]) : __("{0} rows, {1} differ", [rows, bad.length]);
			$row.append($('<div class="qbs-migrate-counts text-muted"></div>').text(counts));
			$row.append(frappe.ui.badge({ label: __(check.result), theme: check.result === "PASS" ? "green" : "red" }));
			bad.slice(0, 5).forEach((r) => {
				this.note($card, __("{0}: QuickBooks {1}, ERPNext {2}", [r.label || r.entity, r.qbo, r.erpnext]));
			});
		});
		if (result.result === "PASS") $card.append(frappe.ui.alert({ title: __("Every check passed. A sync mode can start after this step."), theme: "green" }));
	}
}

qbs_add_steps(QuickBooksSetupReconcileStep);
