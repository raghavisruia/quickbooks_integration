// QuickBooks Setup: the step "Review Tax Templates" (design of 20 Dec 2026, OI-17 and OI-18).
// Loaded through page_js. The tax codes load by themselves when the step opens (a job on the
// server); skeletons show while they load. Then the step shows three figures, "Fetch Updates" next
// to the title, and two tabs: Review (the items that need a choice, as resolve cards)
// and Successfully Imported (each code by state, with its rate parts and template). The cards and
// the tax code cards are the parts of public/js/components/. The opening balance account and
// "More options" follow the second tab (not the Review tab). Continue waits until nothing is pending.

const TAXJAR_LABELS = {
	taxjar_keep_qbo_tax: __("Keep the QuickBooks tax on documents from QuickBooks"),
	taxjar_file_inbound: __("Send documents from QuickBooks to TaxJar for filing"),
};

class QuickBooksSetupMappingSteps {
	render_taxes() {
		const doc = this.doc();
		const loaded = !!doc.tax_codes_loaded_on;
		this.tax_changes = this.tax_changes_of === this.connection ? this.tax_changes || {} : {};
		this.tax_changes_of = this.connection;
		const review = this.state.tax_review;
		this.title_action(quickbooks_integration.parts.icon_action({ label: __("Fetch Updates"), icon: "refresh-cw", tooltip: __("Read the tax codes from QuickBooks again"), onclick: () => this.fetch_tax_updates() }), loaded && !!review);
		if (this.state.tax_failure && !this.tax_loading) {
			this.error_alert(this.$body, __("The tax codes did not load"), this.state.tax_failure, () => this.load_taxes(true));
			this.set_gate(__("Load the tax codes first."));
		} else if (this.tax_loading || this.state.job_running || (!loaded && this.tax_opened !== this.connection)) {
			// Skeletons while the job reads the tax codes. The step starts the load once.
			const $sk = $('<div class="qbt-skeleton"></div>').appendTo(this.$body);
			[1, 2, 3].forEach(() => $sk.append(frappe.ui.skeleton({ width: "100%", height: "72px" })));
			this.note(this.$body, __("ERPNext reads your tax codes from QuickBooks…"));
			this.set_gate(__("Wait until the tax codes load."));
			if (!loaded && !this.tax_loading && this.tax_opened !== this.connection) {
				this.tax_opened = this.connection;
				this.load_taxes(false);
			} else if (!this.tax_loading) {
				this.poll(() => this.refresh_taxes(), 4000);
			}
		} else if (!loaded) {
			this.$body.append(frappe.ui.empty_state({ icon: "percent", title: __("The Tax Codes Are Not Loaded"), description: __("ERPNext reads the tax codes of your QuickBooks company."), actions: [{ label: __("Load Tax Codes"), variant: "outline", onclick: () => this.load_taxes(true) }] }));
			this.set_gate(__("Load the tax codes first."));
		} else if (!review || !review.counts.codes) {
			this.$body.append(frappe.ui.empty_state({ icon: "percent", title: __("No Tax Codes"), description: __("QuickBooks has no tax codes for this company. There is nothing to match.") }));
		} else {
			this.render_tax_review(review);
			const pending = review.counts.pending;
			this.footer_note(pending ? __("Resolve the items to review first.") : "");
			this.set_gate(pending ? __("Resolve the items to review first.") : null);
		}

		// The opening balances post against one account: a setting row under the tabs. The Review tab
		// shows only the cards (owner, 21 Dec 2026): there the settings stay on the page, hidden, so
		// Continue still saves their values.
		const filters = { company: doc.company, is_group: 0 };
		const on_review = !!(review && review.counts.codes) && this.tax_tab !== "imported" && !this.tax_loading && loaded;
		const $settings = $('<div class="qbt-settings"></div>').toggleClass("hide", on_review).appendTo(this.$body);
		const $card = $('<div class="qbd-card qbt-opening"></div>').appendTo($settings);
		const $input = this.setting_row($card, __("Opening Balance Account"), __("The opening balances post against this account. Its balance is zero after the move."));
		const opening = this.control($input, { fieldtype: "Link", fieldname: "temporary_opening_account", options: "Account", get_query: () => ({ filters }) }, doc.temporary_opening_account || this.state.default_temporary_opening_account, true);
		const more = this.render_more_options($settings, doc);

		// No toast after the save: the step that opens is the confirmation.
		this.save_step = () =>
			this.call("save_taxes", { connection: this.connection, values: { temporary_opening_account: opening.get_value(), ...more() }, tax_maps: Object.values(this.tax_changes) }).then(() => "fields");
	}

