// QuickBooks Setup: the tabs of "Review Tax Templates" (design of 20 Dec 2026). Loaded through page_js.
//
// - Two stat cards that are also the tabs: Review (the cards that wait) and No Action (the codes
//   that need nothing). Labels in capitals.
// - Review: Repeated Names, Agency Accounts and Older Tax Accounts as resolve cards
//   (Suggested + Accept, "Other option" folded, Done + Change after a choice), codes with no
//   template, and the checks that found nothing to fix.
// - No Action: the legend, one folding row for each state, and a tax code card for each
//   code with its template picker. The search filters the cards.
// Each choice goes to the server at once (decide_tax_item / change_tax_item) and the step paints
// again. A template picked on a card is saved with Continue.

class QuickBooksSetupTaxReviewSteps {
	render_tax_review(review) {
		const P = quickbooks_integration.parts;
		const c = review.counts;
		if (!this.tax_tab) this.tax_tab = c.pending ? "pending" : "imported";
		// The two stat cards are the tabs (owner, 21 Dec 2026): a click shows the list of that card.
		// Both count what their list holds: the cards that wait, and the codes that need nothing.
		const $stats = $('<div class="qbt-stats" role="tablist"></div>').attr("aria-label", __("Tax templates")).appendTo(this.$body);
		frappe.require(["desk_charts.bundle.js", "desk_charts.bundle.css"]).then(() => {
			[
				["pending", __("Review"), c.pending],
				["imported", __("No Action"), c.no_action],
			].forEach(([view, label, value]) => {
				const active = this.tax_tab === view;
				frappe.ui
					.stat_card({ label, value: String(value), onclick: () => active || ((this.tax_tab = view), this.repaint_taxes()) })
					.addClass("qbt-stat-tab")
					.toggleClass("active", active)
					.attr({ role: "tab", "aria-selected": active ? "true" : "false" })
					.appendTo($stats);
			});
		});
		// The search of No Action sits on its own row, on the right.
		const $bar = $('<div class="qbt-searchbar"></div>').appendTo(this.$body);
		const $panel = $('<div class="qbt-panel"></div>').appendTo(this.$body);
		if (this.tax_tab === "imported") this.render_tax_imported($panel, $bar, review);
		else this.render_tax_pending($panel, review, P);
	}

	render_tax_pending($panel, review, P) {
		const items = review.repeated.length + review.agencies.length + (review.older ? 1 : 0) + review.unmapped.length;
		if (!items) $('<div class="qbd-card qbt-note"></div>').text(__("Nothing to review. Each tax code has its template.")).appendTo($panel);
		else if (!review.counts.pending) $('<div class="qbd-card qbt-note"></div>').text(__("Everything is reviewed. You can change a choice on any card below.")).appendTo($panel);
		// One box for each group: its heading is the header, its cards are the rows (owner, 21 Dec 2026).
		if (review.repeated.length) {
			const $group = P.card_group($panel, { title: __("Repeated Names"), hint: __("Two QuickBooks codes share a name. Give their templates names that tell them apart.") });
			review.repeated.forEach((item) => this.tax_name_card($group, item, review.abbr, P));
		}
		if (review.agencies.length) {
			const $group = P.card_group($panel, { title: __("Agency Accounts"), hint: __("QuickBooks posts all rates of a tax agency to one payable account. When ERPNext cannot match the agency to that account by name, the ledger differs from QuickBooks.") });
			review.agencies.forEach((item) => this.tax_agency_card($group, item, review, P));
		}
		if (review.older) this.tax_older_card($panel, review.older, P);
		if (review.unmapped.length) {
			P.heading(__("Codes With No Template"), __("Pick a template for each code, or open its agency above.")).appendTo($panel);
			const $grid = $('<div class="qbt-grid"></div>').appendTo($panel);
			review.unmapped.forEach((card) => this.tax_code_card($grid, card, P));
		}
		if (review.checks.length) {
			// Closed by default (owner, 21 Dec 2026): these checks need nothing from the user.
			P.section($panel, {
				title: __("Other Checks"),
				hint: __("Checks that found nothing to fix."),
				open: false,
				arrow_end: true,
				render_body: ($body) => review.checks.forEach((text) => $('<div class="qbt-check"></div>').append(P.icon("check", "xs"), $("<span></span>").text(text)).appendTo($body)),
			}).addClass("qbt-checks");
		}
	}

