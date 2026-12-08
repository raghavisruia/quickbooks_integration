// QuickBooks Setup: the company list (design "QuickBooks Setup", turn 2, of 4 Dec 2026). Loaded
// through page_js. It has no step bar and no footer. "Add company" is the primary action of the
// page head.
//
// - "Connected & syncing": one card for each company with a finished setup. The head has the two
//   logos, the name with the state of its connection, the environment and the sync, and "Settings". A company that lost its
//   QuickBooks access also has "Reconnect". The chevron opens the details: what to review, each
//   row with the action that fixes it, and the counts of the company. A card with lost access
//   opens by itself.
// - "Finish setting up": one row for each unfinished setup: the name, the step it is at
//   ("Step 3 of 6 · Company") over a thin desk progress bar, and "Continue".
// - No company: one empty state with "Add company".

const LIST_ICONS = { qb: "arrow-right", both: "arrow-left-right", none: "pause" };

class QuickBooksSetupSummary {
	render_summary() {
		const companies = (this.state && this.state.companies) || [];
		if (!companies.length) return this.render_first_run();
		const live = companies.filter((c) => c.setup_complete);
		const drafts = companies.filter((c) => !c.setup_complete);
		const $list = $('<div class="qbs-company-list"></div>').appendTo(this.$body);
		if (live.length) {
			const $section = this.list_section($list, __("Connected & syncing"), live.length);
			live.forEach((c) => this.live_card($section, c));
		}
		if (drafts.length) {
			const $box = $('<div class="qbs-box qbs-setup-list"></div>').appendTo(this.list_section($list, __("Finish setting up"), drafts.length));
			drafts.forEach((c) => this.setup_row($box, c));
		}
	}

	list_section($parent, title, count) {
		const $section = $('<section class="qbs-list-section"></section>').appendTo($parent);
		$('<h3 class="qbs-list-title"></h3>').append($("<span></span>").text(title), $('<span class="qbs-list-count"></span>').text(count)).appendTo($section);
		return $section;
	}

	render_first_run() {
		const $empty = $('<div class="qbs-first-run"></div>').appendTo(this.$body);
		$empty.append(qbs_logos("arrow-right", "lg"));
		$empty.append(
			frappe.ui.empty_state({
				title: __("Connect your first QuickBooks company"),
				description: __("Connect QuickBooks, set up the company, choose the history, map the taxes, then move your data."),
				actions: [{ label: __("Add company"), icon: "plus", variant: "solid", onclick: () => this.start_new() }],
			})
		);
	}

	// ------------------------------------------------------------ a live company

	live_card($parent, c) {
		const lost = c.status !== "Connected";
		const name = c.qbo_company || c.company || c.name;
		this.open_cards = this.open_cards || {};
		const $card = $('<div class="qbs-box qbs-live-card"></div>').appendTo($parent);
		const $head = $('<div class="qbs-live-head"></div>').appendTo($card);
		$head.append(qbs_logos(LIST_ICONS[c.direction] || "pause", "md"));
		const $text = $('<div class="qbs-box-text"></div>').appendTo($head);
		$('<div class="qbs-box-title"></div>').append($("<span></span>").text(name), this.status_mark(c)).appendTo($text);
		const $meta = $('<div class="qbs-box-meta"></div>').text([this.environment_word(c.environment), c.paused ? __("Paused") : c.sync].join(" · ")).appendTo($text);
		if (lost) $('<span class="qbs-meta-error"></span>').text(` · ${c.status === "Reconnect Needed" ? __("access expired") : __("not connected")}`).appendTo($meta);

		const $actions = $('<div class="qbs-box-actions"></div>').appendTo($head);
		// The cue of a closed card: what waits for the user, as an orange badge. It opens the card.
		const waiting = (c.issues || []).reduce((sum, i) => sum + i.count, 0);
		const $cue = waiting
			? frappe.ui
					.button({ icon: "triangle-alert", variant: "ghost", tooltip: waiting === 1 ? __("1 to review") : __("{0} to review", [waiting]) })
					.addClass("qbs-live-cue")
					.appendTo($actions)
			: null;
		if (lost) $actions.append(frappe.ui.button({ label: __("Reconnect"), variant: "solid", onclick: () => this.open_step(c.name, "connect") }));
		$actions.append(frappe.ui.button({ icon: "pencil", variant: "ghost", tooltip: __("Settings"), onclick: () => this.start_edit(c.name) }));
		const open = this.open_cards[c.name] ?? lost;
		const $toggle = frappe.ui
			.button({ icon: "chevron-down", variant: "ghost", tooltip: __("Details") })
			.addClass("qbs-live-toggle")
			.attr("aria-expanded", String(open))
			.appendTo($actions);
		const $details = this.live_details(c, lost).appendTo($card).toggleClass("hide", !open);
		const set_open = (next) => {
			this.open_cards[c.name] = next;
			$toggle.attr("aria-expanded", String(next));
			$details.toggleClass("hide", !next);
		};
		$toggle.on("click", () => set_open($toggle.attr("aria-expanded") !== "true"));
		if ($cue) $cue.on("click", () => set_open(true));
	}

