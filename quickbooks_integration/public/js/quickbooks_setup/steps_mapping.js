// QuickBooks Setup: the step "Map taxes" (wireframe W4). Loaded through page_js.
// The tax codes load by themselves when the step opens (a job on the server). Skeleton rows
// show while they load. Each code gets a template, or "Do not map".

const DO_NOT_MAP = "__do_not_map__";
const TAX_STATUS = {
	Mapped: { label: __("Mapped"), theme: "green" },
	Ignored: { label: __("Not mapped"), theme: "gray" },
	"Needs Mapping": { label: __("To map"), theme: "orange" },
};

class QuickBooksSetupMappingSteps {
	render_taxes() {
		const doc = this.doc();
		const loaded = !!doc.tax_codes_loaded_on;
		const $codes = this.card(doc.company || __("Tax codes"), loaded ? frappe.ui.button({ label: __("Load again"), icon: "refresh-cw", variant: "ghost", size: "sm", onclick: () => this.load_taxes(true) }) : null);
		let tax_controls = [];
		if (this.state.tax_failure && !this.tax_loading) {
			this.error_alert($codes, __("The tax codes did not load"), this.state.tax_failure, () => this.load_taxes(true));
			this.set_gate(__("Load the tax codes first."));
		} else if (this.tax_loading || this.state.job_running || (!loaded && this.tax_opened !== this.connection)) {
			// Skeleton rows while the job reads the tax codes. The step starts the load once.
			[1, 2, 3].forEach(() => $codes.append(frappe.ui.skeleton({ width: "100%", height: "36px" })));
			this.note($codes, __("ERPNext reads your tax codes from QuickBooks…"));
			this.set_gate(__("Wait until the tax codes load."));
			if (!loaded && !this.tax_loading && this.tax_opened !== this.connection) {
				this.tax_opened = this.connection;
				this.load_taxes(false);
			} else if (!this.tax_loading) {
				this.poll(() => this.refresh_taxes(), 4000);
			}
		} else if (!loaded) {
			$codes.append(frappe.ui.empty_state({ icon: "percent", title: __("The tax codes are not loaded"), description: __("ERPNext reads the tax codes of your QuickBooks company."), actions: [{ label: __("Load tax codes"), variant: "outline", onclick: () => this.load_taxes(true) }] }));
			this.set_gate(__("Load the tax codes first."));
		} else if (!(this.state.tax_maps || []).length) {
			$codes.append(frappe.ui.empty_state({ icon: "percent", title: __("No tax codes"), description: __("QuickBooks has no tax codes for this company. There is nothing to map."), actions: [{ label: __("Load again"), variant: "outline", onclick: () => this.load_taxes(true) }] }));
		} else {
			tax_controls = this.render_tax_rows($codes);
		}

		const $defaults = this.card(null);
		const filters = { company: doc.company, is_group: 0 };
		const $opening_input = this.setting_row($defaults, __("Opening balance account"), null, true, __("The opening entries post against this account. Its balance is zero after the migration."));
		const opening = this.control($opening_input, { fieldtype: "Link", fieldname: "temporary_opening_account", options: "Account", get_query: () => ({ filters }) }, doc.temporary_opening_account || this.state.default_temporary_opening_account, true);
		const more = this.render_more_options($defaults, doc);

		this.save_step = () => {
			const open = tax_controls.find((t) => t.missing());
			if (open) {
				// The code name comes from QuickBooks: the toast escapes it.
				frappe.ui.toast({ message: __("Select a template for {0}, or select Do not map.", [open.label]), type: "warning" });
				return null;
			}
			return this.call("save_taxes", { connection: this.connection, values: { temporary_opening_account: opening.get_value(), ...more() }, tax_maps: tax_controls.map((t) => t.value()) }).then(() => {
				frappe.ui.toast({ message: __("Taxes saved") });
				return "migrate";
			});
		};
	}

	render_tax_rows($codes) {
		const templates = this.state.tax_templates || { sales: [], purchase: [] };
		return (this.state.tax_maps || []).map((row) => {
			const label = `${row.qbo_tax_code_name || row.qbo_tax_code_id}${row.rate_percent ? ` ${flt(row.rate_percent)}%` : ""}`;
			const $row = $('<div class="qbs-tax-row"></div>').appendTo($codes);
			$('<div class="qbs-tax-name"></div>').text(label).appendTo($row);
			const $selects = $('<div class="qbs-tax-selects"></div>').appendTo($row);
			const $badge = $('<div class="qbs-tax-badge"></div>').appendTo($row);
			const sides = { Sales: ["sales"], Purchase: ["purchase"] }[row.tax_type] || ["sales", "purchase"];
			const ignored = row.status === "Ignored";
			const controls = sides.map((side) => {
				const current = ignored ? DO_NOT_MAP : row[`${side}_template`] || "";
				const options = [
					{ label: __("Select a template"), value: "" },
					...templates[side].map((name) => ({ label: name, value: name })),
					{ label: __("— Do not map —"), value: DO_NOT_MAP },
				];
				return this.control($selects, {
					fieldtype: "Select",
					fieldname: `${side}_${row.name}`,
					label: sides.length > 1 ? (side === "sales" ? __("Sales") : __("Purchase")) : "",
					options,
					change: () => paint(),
				}, current, sides.length === 1);
			});
			const not_mapped = () => controls.some((c) => c.get_value() === DO_NOT_MAP);
			const missing = () => !not_mapped() && controls.some((c) => !c.get_value());
			const paint = () => {
				const status = not_mapped() ? "Ignored" : missing() ? "Needs Mapping" : "Mapped";
				$badge.empty().append(frappe.ui.badge(TAX_STATUS[status]));
			};
			paint();
			return {
				label,
				missing,
				value: () => {
					const values = { name: row.name, status: not_mapped() ? "Ignored" : undefined };
					sides.forEach((side, i) => {
						const value = controls[i].get_value();
						values[`${side}_template`] = value === DO_NOT_MAP ? null : value || null;
					});
					return values;
				},
			};
		});
	}

	// "More options": the other defaults stay folded until the user opens them. The component
	// explorer has no disclosure; a ghost button opens the section (gap noted in the phase 11 report).
	render_more_options($card, doc) {
		const $more = $('<div class="qbs-more hide"></div>');
		const $toggle = frappe.ui.button({
			label: __("More options"),
			icon: "chevron-down",
			variant: "ghost",
			size: "sm",
			onclick: () => $more.toggleClass("hide"),
		});
		$('<div class="qbs-more-toggle"></div>').append($toggle).appendTo($card);
		$more.appendTo($card);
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
