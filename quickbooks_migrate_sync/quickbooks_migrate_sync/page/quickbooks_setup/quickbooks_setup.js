// QuickBooks Setup: the guided wizard (SPEC section 8).
//
// The layout follows the TaxJar Integration setup page. One panel shows one step.
// The panel head has the Espresso progress bar (intervals form, one segment for each
// step) and a row of step captions under it. A caption opens its step when the step
// is reached. Each step has a title, a body of cards, and a footer with Back and
// "Save & continue". "Save & continue" saves the step through its own method, reads
// the state again, and opens the next step. A step that is not ready stays a real
// button that tells the user what to do, not a native disabled button.

const SETUP_METHOD = "quickbooks_migrate_sync.quickbooks_migrate_sync.page.quickbooks_setup.quickbooks_setup";

const STEPS = [
	{ key: "connect", label: __("Connect"), title: __("Connect your QuickBooks company") },
	{ key: "company", label: __("Company"), title: __("Set up the ERPNext company") },
	{ key: "dates", label: __("Dates and Mode"), title: __("Choose the dates and the mode") },
	{ key: "readiness", label: __("Readiness"), title: __("Check what needs attention") },
	{ key: "mapping", label: __("Mapping"), title: __("Map the defaults and the taxes") },
	{ key: "migrate", label: __("Migrate"), title: __("Migrate the QuickBooks data"), next_label: __("Migrate masters") },
	{ key: "reconcile", label: __("Reconcile"), title: __("Reconcile the two ledgers"), next_label: __("Run reconciliation") },
	{ key: "sync_mode", label: __("Sync Mode"), title: __("Sync Mode") },
	{ key: "final", label: __("Final Move"), title: __("Move to ERPNext"), next_label: __("Enable selected") },
];
const STEP_KEYS = STEPS.map((s) => s.key);
const SEVERITY_THEME = { action: "red", warning: "yellow", info: "blue" };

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
		// The OAuth callback names the Connect step after a failed attempt.
		wrapper.qbs.cur = STEP_KEYS.includes(options.step) ? options.step : null;
		frappe.route_options = null;
	}
	wrapper.qbs.load();
};

class QuickBooksSetup {
	constructor(page) {
		this.page = page;
		this.state = null;
		this.connection = null;
		this.cur = null;
		this.save_step = null;
		this.add_page_controls();
		this.build_shell();
	}

	add_page_controls() {
		this.selector = this.page.add_field({
			fieldtype: "Link",
			fieldname: "connection",
			label: __("Connection"),
			options: "QuickBooks Connection",
			change: () => {
				const value = this.selector.get_value();
				if (value && value !== this.connection) {
					this.connection = value;
					this.cur = null;
					this.load();
				}
			},
		});
		this.page.add_inner_button(__("Open connection form"), () => this.open_form());
	}

	build_shell() {
		this.$root = $(`
			<div class="qbs-wizard">
				<header class="qbs-head">
					<div class="qbs-rail"></div>
					<ol class="qbs-steps"></ol>
				</header>
				<h2 class="qbs-title"></h2>
				<div class="qbs-body"></div>
				<footer class="qbs-foot">
					<div class="qbs-back-mount"></div>
					<span class="qbs-grow"></span>
					<div class="qbs-next-mount"></div>
				</footer>
			</div>
		`).appendTo(this.page.body);
		this.$body = this.$root.find(".qbs-body");
		this.$steps = this.$root.find(".qbs-steps");
		this.progress = new frappe.ui.Progress({ intervals: true, interval_count: STEPS.length, size: "md" });
		this.$root.find(".qbs-rail").append(this.progress.$el);
		this.$steps.html(
			STEPS.map((s, i) => `<li><button type="button" class="qbs-step-btn" data-i="${i}">${frappe.utils.escape_html(s.label)}</button></li>`).join("")
		);
		this.$steps.find(".qbs-step-btn").on("click", (e) => this.go(+$(e.currentTarget).data("i")));
		this.$root.find(".qbs-back-mount").append(
			frappe.ui.button({ label: __("Back"), variant: "outline", css_class: "qbs-back", onclick: () => this.go(this.index() - 1) })
		);
		this.$root.find(".qbs-next-mount").append(
			frappe.ui.button({ label: __("Save & continue"), variant: "solid", css_class: "qbs-next", onclick: () => this.on_next() })
		);
	}

	// ------------------------------------------------------------ state

	call(method, args = {}) {
		return frappe.xcall(`${SETUP_METHOD}.${method}`, args);
	}

	load(step) {
		this.readiness_running = false;
		this.render_loading();
		return this.call("get_setup_state", { connection: this.connection }).then((state) => {
			this.state = state;
			if (!state.connection) {
				this.render_empty();
				return;
			}
			this.connection = state.connection.name;
			if (this.selector.get_value() !== this.connection) this.selector.set_value(this.connection);
			// A step that is no longer open (a disconnect, a new company) is not a place to stay.
			const wanted = step || this.cur;
			this.cur = wanted && !this.is_locked(STEP_KEYS.indexOf(wanted)) ? wanted : this.landing_step(state);
			this.render();
		}).catch(() => this.render_error());
	}

	// A step that a later version builds is not a place to land. Open the last open step.
	landing_step(state) {
		const locked = state.locked_steps || [];
		if (!locked.includes(state.current_step)) return state.current_step;
		return STEP_KEYS.filter((key) => !locked.includes(key)).pop();
	}