	// The state of the connection, next to the name: a green check when QuickBooks gives access, a
	// red alert when it does not. The desk tooltip names it, and screen readers read the same word.
	status_mark(c) {
		const connected = c.status === "Connected";
		const label = connected ? __("Connected") : c.status === "Reconnect Needed" ? __("Access expired") : __("Not connected");
		const $mark = $('<span class="qbs-status-mark" tabindex="0" role="img"></span>')
			.toggleClass("is-lost", !connected)
			.attr("aria-label", label)
			.html(frappe.utils.icon(connected ? "circle-check" : "circle-alert", "sm"));
		frappe.ui.tooltip($mark, { text: label });
		return $mark;
	}

	// The environment as a word in the grey line: Sandbox or Production.
	environment_word(environment) {
		return environment === "Production" ? __("Production") : __("Sandbox");
	}

	live_details(c, lost) {
		const $details = $('<div class="qbs-live-details"></div>');
		const $review = $('<div class="qbs-live-review"></div>').appendTo($details);
		if (lost) {
			const since = c.last_poll ? frappe.datetime.str_to_user(c.last_poll, false, true) : null;
			$('<div class="qbs-live-error"></div>')
				.text(since ? __("QuickBooks access expired. Nothing synced since {0}. Reconnect to continue.", [since]) : __("QuickBooks access expired. Reconnect to continue."))
				.appendTo($review);
		}
		const issues = c.issues || [];
		if (issues.length) {
			const total = issues.reduce((sum, i) => sum + i.count, 0);
			$('<div class="qbs-live-label"></div>').text(__("{0} to review", [total])).appendTo($review);
			const $rows = $('<div class="qbs-issue-list"></div>').appendTo($review);
			issues.forEach((issue) => {
				const fix = this.issue_fix(c, issue);
				const $row = $('<div class="qbs-issue"></div>').appendTo($rows);
				$("<span></span>").text(issue.text).appendTo($row);
				$('<button type="button" class="qbs-link"></button>').text(fix.label).on("click", fix.onclick).appendTo($row);
			});
		} else if (!lost) {
			$('<div class="qbs-live-label"></div>').text(__("Nothing to review.")).appendTo($review);
		}
		const $stats = $('<dl class="qbs-live-stats"></dl>').appendTo($details);
		(c.stats || []).forEach((stat) => {
			const value = stat.type === "count" ? format_number(stat.value, null, 0) : stat.type === "date" ? frappe.datetime.str_to_user(stat.value, false, true) : stat.value;
			$("<div></div>").append($("<dt></dt>").text(stat.label), $("<dd></dd>").text(value)).appendTo($stats);
		});
		return $details;
	}

	// The action of one review row opens the page where its cause is fixed.
	issue_fix(c, issue) {
		const go = (route, options) => () => frappe.set_route(route, { connection: c.name, ...options });
		if (issue.action === "map") return { label: __("Map"), onclick: () => this.open_step(c.name, "taxes") };
		if (issue.action === "check") return { label: __("See check"), onclick: go("quickbooks-books-check") };
		if (issue.action === "failed") return { label: __("Open"), onclick: go("quickbooks-sync-monitor", { tab: "failed" }) };
		return { label: __("Review"), onclick: go("quickbooks-review", issue.category ? { category: issue.category } : {}) };
	}

	open_step(name, step) {
		this.connection = name;
		this.cur = step;
		return this.load(step);
	}

	// ------------------------------------------------------------ an unfinished setup

	setup_row($parent, c) {
		// The big steps of the rail of the flow (six), not its screens: "Step 2 of 6 · Connect".
		const steps = this.steps();
		const labels = (this.state && this.state.phases) || {};
		const phases = [...new Set(steps.map((s) => s.phase))];
		const next = steps.find((s) => s.key === c.next_key);
		const at = Math.max(0, phases.indexOf(next ? next.phase : phases[0]));
		const $row = $('<div class="qbs-setup-row"></div>').appendTo($parent);
		const $name = $('<div class="qbs-setup-name"></div>').appendTo($row);
		$('<div class="qbs-box-title"></div>')
			.append($("<span></span>").text(c.qbo_company || c.company || c.name))
			.appendTo($name);
		const started = __("started {0}", [frappe.datetime.prettyDate(c.started_on)]);
		$('<div class="qbs-box-meta"></div>').text([this.environment_word(c.environment), c.currency, started].filter(Boolean).join(" · ")).appendTo($name);

		// Where the setup is: one line, "Step 2 of 6 · Connect", over one thin desk progress bar.
		const $stage = $('<div class="qbs-setup-stage"></div>').appendTo($row);
		const $line = $('<div class="qbs-setup-stage-text"></div>').appendTo($stage);
		$("<span></span>").text(`${__("Step {0} of {1}", [at + 1, phases.length])} ·`).appendTo($line);
		$('<span class="qbs-setup-stage-name"></span>').text(labels[phases[at]] || "").appendTo($line);
		$stage.append(new frappe.ui.Progress({ value: Math.round((at / phases.length) * 100), size: "sm" }).$el);
		$row.append(frappe.ui.button({ label: __("Continue"), variant: "outline", onclick: () => this.open_company(c.name) }));
	}

	open_company(name) {
		this.connection = name;
		this.cur = null;
		return this.load();
	}
}

qbs_add_steps(QuickBooksSetupSummary);
