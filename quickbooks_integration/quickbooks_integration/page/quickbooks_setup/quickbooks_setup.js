// Connections: the company list, and the setup flow of one company (design "QuickBooks Migration v2",
// 4 Dec 2026). The flow asks one thing on each screen. Its 11 screens are in three groups:
// Connect (Welcome, Books, Intuit app, Sign in), Set up (Company, After the move, History, Taxes,
// Custom fields), and Move (Review, Move). The head shows six big steps, as on the TaxJar setup.
// Each screen has a question, one sentence, its body, and a footer: Back on the left, and one solid
// button on the right. Enter presses that button; no hint shows it. A screen that is not ready keeps its button
// clickable, and a press says what is missing in an orange toast. The functions that the design
// leaves out are under "More options" on the nearest screen.
//
// The URL holds the company and the screen (?connection=…&step=…), so a reload of the browser
// opens the same screen again. The company list has no screen in the URL.
//
// The screen list comes from the server (setup/step_list.py). The page has no copy of it.
//
// The page head is the desk breadcrumb bar: "Connections" on the list, and "Connections / <company>" in
// the flow, where the first crumb opens the list. On the list, "Add connection" is the primary action.

const SETUP_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_setup.quickbooks_setup";
const SETUP_EVENT = "qbo_setup_progress";
// The Intuit tab sends this when the sign-in ends (SIGNIN_CHANNEL in api/oauth.py).
const SIGNIN_CHANNEL = "quickbooks_signin";
const SUMMARY = "summary";
// The screens before the connection exists: they keep their answers on the page until the keys save.
const BEFORE_CONNECTION = ["start", "environment", "app"];

// The step renderers live in public/js/quickbooks_setup/ (hooks.py page_js), so each file
// stays small. Each file defines a class of methods and adds them here.
function qbs_add_steps(steps_class) {
	Object.getOwnPropertyNames(steps_class.prototype)
		.filter((name) => name !== "constructor")
		.forEach((name) => (QuickBooksSetup.prototype[name] = steps_class.prototype[name]));
}

frappe.pages["quickbooks-setup"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Connections"), single_column: true });
	wrapper.qbs = new QuickBooksSetup(page);
};

// The desk caches the page, so each arrival reads the state again.
frappe.pages["quickbooks-setup"].on_page_show = function (wrapper) {
	const options = frappe.route_options || {};
	if (options.connection) {
		wrapper.qbs.connection = options.connection;
		// The OAuth return names the Connect step. A reload names the step that was open.
		wrapper.qbs.cur = options.step || null;
		frappe.route_options = null;
	} else {
		wrapper.qbs.cur = null;
	}
	wrapper.qbs.arriving = true;
	wrapper.qbs.load();
};

class QuickBooksSetup {
	constructor(page) {
		this.page = page;
		this.state = null;
		this.connection = null;
		this.cur = null;
		this.save_step = null;
		this.build_shell();
		this.watch_progress();
		this.watch_signin();
	}

	build_shell() {
		this.$root = $(`
			<div class="qbs-wizard">
				<header class="qbs-head">
					<div class="qbs-phases"></div>
				</header>
				<h2 class="qbs-title"></h2>
				<p class="qbs-lede"></p>
				<div class="qbs-body"></div>
				<footer class="qbs-foot">
					<div class="qbs-back-mount"></div>
					<span class="qbs-grow"></span>
					<div class="qbs-next-mount"></div>
				</footer>
			</div>
		`).appendTo(this.page.body);
		this.$body = this.$root.find(".qbs-body");
		this.$phases = this.$root.find(".qbs-phases");
		// Enter presses the button of the screen, as in the design. Not in a text area, a select, a
		// button, a link, or a dialog: there Enter has its own meaning. The focus is often on the
		// page body, so the document listens, and only while the flow shows.
		$(document).on("keydown.qbs_setup", (e) => {
			if (e.key !== "Enter" || e.shiftKey || e.isComposing || this.cur === SUMMARY) return;
			if (!this.$root.is(":visible") || $(".modal:visible").length) return;
			if ($(e.target).is("textarea, select, button, a, [contenteditable]") || $(e.target).closest(".modal").length) return;
			e.preventDefault();
			this.on_next();
		});
		this.$root.find(".qbs-back-mount").append(
			// A step with two views (Accounts) takes Back to its first view first (on_back returns true).
			frappe.ui.button({ label: __("Back"), variant: "outline", css_class: "qbs-back", onclick: () => (this.on_back && this.on_back()) || this.go(this.index() - 1) })
		);
		this.$root.find(".qbs-next-mount").append(
			frappe.ui.button({ label: __("Continue"), variant: "solid", css_class: "qbs-next", onclick: () => this.on_next() })
		);
	}