	tax_name_card($panel, item, abbr, P) {
		const names = {};
		const rows = item.codes.map((code) => {
			names[code.tax_map] = code.suggested;
			const input = ($cell) =>
				$('<input type="text" class="form-control input-xs qbt-name">')
					.attr("aria-label", __("New name for {0} {1}", [item.name, code.rate]))
					.val(code.suggested)
					.on("input", (e) => (names[code.tax_map] = e.target.value))
					.appendTo($cell);
			return { left: { text: item.name, note: code.rate }, right: item.done ? { text: code.template } : { old: code.template, input, text: "", note: abbr ? `- ${abbr}` : "" } };
		});
		P.resolve_card($panel, {
			title: item.name,
			title_hint: item.same_rate
				? __("QuickBooks has {0} codes named “{1}” with the same total rate, so the suggested names add the QuickBooks code ID.", [item.codes.length, item.name])
				: __("QuickBooks has {0} codes named “{1}” with different rates, so the suggested names add the rate.", [item.codes.length, item.name]),
			left_caption: __("QuickBooks"), right_caption: __("ERPNext"),
			rows,
			suggested: { title: __("Rename Both"), why: __("ERPNext needs a different template name for each code. The new names add what tells them apart, and you can type your own.") },
			other: { title: __("Keep the Current Names"), why: __("The two templates keep their names. The names stay close, so pick with care on documents.") },
			done: item.done,
			on_choose: (choice) => this.tax_item("decide_tax_item", { key: item.key, choice: choice === "suggested" ? "rename" : "keep", value: names }),
			on_change: () => this.tax_item("change_tax_item", { key: item.key }),
		});
	}

	tax_agency_card($panel, item, review, P) {
		let account = item.suggested || "";
		const pick = ($cell) =>
			$('<div class="qbd-pick qbd-pick-fill"></div>')
				.append(frappe.ui.combobox({ options: review.account_choices, value: account, placeholder: __("Select an account"), on_change: (value) => (account = value) }))
				.appendTo($cell);
		const old = item.current_label || __("No account");
		P.resolve_card($panel, {
			title: item.agency,
			title_hint: item.suggested ? __("QuickBooks posts this agency to “{0}”. ERPNext posts it to another account, because the agency name and the account name differ.", [item.suggested_label]) : __("ERPNext found no payable account for this agency. Pick the account that QuickBooks posts it to."),
			left_caption: __("QuickBooks"), right_caption: __("ERPNext"),
			rows: [{ left: { text: item.suggested_label || __("No account found by name") }, right: item.done ? { text: item.now_label || __("No account") } : { old, input: pick } }],
			suggested: item.suggested ? { title: __("Use the QuickBooks Account"), why: __("The account that QuickBooks uses for this agency. The ledger matches QuickBooks.") } : { title: __("Choose the Payable Account"), why: __("Pick the account above. The template rows of this agency post to it.") },
			other: { title: __("Keep Separate Account"), why: __("The tax stays in a separate account. The ledger differs from QuickBooks.") },
			done: item.done,
			on_choose: (choice) => {
				if (choice === "suggested" && !account) {
					frappe.ui.toast({ message: __("Select the payable account of {0}.", [item.agency]), type: "warning" });
					return null;
				}
				return this.tax_item("decide_tax_item", { key: item.key, choice: choice === "suggested" ? "use" : "keep", value: { account } });
			},
			on_change: () => this.tax_item("change_tax_item", { key: item.key }),
		});
	}