	doc() {
		return (this.state && this.state.connection) || {};
	}

	index() {
		return STEP_KEYS.indexOf(this.cur);
	}

	// The furthest step the user can open: the first step that is not complete.
	reached() {
		const status = (this.state && this.state.step_status) || {};
		if (!this.connection) return 0;
		const first_open = STEP_KEYS.findIndex((key) => !status[key]);
		return first_open === -1 ? STEPS.length - 1 : first_open;
	}

	is_locked(i) {
		const locked = (this.state && this.state.locked_steps) || [];
		return locked.includes(STEP_KEYS[i]) || i > this.reached();
	}

	go(i) {
		if (i < 0 || i >= STEPS.length || this.is_locked(i)) return;
		this.cur = STEP_KEYS[i];
		this.render();
	}

	// Save the step, read the state again, then open the next step.
	on_next() {
		if (this.gate_message) {
			frappe.ui.toast({ message: this.gate_message, type: "warning" });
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

	set_gate(message) {
		this.gate_message = message || null;
		this.$root.find(".qbs-next").toggleClass("qbs-next-gated", !!message);
	}

	// ------------------------------------------------------------ shell

	render_loading() {
		this.$root.find(".qbs-head, .qbs-title, .qbs-foot").addClass("hide");
		this.$body.empty();
		const $sk = $('<div class="qbs-skeleton" aria-busy="true"></div>').appendTo(this.$body);
		[["45%", "14px"], ["100%", "72px"], ["100%", "72px"]].forEach(([width, height]) => $sk.append(frappe.ui.skeleton({ width, height })));
	}

	render_empty() {
		this.$root.find(".qbs-head, .qbs-title, .qbs-foot").addClass("hide");
		this.$body.empty().append(
			frappe.ui.empty_state({
				icon: "plug",
				title: __("No QuickBooks connection yet"),
				description: __("Start with the keys of your Intuit app. The setup guides you to the first sync."),
				actions: [{ label: __("Start setup"), variant: "solid", icon: "plus", onclick: () => this.start_new() }],
			})
		);
	}

	render_error() {
		// frappe.xcall shows the server message. The page offers a new try, not a new connection.
		this.$root.find(".qbs-head, .qbs-title, .qbs-foot").addClass("hide");
		this.$body.empty().append(
			frappe.ui.empty_state({
				icon: "alert-circle",
				title: __("The setup could not load"),
				description: __("Check the message, then try again."),
				actions: [{ label: __("Try again"), variant: "solid", onclick: () => this.load() }],
			})
		);
	}

	start_new() {
		this.connection = null;
		this.state = { connection: null, step_status: {}, locked_steps: [] };
		this.cur = "connect";
		this.render();
	}

	render() {
		const i = this.index();
		const step = STEPS[i];
		const locked = ((this.state && this.state.locked_steps) || []).includes(step.key);
		this.$root.find(".qbs-head, .qbs-title, .qbs-foot").removeClass("hide");
		this.$root.find(".qbs-title").text(step.title);
		this.$root.find(".qbs-back").toggleClass("hide", i === 0);
		this.$root.find(".qbs-next").toggleClass("hide", locked);
		this.$root.find(".qbs-next .es-button__label").text(step.next_label || __("Save & continue"));
		this.progress.set_value(((i + 1) / STEPS.length) * 100);
		this.$steps.find(".qbs-step-btn").each((n, el) => {
			const later = ((this.state && this.state.locked_steps) || []).includes(STEP_KEYS[n]);
			$(el)
				.toggleClass("filled", n <= i)
				.toggleClass("active", n === i)
				.prop("disabled", this.is_locked(n))
				.attr("title", later ? __("This step comes with a later version of the setup.") : this.is_locked(n) ? __("Complete the earlier steps first.") : null);
		});
		this.save_step = null;
		this.set_gate(null);
		this.$body.empty();
		this[`render_${step.key}`] ? this[`render_${step.key}`]() : this.render_locked();
	}

	// ------------------------------------------------------------ helpers

	card(title, $right) {
		const $card = $(`<div class="qbs-card">${title ? `<div class="qbs-card-h"><b>${frappe.utils.escape_html(title)}</b><div class="qbs-card-h-right"></div></div>` : ""}<div class="qbs-card-b"></div></div>`).appendTo(this.$body);
		if ($right) $card.find(".qbs-card-h-right").append($right);
		return $card.find(".qbs-card-b");
	}

	control(parent, df, value) {
		const control = frappe.ui.form.make_control({ df, parent: $("<div>").appendTo(parent), render_input: true });
		control.refresh();
		if (value !== undefined && value !== null && value !== "") control.set_value(value);
		return control;
	}

	note($parent, text) {
		return $(`<p class="qbs-fieldnote"></p>`).text(text).appendTo($parent);
	}

	open_form() {
		if (this.connection) frappe.set_route("Form", "QuickBooks Connection", this.connection);
		else frappe.set_route("List", "QuickBooks Connection");
	}

	// ------------------------------------------------------------ later steps

	render_locked() {
		this.$body.append(
			frappe.ui.empty_state({
				icon: "lock",
				title: __("This step comes with a later version of the setup"),
				description: __("Complete the steps up to Mapping. Each complete step shows a filled segment."),
			})
		);
	}
}
