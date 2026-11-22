// QuickBooks Setup: the guided setup in six steps and a summary (SPEC Phase 11, wireframes W0 to W7).
//
// One panel shows one step. The head is the Espresso progress bar (intervals form, one segment for each step) with
// a row of step captions under it. A caption opens its step when the step is reached. Each step
// has a title, one sentence, a body of cards, and a footer: Back on the left and one solid button
// on the right. A step that is not ready keeps its button clickable, and a click says what is
// missing in an orange toast. A finished setup opens on the summary, with no bar and no footer.
//
// The step list comes from the server (setup/step_list.py). The page has no copy of it.
//
// More than one QuickBooks company: the summary shows one card for each company,
// each with its own Edit action, and "Add another company" starts a new setup. The page head has
// no record selector.

const SETUP_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_setup.quickbooks_setup";
const SETUP_EVENT = "qbo_setup_progress";
const SUMMARY = "summary";

// The step renderers live in public/js/quickbooks_setup/ (hooks.py page_js), so each file
// stays small. Each file defines a class of methods and adds them here.
function qbs_add_steps(steps_class) {
	Object.getOwnPropertyNames(steps_class.prototype)
		.filter((name) => name !== "constructor")
		.forEach((name) => (QuickBooksSetup.prototype[name] = steps_class.prototype[name]));
}

frappe.pages["quickbooks-setup"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("QuickBooks Setup"), single_column: true });
	wrapper.qbs = new QuickBooksSetup(page);
};

