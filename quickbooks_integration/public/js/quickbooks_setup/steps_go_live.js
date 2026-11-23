// QuickBooks Setup: the step "Go live" (wireframe W6, D2, D23, D29). Loaded through page_js.
// The user chooses whether QuickBooks stays in sync and in which direction, opens the sync rules
// only when needed, and selects the recurring documents that ERPNext runs from now on.

const RULE_LABELS = {
	conflict_rule: __("When both systems change a record"),
	edit_rule: __("When a synced document changes in QuickBooks"),
	poll_interval_minutes: __("Check QuickBooks every (minutes)"),
	attachments_enabled: __("Copy attachments"),
	attachment_size_limit_mb: __("Largest attachment (MB)"),
	taxjar_keep_qbo_tax: __("Keep the QuickBooks tax on documents from QuickBooks"),
	taxjar_file_inbound: __("Send documents from QuickBooks to TaxJar for filing"),
};

class QuickBooksSetupGoLiveStep {
	render_go_live() {
		const $holder = $('<div class="qbs-go-live"></div>').appendTo(this.$body);
		[["100%", "96px"], ["100%", "64px"]].forEach(([width, height]) => $holder.append(frappe.ui.skeleton({ width, height })));
		this.set_gate(__("Wait until the step loads."));
		this.call("get_go_live_state", { connection: this.connection })
			.then((state) => this.paint_go_live($holder, state))
			.catch(() => {
				if (this.cur !== "go_live") return;
				$holder.empty().append(frappe.ui.empty_state({ icon: "circle-alert", title: __("The step could not load"), description: __("Read the message, then try again."), actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.render() }] }));
				this.set_gate(__("The step could not load. Try again."));
			});
	}

	paint_go_live($holder, state) {
		if (this.cur !== "go_live") return;
		$holder.empty();
		this.set_gate(null);
		const $sync = this.card(null, null, $holder);
		const sync = this.control($sync, {
			fieldtype: "Switch",
			fieldname: "sync_on",
			label: __("Keep QuickBooks in sync"),
			description: state.reconciled ? __("New changes in QuickBooks come to ERPNext.") : __("Sync can start only when the books match."),
			read_only: state.reconciled ? 0 : 1,
		});
		sync.set_value(state.sync_on ? 1 : 0);
		const $sub = $('<div class="qbs-sub"></div>').appendTo($sync);
		const $direction_input = this.setting_row($sub, __("Direction"), __("Both ways also sends new ERPNext documents to QuickBooks."));
		const direction = this.toggle_buttons(
			$direction_input,
			[
				{ label: __("QuickBooks → ERPNext"), value: "inbound" },
				{ label: __("Both ways"), value: "both" },
			],
			state.direction
		);
		const rules = this.render_rules($sub, state);
		const show_sub = () => $sub.toggle(!!sync.get_value());
		sync.df.change = show_sub;
		$sub.toggle(!!state.sync_on);

		const repeats = state.auto_repeats || [];
		const checks = repeats.length ? this.render_repeats($holder, repeats) : [];

		this.save_step = () => {
			const selected = checks.filter((c) => c.control.get_value()).map((c) => c.name);
			const save = () =>
				this.call("save_go_live", {
					connection: this.connection,
					sync_on: sync.get_value() ? 1 : 0,
					direction: direction.get_value(),
					rules: rules(),
					auto_repeats: selected,
				}).then(() => {
					// No toast: the summary that opens is the confirmation.
					return "summary";
				});
			if (!selected.length) return save();
			// QuickBooks can still run the same templates (round 1 of phase 9).
			return new Promise((resolve, reject) => {
				frappe.confirm(
					selected.length === 1 ? __("Stop this template in QuickBooks first. Turn it on in ERPNext now?") : __("Stop these {0} templates in QuickBooks first. Turn them on in ERPNext now?", [selected.length]),
					() => save().then(resolve, reject),
					() => resolve(null)
				);
			});
		};
	}

	// "Sync rules": folded until the user opens them, like "More options" on the Taxes step.
	render_rules($parent, state) {
		const $rules = $('<div class="qbs-more hide"></div>');
		$('<div class="qbs-more-toggle"></div>')
			.append(frappe.ui.button({ label: __("Sync rules"), icon: "chevron-down", variant: "ghost", size: "sm", onclick: () => $rules.toggleClass("hide") }))
			.appendTo($parent);
		$rules.appendTo($parent);
		const $grid = $('<div class="qbs-grid"></div>').appendTo($rules);
		const controls = {};
		Object.entries(state.rules).forEach(([field, value]) => {
			const select = (state.rule_options || {})[field];
			const fieldtype = select ? "Select" : ["attachments_enabled", "taxjar_keep_qbo_tax", "taxjar_file_inbound"].includes(field) ? "Check" : "Int";
			controls[field] = this.control($grid, { fieldtype, fieldname: field, label: RULE_LABELS[field] || field, options: select ? select.map((o) => ({ label: __(o), value: o })) : undefined }, value);
		});
		return () => Object.fromEntries(Object.entries(controls).map(([k, c]) => [k, c.get_value()]));
	}

	render_repeats($holder, repeats) {
		const $card = this.card(__("Recurring documents"), null, $holder);
		const checks = repeats.map((r) => {
			const total = r.total == null ? "" : ` · ${format_currency(r.total)}`;
			const label = `${r.title} · ${__(r.frequency)}${total}`;
			// The titles come from QuickBooks, and the control writes its label as HTML.
			return { name: r.name, control: this.control($card, { fieldtype: "Check", fieldname: `repeat_${r.name}`, label: frappe.utils.escape_html(label) }) };
		});
		this.note($card, __("Turn these on only after you stop them in QuickBooks."));
		return checks;
	}
}

qbs_add_steps(QuickBooksSetupGoLiveStep);
