// QuickBooks Setup: the steps Readiness and Mapping. Loaded through page_js.

class QuickBooksSetupMappingSteps {
	// ------------------------------------------------------------ 4 readiness

	render_readiness() {
		const doc = this.doc();
		const items = this.state.readiness || [];
		const run = () => this.call("run_readiness", { connection: this.connection }).then(() => this.poll_readiness()).catch(() => {});
		const $run = items.length ? frappe.ui.button({ label: __("Run again"), variant: "outline", onclick: run }) : null;
		const $list = this.card(__("Readiness items"), $run).addClass("qbs-readiness");
		if (this.readiness_running) {
			$list.append(frappe.ui.skeleton({ width: "100%", height: "56px" }), frappe.ui.skeleton({ width: "100%", height: "56px" }));
			this.note($list, __("The check reads every list in QuickBooks in the background. The items show here when it ends."));
			this.set_gate(__("Wait for the readiness check to end."));
		} else if (!items.length) {
			$list.append(frappe.ui.empty_state({ icon: "clipboard-check", title: __("No readiness check yet"), description: __("The check reads the QuickBooks lists and finds what needs attention."), actions: [{ label: __("Run readiness check"), variant: "solid", onclick: run }] }));
			this.set_gate(__("Run the readiness check first."));
		}
		items.forEach((it) => $list.append(frappe.ui.alert({ title: it.title, description: it.detail, theme: SEVERITY_THEME[it.severity] || "blue" })));

		const $settings = this.card(null);
		const $row = $('<div class="qbs-row"></div>').appendTo($settings);
		$row.append(`<div><label class="control-label">${__("Stock value tolerance")}</label><p class="qbs-fieldnote">${__("The largest stock value difference that the reconciliation accepts.")}</p></div>`);
		const tolerance = this.control($('<div class="qbs-row-input"></div>').appendTo($row), { fieldtype: "Currency", fieldname: "stock_value_tolerance" }, doc.stock_value_tolerance);
		this.save_step = () =>
			this.call("accept_readiness", { connection: this.connection, stock_value_tolerance: tolerance.get_value() }).then(() => "mapping");
	}

	// The check runs as a background job. Read the state until the job stores its report.
	poll_readiness(tries = 0) {
		this.readiness_running = true;
		if (tries === 0) {
			// The server cleared the report and the acceptance. Show the same here.
			this.state.readiness = [];
			this.state.step_status = { ...this.state.step_status, readiness: false };
			this.render();
		}
		const connection = this.connection;
		return this.call("get_setup_state", { connection })
			.then((state) => {
				const done = (state.readiness || []).length > 0;
				const waiting = this.cur === "readiness" && this.connection === connection;
				if (!done && waiting && tries < 150) {
					return new Promise((resolve) => setTimeout(resolve, 2000)).then(() => this.poll_readiness(tries + 1));
				}
				this.readiness_running = false;
				if (!waiting) return;
				this.state = state;
				if (!done) frappe.ui.toast({ message: __("The readiness check takes longer than usual. Open this step again later."), type: "warning" });
				this.render();
			})
			.catch(() => {
				// A failed poll must not leave the step in the running state.
				this.readiness_running = false;
				if (this.cur === "readiness") this.render();
			});
	}

	poll_tax_codes(tries = 0) {
		return this.call("get_setup_state", { connection: this.connection }).then((state) => {
			if (state.job_running && tries < 300) {
				return new Promise((resolve) => setTimeout(resolve, 2000)).then(() => this.poll_tax_codes(tries + 1));
			}
			this.tax_loading = false;
			if (this.cur !== "mapping") return;
			this.state = state;
			this.render();
			if (state.tax_failure) frappe.msgprint({ title: __("Tax Codes Not Loaded"), message: frappe.utils.escape_html(state.tax_failure), indicator: "red" });
		});
	}

	// ------------------------------------------------------------ 5 mapping