	// The rail of the TaxJar setup: the desk progress bar in its intervals form, one segment for each
	// big step, with a caption under each. A big step holds one or more screens, and the rail moves
	// only when the flow enters the next big step. A caption opens the first screen of its big step
	// once that screen is reached.
	build_rail(steps) {
		const keys = steps.map((s) => `${s.phase}:${s.key}`).join(",");
		if (this.rail_keys === keys) return;
		this.rail_keys = keys;
		const labels = (this.state && this.state.phases) || {};
		const phases = [...new Set(steps.map((s) => s.phase))];
		this.$phases.empty();
		// The same component as the TaxJar setup: the desk progress bar at its default size.
		const progress = new frappe.ui.Progress({ intervals: true, interval_count: phases.length });
		$('<div class="qbs-rail"></div>').append(progress.$el).appendTo(this.$phases);
		const $captions = $('<ol class="qbs-rail-captions"></ol>').appendTo(this.$phases);
		const captions = phases.map((phase) => {
			const first = steps.find((s) => s.phase === phase).key;
			const $btn = $('<button type="button" class="qbs-rail-caption"></button>').text(labels[phase] || phase);
			$btn.on("click", () => this.go(this.step_keys().indexOf(first)));
			// A disabled button gets no pointer events, so the desk tooltip is on the list item.
			// paint_phases gives it text only while the step is locked: an empty tooltip shows nothing.
			const $li = $("<li></li>").append($btn).appendTo($captions);
			frappe.ui.tooltip($li, { text: __("Complete the earlier steps first.") });
			return { phase, first, $btn, tooltip: $li.data("es-tooltip") };
		});
		this.rail = { progress, captions };
		this.progress = true;
	}

	paint_phases(i) {
		const steps = this.steps();
		if (!this.rail || !steps[i]) return;
		const open = this.rail.captions.findIndex((c) => c.phase === steps[i].phase);
		this.rail.progress.set_value(((open + 1) / this.rail.captions.length) * 100);
		this.rail.captions.forEach((c, n) => {
			c.$btn.toggleClass("filled", n <= open).toggleClass("active", n === open);
			const locked = this.is_locked(this.step_keys().indexOf(c.first));
			c.$btn.prop("disabled", locked);
			c.tooltip.set_text(locked ? __("Complete the earlier steps first.") : "");
			if (n === open) c.$btn.attr("aria-current", "step");
			else c.$btn.removeAttr("aria-current");
		});
	}

	// Each job of a step sends this event when it moves on or ends. The open step reads again.
	watch_progress() {
		frappe.realtime.on(SETUP_EVENT, (data) => {
			if (!data || data.connection !== this.connection) return;
			const refresh = this[`refresh_${this.cur}`];
			// The jobs of the move send the step "migrate"; the Review screen shows their check too.
			const step = data.step === "migrate" && this.cur === "review" ? "review" : data.step;
			if (step === this.cur && refresh) refresh.call(this);
		});
	}

	// The sign-in runs in an Intuit tab. When it ends, that tab sends the connection here, and the
	// Connect step reads the result. Another open page of the desk ignores it.
	watch_signin() {
		if (!window.BroadcastChannel) return;
		new BroadcastChannel(SIGNIN_CHANNEL).onmessage = ({ data }) => {
			if (!data || data.connection !== this.connection || frappe.get_route()[0] !== "quickbooks-setup") return;
			this.cur = "connect";
			this.load("connect");
		};
	}

	// ------------------------------------------------------------ state

	call(method, args = {}) {
		return frappe.xcall(`${SETUP_METHOD}.${method}`, args);
	}

	steps() {
		return (this.state && this.state.steps) || [];
	}