	// An action on the right of the step title ("Fetch Updates"). The class qbs-hero makes the
	// shell remove it when the next step paints. The title gets a row once.
	title_action($action, show) {
		const $title = this.$root.find(".qbs-title");
		if (!$title.parent().hasClass("qbs-title-row")) $title.wrap('<div class="qbs-title-row"></div>');
		if (show) $('<div class="qbs-hero qbs-title-action"></div>').append($action).insertAfter($title);
	}

	set_lede(text) {
		this.$root.find(".qbs-lede").text(text).toggleClass("hide", !text);
	}

	// The reason the button waits, next to the button (removed by the shell on the next paint).
	footer_note(text) {
		if (text) $('<span class="qbs-hero qbt-gate"></span>').text(text).insertBefore(this.$root.find(".qbs-next-mount"));
	}

	fetch_tax_updates() {
		frappe.ui.toast({ message: __("ERPNext fetches the tax codes from QuickBooks again. Your choices stay.") });
		this.load_taxes(true);
	}

	// A choice or "Change" on an item: the server answers with the new view, and the step paints
	// again in place (same tab, same scroll).
	tax_item(method, args) {
		return this.call(method, { connection: this.connection, ...args }).then((review) => {
			this.state.tax_review = review;
			this.repaint_taxes();
			return null;
		});
	}

	repaint_taxes() {
		const y = window.scrollY;
		this.render();
		window.scrollTo(0, y);
	}

	// "More options": the other defaults stay folded until the user opens them. The component
	// explorer has no disclosure; the shell's disclosure() opens the section (gap noted in the phase 11 report).
	render_more_options($parent, doc) {
		const $more = this.disclosure($parent, __("More options"));
		const filters = { company: doc.company, is_group: 0 };
		const $grid = $('<div class="qbs-grid"></div>').appendTo($more);
		const controls = {
			default_warehouse: this.control($grid, { fieldtype: "Link", label: __("Warehouse"), fieldname: "default_warehouse", options: "Warehouse", get_query: () => ({ filters }) }, doc.default_warehouse),
			default_customer_group: this.control($grid, { fieldtype: "Link", label: __("Customer group"), fieldname: "default_customer_group", options: "Customer Group" }, doc.default_customer_group),
			default_supplier_group: this.control($grid, { fieldtype: "Link", label: __("Supplier group"), fieldname: "default_supplier_group", options: "Supplier Group" }, doc.default_supplier_group),
			default_item_group: this.control($grid, { fieldtype: "Link", label: __("Item group"), fieldname: "default_item_group", options: "Item Group" }, doc.default_item_group),
			class_target: this.control($grid, { fieldtype: "Select", label: __("QuickBooks classes become"), fieldname: "class_target", options: "Cost Center\nAccounting Dimension\nProject" }, doc.class_target),
			location_target: this.control($grid, { fieldtype: "Select", label: __("QuickBooks locations become"), fieldname: "location_target", options: "Accounting Dimension\nCost Center\nProject" }, doc.location_target),
			stock_value_tolerance: this.control($grid, { fieldtype: "Currency", label: __("Stock value tolerance"), fieldname: "stock_value_tolerance", description: __("The largest stock value difference that is allowed when ERPNext checks the books.") }, doc.stock_value_tolerance),
		};
		// The TaxJar options, only where TaxJar is installed (the server sends them then).
		const taxjar = this.state.taxjar || {};
		if (Object.keys(taxjar).length) {
			const $checks = $('<div class="qbs-checks"></div>').appendTo($more);
			Object.entries(taxjar).forEach(([field, value]) => {
				controls[field] = this.control($checks, { fieldtype: "Check", fieldname: field, label: TAXJAR_LABELS[field] || field }, value);
			});
		}
		return () => Object.fromEntries(Object.entries(controls).map(([k, c]) => [k, c.get_value()]));
	}

	// The load runs as a job. Its event, or the poll, opens the step again.
	load_taxes(force) {
		if (this.tax_loading) return;
		this.tax_loading = true;
		return this.call(force ? "load_tax_codes" : "open_taxes", { connection: this.connection })
			.then(() => this.poll(() => this.refresh_taxes(), 4000))
			.catch(() => {
				this.tax_loading = false;
				if (this.cur === "taxes") this.load("taxes");
			});
	}

	refresh_taxes() {
		return this.read_state()
			.then((state) => {
				if (this.cur !== "taxes") return;
				if (state.job_running) {
					this.poll(() => this.refresh_taxes(), 4000);
					return;
				}
				this.tax_loading = false;
				this.state = { ...state, companies: this.state.companies };
				this.render();
			})
			.catch(() => {
				// A failed read must not leave the skeleton on the screen.
				this.tax_loading = false;
				if (this.cur === "taxes") this.render_error();
			});
	}
}

qbs_add_steps(QuickBooksSetupMappingSteps);