// The desk caches the page, so each arrival reads the state again.
frappe.pages["quickbooks-setup"].on_page_show = function (wrapper) {
	const options = frappe.route_options || {};
	if (options.connection) {
		wrapper.qbs.connection = options.connection;
		// The OAuth return names the Connect step.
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
	}

	build_shell() {
		this.$root = $(`
			<div class="qbs-wizard">
				<header class="qbs-head">
					<div class="qbs-crumb"><span class="qbs-crumb-name"></span></div>
					<div class="qbs-rail"></div>
					<ol class="qbs-steps"></ol>
				</header>
				<h2 class="qbs-title"></h2>
				<p class="qbs-lede"></p>
				<div class="qbs-body"></div>
				<footer class="qbs-foot">
					<div class="qbs-back-mount"></div>
					<span class="qbs-grow"></span>
					<span class="qbs-gate-hint"></span>
					<div class="qbs-next-mount"></div>
				</footer>
			</div>
		`).appendTo(this.page.body);
		this.$body = this.$root.find(".qbs-body");
		this.$steps = this.$root.find(".qbs-steps");
		// With more than one company, the steps of one company link back to the list of companies.
		this.$root.find(".qbs-crumb").prepend(
			frappe.ui.button({ label: __("All companies"), icon: "arrow-left", variant: "ghost", size: "sm", onclick: () => this.show_summary() })
		);
		this.$root.find(".qbs-back-mount").append(
			frappe.ui.button({ label: __("Back"), variant: "outline", css_class: "qbs-back", onclick: () => this.go(this.index() - 1) })
		);
		this.$root.find(".qbs-next-mount").append(
			frappe.ui.button({ label: __("Continue"), variant: "solid", css_class: "qbs-next", onclick: () => this.on_next() })
		);
	}

	// The bar and the captions come from the step list of the server, so they are built after the
	// first read, and again only when the list changes.
	build_rail(steps) {
		const keys = steps.map((s) => s.key).join(",");
		if (this.rail_keys === keys) return;
		this.rail_keys = keys;
		this.progress = new frappe.ui.Progress({ intervals: true, interval_count: steps.length });
		this.$root.find(".qbs-rail").empty().append(this.progress.$el);
		this.$steps.html(
			steps.map((s, i) => `<li><button type="button" class="qbs-step-btn" data-i="${i}">${frappe.utils.escape_html(s.label)}</button></li>`).join("")
		);
		this.$steps.find(".qbs-step-btn").on("click", (e) => this.go(+$(e.currentTarget).data("i")));
	}

	// Each job of a step sends this event when it moves on or ends. The open step reads again.
	watch_progress() {
		frappe.realtime.on(SETUP_EVENT, (data) => {
			if (!data || data.connection !== this.connection) return;
			const refresh = this[`refresh_${this.cur}`];
			if (data.step === this.cur && refresh) refresh.call(this);
		});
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

	load(step) {
		this.render_loading();
		return this.call("get_setup_state", { connection: this.connection })
			.then((state) => {
				this.state = state;
				this.build_rail(state.steps);
				if (!state.connection) {
					this.connection = null;
					this.cur = this.cur === "connect" ? "connect" : "start";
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
		if (!this.connection) return 1;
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
			frappe.show_alert({ message: this.gate_message, indicator: "orange" });
			return;
		}
		if (this.busy || !this.save_step) return;
		this.busy = true;
		const $btn = this.$root.find(".qbs-next").attr("aria-busy", "true");
		Promise.resolve(this.save_step())
			.then((next) => next && this.load(next))
			// frappe.xcall shows the server message already. The catch keeps the console clean.
			.catch(() => {})
			.finally(() => {
				this.busy = false;
				$btn.removeAttr("aria-busy");
			});
	}

	// A step that is not ready says why next to its button, not only after a click (final UX pass).
	set_gate(message) {
		this.gate_message = message || null;
		this.$root.find(".qbs-next").toggleClass("qbs-next-gated", !!message);
		this.$root.find(".qbs-gate-hint").text(message || "");
	}

	set_next_label(label) {
		this.$root.find(".qbs-next .es-button__label").text(label);
	}

	// ------------------------------------------------------------ shell

	chrome(show) {
		this.$root.find(".qbs-head, .qbs-title, .qbs-lede, .qbs-foot").toggleClass("hide", !show);
	}

	render_loading() {
		this.chrome(false);
		this.$body.empty();
		const $sk = $('<div class="qbs-skeleton" aria-busy="true"></div>').appendTo(this.$body);
		[["45%", "14px"], ["100%", "72px"], ["100%", "72px"]].forEach(([width, height]) => $sk.append(frappe.ui.skeleton({ width, height })));
	}

	render_error() {
		// frappe.xcall shows the server message. The page offers a new try.
		this.chrome(false);
		this.$body.empty().append(
			frappe.ui.empty_state({
				icon: "circle-alert",
				title: __("The setup could not load"),
				description: __("Something went wrong. Try again."),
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

	// "Edit" on a company card: walk that company's steps from Connect.
	start_edit(name) {
		this.connection = name;
		this.cur = "connect";
		return this.load("connect");
	}

	render() {
		if (this.cur === SUMMARY) {
			this.chrome(false);
			this.save_step = null;
			this.set_gate(null);
			this.$body.empty();
			this.render_summary();
			return;
		}
		const i = Math.max(this.index(), 0);
		const step = this.steps()[i];
		this.cur = step.key;
		this.chrome(true);
		this.$root.find(".qbs-title").text(step.title);
		this.$root.find(".qbs-lede").text(step.description);
		this.$root.find(".qbs-back").toggleClass("hide", i === 0);
		this.$root.find(".qbs-crumb").toggleClass("hide", !this.has_overview());
		// With more than one company, the steps say which company they set up.
		const doc = this.doc();
		this.$root.find(".qbs-crumb-name").text(doc.qbo_company_name || doc.company || (this.connection ? this.connection : __("New company")));
		this.set_next_label(step.next_label);
		this.progress.set_value(((i + 1) / this.steps().length) * 100);
		this.$steps.find(".qbs-step-btn").each((n, el) => {
			$(el)
				.toggleClass("filled", n <= i)
				.toggleClass("active", n === i)
				.prop("disabled", this.is_locked(n))
				.attr("title", this.is_locked(n) ? __("Complete the earlier steps first.") : null);
		});
		this.save_step = null;
		this.set_gate(null);
		clearTimeout(this.poll_timer);
		this.$body.empty();
		this[`render_${step.key}`]();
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
		return frappe.ui.tab_buttons({ options, value, on_change }).appendTo($parent).data("es-tab-buttons");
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