	render_mapping() {
		const doc = this.doc();
		const filters = { company: doc.company };
		const $defaults = this.card(__("Defaults")).addClass("qbs-grid");
		const controls = {
			temporary_opening_account: this.control($defaults, {
				fieldtype: "Link",
				label: __("Temporary opening account"),
				fieldname: "temporary_opening_account",
				options: "Account",
				reqd: 1,
				description: __("The opening entries post against this account, and its balance is zero after the migration. The default is the Temporary account of the company."),
				get_query: () => ({ filters: { ...filters, is_group: 0 } }),
			}, doc.temporary_opening_account || this.state.default_temporary_opening_account),
			default_warehouse: this.control($defaults, { fieldtype: "Link", label: __("Default warehouse"), fieldname: "default_warehouse", options: "Warehouse", get_query: () => ({ filters: { ...filters, is_group: 0 } }) }, doc.default_warehouse),
			class_target: this.control($defaults, { fieldtype: "Select", label: __("Class maps to"), fieldname: "class_target", options: "Cost Center\nAccounting Dimension\nProject" }, doc.class_target),
			location_target: this.control($defaults, { fieldtype: "Select", label: __("Location maps to"), fieldname: "location_target", options: "Accounting Dimension\nCost Center\nProject" }, doc.location_target),
			default_item_group: this.control($defaults, { fieldtype: "Link", label: __("Default item group"), fieldname: "default_item_group", options: "Item Group" }, doc.default_item_group),
			default_customer_group: this.control($defaults, { fieldtype: "Link", label: __("Default customer group"), fieldname: "default_customer_group", options: "Customer Group" }, doc.default_customer_group),
			default_supplier_group: this.control($defaults, { fieldtype: "Link", label: __("Default supplier group"), fieldname: "default_supplier_group", options: "Supplier Group" }, doc.default_supplier_group),
		};
		controls.temporary_opening_account.$wrapper.parent().addClass("qbs-span");
		const tax_controls = this.render_tax_codes(filters);
		const values = () => Object.fromEntries(Object.entries(controls).map(([k, c]) => [k, c.get_value()]));
		const tax_maps = () => tax_controls.map((t) => ({ name: t.name, sales_template: t.sales.get_value(), purchase_template: t.purchase.get_value(), status: t.ignore.get_value() ? "Ignored" : undefined }));
		this.save_step = () =>
			this.call("save_mapping", { connection: this.connection, values: values(), tax_maps: tax_maps() }).then(() => {
				frappe.ui.toast({ message: __("Mapping saved") });
				// load() stays on Mapping while a tax code still needs mapping.
				return "migrate";
			});
	}

	render_tax_codes(filters) {
		const rows = this.state.tax_maps || [];
		// One load at a time: two at once would race on the unique index of the tax code.
		const load = () => {
			if (this.tax_loading) return;
			// The load runs as a job. The step waits for it, and a late answer does not pull the
			// user back from a later step.
			this.tax_loading = true;
			this.set_gate(__("The tax codes are loading, so wait for the load to end."));
			return this.call("load_tax_codes", { connection: this.connection })
				.then(() => this.poll_tax_codes())
				.catch(() => {
					this.tax_loading = false;
					if (this.cur === "mapping") this.set_gate(null);
				});
		};


		const loaded = !!this.doc().tax_codes_loaded_on;
		const $reload = loaded ? frappe.ui.button({ label: __("Reload tax codes"), variant: "outline", onclick: load }) : null;
		const $taxes = this.card(__("Tax codes"), $reload).addClass("qbs-taxes");
		if (!loaded) {
			$taxes.append(frappe.ui.empty_state({ icon: "percent", title: __("No tax codes loaded"), description: __("Each QuickBooks tax code needs a sales and a purchase template, or Ignore."), actions: [{ label: __("Load tax codes from QuickBooks"), variant: "solid", onclick: load }] }));
		} else if (!rows.length) {
			this.note($taxes, __("QuickBooks has no tax codes for this company, so there is nothing to map."));
		}
		return rows.map((row) => {
			const $r = $('<div class="qbs-tax-row"></div>').appendTo($taxes);
			const $name = $(`<div class="qbs-tax-name"><b>${frappe.utils.escape_html(row.qbo_tax_code_name || row.qbo_tax_code_id)}</b> <span class="text-muted">${flt(row.rate_percent)}%</span></div>`).appendTo($r);
			$name.append(frappe.ui.badge({ label: __(row.status), theme: { Mapped: "green", Ignored: "gray" }[row.status] || "orange" }));
			return {
				name: row.name,
				sales: this.control($r, { fieldtype: "Link", label: __("Sales template"), fieldname: `sales_${row.name}`, options: "Sales Taxes and Charges Template", get_query: () => ({ filters }) }, row.sales_template),
				purchase: this.control($r, { fieldtype: "Link", label: __("Purchase template"), fieldname: `purchase_${row.name}`, options: "Purchase Taxes and Charges Template", get_query: () => ({ filters }) }, row.purchase_template),
				ignore: this.control($r, { fieldtype: "Check", label: __("Ignore"), fieldname: `ignore_${row.name}` }, row.status === "Ignored" ? 1 : 0),
			};
		});
	}
}

qbs_add_steps(QuickBooksSetupMappingSteps);