	step_keys() {
		return this.steps().map((s) => s.key);
	}

	// keep_chrome: a save moves to the next step, so the bar and the footer stay in place while the
	// state loads. Only the body shows the skeleton.
	load(step, keep_chrome) {
		this.render_loading(keep_chrome);
		return this.call("get_setup_state", { connection: this.connection })
			.then((state) => {
				this.state = state;
				this.build_rail(state.steps);
				if (!state.connection) {
					this.connection = null;
					this.cur = BEFORE_CONNECTION.includes(this.cur) ? this.cur : "start";
					this.arriving = false;
					this.render();
					return;
				}
				this.connection = state.connection.name;
				// An arrival with no step named opens the summary when any company is set up.
				if (this.arriving && this.has_overview() && !step && !this.cur) {
					this.cur = SUMMARY;
				} else {
					const wanted = step || this.cur;
					this.cur = wanted === SUMMARY && this.has_overview() ? SUMMARY : wanted && !this.is_locked(this.step_keys().indexOf(wanted)) ? wanted : state.current_step;
				}
				this.arriving = false;
				this.render();
			})
			.catch(() => this.render_error());
	}

	// The summary lists the companies: it opens when one is set up, or when there are two or more.
	// A poll of one step reads the state without the cards (companies: 0).
	read_state() {
		return this.call("get_setup_state", { connection: this.connection, companies: 0 });
	}

	has_overview() {
		const state = this.state || {};
		return !!state.any_complete || (state.connections || []).length > 1;
	}

	doc() {
		return (this.state && this.state.connection) || {};
	}

	index() {
		return this.step_keys().indexOf(this.cur);
	}

	// The furthest step the user can open: the first step that is not complete. A finished setup
	// opens every step, so "Edit configuration" can reach each one.
	reached() {
		const keys = this.step_keys();
		if (!this.connection) return keys.indexOf("app");
		if (this.state.setup_complete) return keys.length - 1;
		const status = this.state.step_status || {};
		const first_open = keys.findIndex((key) => !status[key]);
		return first_open === -1 ? keys.length - 1 : first_open;
	}

	is_locked(i) {
		return i < 0 || i > this.reached();
	}

	go(i) {
		if (i < 0 || i >= this.steps().length || this.is_locked(i)) return;
		this.cur = this.step_keys()[i];
		this.render();
	}

	// Save the step, read the state again, then open the step that the save names.
	on_next() {
		if (this.gate_message) {
			// frappe.ui.toast writes the text, not HTML: a gate can name a QuickBooks record.
			frappe.ui.toast({ message: this.gate_message, type: "warning" });
			return;
		}
		if (this.busy || !this.save_step) return;
		this.busy = true;
		const $btn = this.$root.find(".qbs-next").attr("aria-busy", "true");
		Promise.resolve(this.save_step())
			.then((next) => next && this.load(next, true))
			// frappe.xcall shows the server message already. The catch keeps the console clean.
			.catch(() => {})
			.finally(() => {
				this.busy = false;
				$btn.removeAttr("aria-busy");
			});
	}

	// A step that is not ready: the button looks inactive, and a press says why.
	set_gate(message) {
		this.gate_message = message || null;
		this.$root.find(".qbs-next").toggleClass("qbs-next-gated", !!message);
	}

	set_next_label(label) {
		this.$root.find(".qbs-next .es-button__label").text(label);
	}

	// ------------------------------------------------------------ shell

	chrome(show) {
		this.$root.find(".qbs-head, .qbs-title, .qbs-lede, .qbs-foot").toggleClass("hide", !show);
	}