	tax_older_card($panel, item, P) {
		P.resolve_card($panel, {
			heading: __("Older Tax Accounts"),
			hint: __("Tax payable accounts from before QuickBooks Automated Sales Tax. No tax code posts to them now, but older documents can."),
			single: true,
			left_caption: __("QuickBooks"),
			rows: item.accounts.map((a) => ({ left: { text: a.label, note: a.entries === 1 ? __("1 entry") : __("{0} entries", [a.entries]) } })),
			suggested: { title: __("Keep as They Are"), why: __("Older documents post to them, as in QuickBooks, so the ledger matches QuickBooks.") },
			other: { title: __("Close to New Documents"), why: __("New ERPNext documents cannot use them. A later QuickBooks document that posts to them waits in Exceptions.") },
			done: item.done,
			on_choose: (choice) => this.tax_item("decide_tax_item", { key: "older", choice: choice === "suggested" ? "keep" : "close" }),
			on_change: () => this.tax_item("change_tax_item", { key: "older" }),
		});
	}

	render_tax_imported($panel, $bar, review) {
		const P = quickbooks_integration.parts;
		const search = frappe.ui.form.make_control({ df: { fieldtype: "Data", placeholder: __("Search a code, state or county") }, parent: $('<div class="qbt-search"></div>').appendTo($bar), render_input: true, only_input: true });
		search.refresh();
		P.search_icon(search);
		search.$input.val(this.tax_query || "").attr("aria-label", __("Search tax codes"));
		const $box = $('<div class="qbd-box"></div>').appendTo($panel);
		const $intro = $('<div class="qbt-intro"></div>').appendTo($box);
		// The legend on the outer edge; its meaning in the information icon (owner, 21 Dec 2026: no lede).
		P.rate_legend().appendTo($intro);
		P.info(__("Each QuickBooks tax code becomes one ERPNext tax template. Each part of its rate becomes one tax row in that template.")).appendTo($intro);
		const $groups = $('<div></div>').appendTo($box);
		const paint = () => {
			const q = (this.tax_query || "").toLowerCase();
			const hit = (card, group) => !q || [card.name, group.label, ...card.parts.map((p) => p.label)].join(" ").toLowerCase().includes(q);
			$groups.empty();
			let shown = 0;
			// The first state opens by itself on the first visit, as in the design.
			if (!this.tax_open && review.groups.length) this.tax_open = { [review.groups[0].label]: true };
			review.groups.forEach((group) => {
				const cards = group.cards.filter((card) => hit(card, group));
				if (!cards.length) return;
				shown += cards.length;
				P.group_toggle($groups, { label: group.label, aside: group.aside, open: !!q || (this.tax_open || {})[group.label], render_body: ($b) => {
					(this.tax_open = this.tax_open || {})[group.label] = true;
					cards.forEach((card) => this.tax_code_card($b, card, P));
				} });
			});
			if (!shown) $('<div class="qbt-empty"></div>').text(__("No tax code matches “{0}”.", [this.tax_query])).appendTo($groups);
		};
		search.$input.on("input", frappe.utils.debounce(() => ((this.tax_query = search.$input.val()), paint()), 200));
		paint();
	}

	// One tax code card. A template picked here is saved with Continue.
	tax_code_card($parent, card, P) {
		const side = card.tax_type === "Purchase" ? "purchase" : "sales";
		const changed = (this.tax_changes || {})[card.tax_map];
		const choices = ((this.state.tax_templates || {})[side] || []).slice();
		const template = (changed && changed[`${side}_template`]) || card.template || "";
		if (template && !choices.includes(template)) choices.unshift(template);
		P.rate_card($parent, {
			name: card.name,
			rate: card.rate,
			parts: card.parts,
			template: template || __("No template yet"),
			choices,
			line: card.line,
			on_template: (value) => {
				this.tax_changes[card.tax_map] = { name: card.tax_map, [`${side}_template`]: value };
			},
		});
	}
}

qbs_add_steps(QuickBooksSetupTaxReviewSteps);