	// The skeleton keeps the place of what loads, so nothing moves when the step paints. A step
	// keeps its head, title and lede (as skeletons on the first load); the summary has no head.
	render_loading(keep_chrome) {
		this.$body.empty();
		const $sk = $('<div class="qbs-skeleton" aria-busy="true"></div>').appendTo(this.$body);
		const bar = (width, height) => frappe.ui.skeleton({ width, height });
		if (keep_chrome) {
			$sk.append(bar("100%", "72px"), bar("100%", "72px"));
			return;
		}
		this.$root.find(".qbs-foot").addClass("hide");
		if (!this.cur || this.cur === SUMMARY) {
			this.chrome(false);
			$sk.addClass("qbs-skeleton-summary").append(bar("45%", "32px"), bar("100%", "144px"));
			return;
		}
		this.$root.find(".qbs-head, .qbs-title, .qbs-lede").removeClass("hide");
		if (!this.progress) this.$phases.empty().append(bar("100%", "28px"));
		this.$root.find(".qbs-title").empty().append(bar("40%", "30px"));
		this.$root.find(".qbs-lede").empty().append(bar("60%", "20px"));
		$sk.append(bar("100%", "72px"), bar("100%", "72px"));
	}

	render_error() {
		// frappe.xcall shows the server message. The page offers a new try.
		this.chrome(false);
		this.$body.empty().append(
			frappe.ui.empty_state({
				icon: "circle-alert",
				title: __("The setup could not load"),
				description: __("Read the message, then try again."),
				actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.load() }],
			})
		);
	}

	show_summary() {
		this.cur = SUMMARY;
		return this.load(SUMMARY);
	}

	// "Add another company": a new connection starts at the first step.
	start_new() {
		this.connection = null;
		this.state = { ...(this.state || {}), connection: null, step_status: {}, setup_complete: false };
		this.cur = "start";
		this.render();
	}

	// "Settings" on a live company: open its screen "After the move", where the sync choice is.
	start_edit(name) {
		this.connection = name;
		this.cur = "sync";
		return this.load("sync");
	}

	// The page head: the breadcrumbs, and "Add connection" on the list only.
	set_head() {
		const list = this.cur === SUMMARY;
		const doc = this.doc();
		const root = { label: __("Connections") };
		if (list) {
			this.page.set_breadcrumbs([root]);
			// An empty list has its own "Add connection": one solid button on the screen.
			if ((this.state && this.state.companies || []).length) this.page.set_primary_action(__("Add connection"), () => this.start_new(), "plus");
			else this.page.clear_primary_action();
			return;
		}
		this.page.clear_primary_action();
		const name = doc.qbo_company_name || doc.company || (this.connection ? this.connection : __("New connection"));
		// The first crumb opens the list only when there is a list to open.
		this.page.set_breadcrumbs([this.has_overview() ? { ...root, onclick: () => this.show_summary() } : root, { label: name }]);
	}

	render() {
		this.set_head();
		this.$root.find(".qbs-hero").remove();
		if (this.cur === SUMMARY) {
			this.chrome(false);
			this.save_step = null;
			this.set_gate(null);
			this.$body.empty();
			this.remember_position();
			this.render_summary();
			return;
		}
		const i = Math.max(this.index(), 0);
		const step = this.steps()[i];
		this.cur = step.key;
		this.chrome(true);
		this.$root.find(".qbs-title").text(step.title);
		// A screen with no sentence under its question shows none, and keeps no empty space.
		this.$root.find(".qbs-lede").text(step.description || "").toggleClass("hide", !step.description);
		this.$root.find(".qbs-back").toggleClass("hide", i === 0);
		this.set_next_label(step.next_label);
		// The done screen of the move hides the button; every other screen shows it.
		this.$root.find(".qbs-next").removeClass("hide");
		this.paint_phases(i);
		this.remember_position();
		this.save_step = null;
		this.set_gate(null);
		// The parts that one step adds to the frame (Accounts, design of 20 Dec 2026).
		this.on_back = null;
		this.$root.find(".qbs-gate-text").remove();
		this.$root.find(".qbs-title").removeClass("qbs-title-row");
		clearTimeout(this.poll_timer);
		this.$body.empty();
		this[`render_${step.key}`]();
	}

	// The company and the step go into the URL, so a reload of the browser opens the same step.
	// replaceState adds no history entry, and the desk router does not react to it.
	remember_position() {
		const query = this.cur === SUMMARY || !this.connection ? "" : `?${new URLSearchParams({ connection: this.connection, step: this.cur })}`;
		const url = `${window.location.pathname}${query}`;
		if (url !== `${window.location.pathname}${window.location.search}`) window.history.replaceState(window.history.state, "", url);
	}

	// ------------------------------------------------------------ helpers

	// The card shell: a bordered box with an optional header. Minimal CSS: the
	// component explorer has no card with a header band (gap noted in the phase 11 report).
	card(title, $right, $parent) {
		const $card = $(`<div class="qbs-card">${title ? '<div class="qbs-card-h"><b></b><div class="qbs-card-h-right"></div></div>' : ""}<div class="qbs-card-b"></div></div>`).appendTo($parent || this.$body);
		if (title) $card.find(".qbs-card-h b").text(title);
		if ($right) $card.find(".qbs-card-h-right").append($right);
		return $card.find(".qbs-card-b");
	}

	// The setting row: the label and the description on the left, the control on the right. The
	// component explorer has no such row (gap noted in the phase 11 report).
	setting_row($parent, label, description, reqd, help) {
		const $row = $('<div class="qbs-setting"><div class="qbs-setting-text"><b></b><p></p></div><div class="qbs-setting-input"></div></div>').appendTo($parent);
		$row.find("b").text(label);
		if (reqd) $row.find("b").append(' <span class="qbs-reqd">*</span>');
		// The (i) icon of the wireframes: a tooltip with one more sentence.
		if (help) {
			const $info = $('<span class="qbs-info" tabindex="0"></span>').html(frappe.utils.icon("info", "xs")).appendTo($row.find("b"));
			frappe.ui.tooltip($info, { text: help });
		}
		if (description) $row.find("p").text(description);
		else $row.find("p").remove();
		return $row.find(".qbs-setting-input");
	}

	control(parent, df, value, only_input) {
		const control = frappe.ui.form.make_control({ df, parent: $("<div>").appendTo(parent), render_input: true, only_input: !!only_input });
		control.refresh();
		// An empty required field is not an error before the user types (UX round 2).
		control.$wrapper.removeClass("has-error");
		if (value !== undefined && value !== null && value !== "") control.set_value(value);
		return control;
	}

	toggle_buttons($parent, options, value, on_change) {
		return frappe.ui.tab_buttons({ options, value, on_change }).addClass("qbs-toggle").appendTo($parent).data("es-tab-buttons");
	}

	// A folded section: a ghost button whose chevron turns when the section opens.
	disclosure($parent, label) {
		const $section = $('<div class="qbs-more hide"></div>');
		const $toggle = frappe.ui.button({
			label,
			icon: "chevron-down",
			variant: "ghost",
			size: "sm",
			attrs: { "aria-expanded": "false" },
			onclick: () => {
				$section.toggleClass("hide");
				$toggle.attr("aria-expanded", String(!$section.hasClass("hide")));
			},
		});
		$('<div class="qbs-more-toggle"></div>').append($toggle).appendTo($parent);
		return $section.appendTo($parent);
	}

	// A choice that cannot change: the desk badge "Locked", with no icon, as every status badge of
	// the setup. The reason is in the desk tooltip, on hover and on focus. The word gets an
	// underline on hover.
	locked_mark($parent, reason) {
		const $badge = frappe.ui.badge({ label: __("Locked"), theme: "gray", variant: "ghost", css_class: "qbs-locked", attrs: { tabindex: "0", "aria-label": `${__("Locked")}. ${reason}` } });
		frappe.ui.tooltip($badge, { text: reason });
		return $('<div class="qbs-lock-note"></div>').append($badge).appendTo($parent);
	}

	note($parent, text) {
		return $(`<p class="qbs-fieldnote"></p>`).text(text).appendTo($parent);
	}

	error_alert($parent, title, description, retry) {
		const $alert = frappe.ui.alert({ title, description, theme: "red" }).appendTo($parent);
		if (retry) $('<div class="qbs-actions"></div>').append(frappe.ui.button({ label: __("Try again"), variant: "outline", onclick: retry })).appendTo($parent);
		return $alert;
	}

	// Read again after a short wait, as long as the same step stays open. The realtime event
	// usually comes first; the poll covers a lost event.
	poll(fn, ms = 4000) {
		clearTimeout(this.poll_timer);
		const step = this.cur;
		const connection = this.connection;
		this.poll_timer = setTimeout(() => {
			if (this.cur === step && this.connection === connection) fn.call(this);
		}, ms);
	}

}
