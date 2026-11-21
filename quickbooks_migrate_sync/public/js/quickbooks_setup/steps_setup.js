// QuickBooks Setup: the steps Connect, Company, and Dates and Mode. Loaded through page_js.

class QuickBooksSetupFirstSteps {
	// ------------------------------------------------------------ 1 connect

	render_connect() {
		const doc = this.doc();
		this.note(this.$body, __("Enter the keys of your Intuit developer app. Add the redirect URI to the app, then connect."));
		const $mode = this.card(null);
		$mode.addClass("qbs-row");
		$mode.append(`<label class="control-label">${__("Environment")}</label>`);
		const env = frappe.ui
			.tab_buttons({
				label: __("Environment"),
				options: ["Sandbox", "Production"].map((v) => ({ label: __(v), value: v, disabled: !!doc.name && doc.environment !== v, title: doc.name ? __("The environment is fixed after the first save.") : undefined })),
				value: doc.environment || "Sandbox",
			})
			.appendTo($mode)
			.data("es-tab-buttons");

		const status = doc.status || __("Not Connected");
		const $badge = doc.name ? frappe.ui.badge({ label: __(status), theme: { Connected: "green", "Reconnect Needed": "red" }[doc.status] || "gray" }) : null;
		if (doc.last_error) {
			this.$body.append(frappe.ui.alert({ title: __("The last QuickBooks call failed"), description: doc.last_error, theme: "red" }));
		}
		const $app = this.card(__("Intuit App"), $badge);
		const cid = this.control($app, { fieldtype: "Data", label: __("Client ID"), fieldname: "client_id", reqd: 1 }, doc.client_id);
		const hint = doc.secret_hints && doc.secret_hints.client_secret;
		const secret = this.control($app, { fieldtype: "Password", label: __("Client Secret"), fieldname: "client_secret", reqd: !hint, description: hint ? __("The stored value ends with {0}. Leave it empty to keep it.", [hint.slice(-4)]) : "" });
		const verifier = this.control($app, { fieldtype: "Password", label: __("Webhook Verifier Token"), fieldname: "webhook_verifier_token", description: __("Optional. Webhooks need it.") });
		if (doc.redirect_uri) this.note($app, __("Redirect URI: {0}", [doc.redirect_uri]));
		const $actions = $('<div class="qbs-actions"></div>').appendTo($app);
		const $result = $('<div class="qbs-result"></div>').appendTo($app);
		const saved_first = doc.name ? undefined : __("Save the keys first.");
		$actions.append(frappe.ui.button({ label: __("Test connection"), variant: "outline", disabled: !doc.name, tooltip: saved_first, onclick: () => this.test_connection(values(), $result) }));
		$actions.append(frappe.ui.button({ label: doc.status === "Connected" ? __("Reconnect to QuickBooks") : __("Connect to QuickBooks"), variant: "outline", disabled: !doc.name, tooltip: saved_first, onclick: () => this.connect(values(), doc) }));

		const values = () => ({
			connection: doc.name || null,
			environment: env.get_value(),
			client_id: cid.get_value(),
			client_secret: secret.get_value(),
			webhook_verifier_token: verifier.get_value(),
		});
		this.save_step = () =>
			this.call("save_connect", values()).then((r) => {
				this.connection = r.connection;
				if (doc.status === "Connected") return "company";
				frappe.ui.toast({ message: __("Keys saved. Use Connect to QuickBooks to give consent.") });
				return "connect";
			});
	}

	test_connection(values, $result) {
		return this.call("test_connection", { connection: values.connection, client_id: values.client_id, client_secret: values.client_secret }).then((res) => {
			if (res.marked) {
				// The refusal marked the connection, so the steps lock again. The message stays.
				return this.load("connect").then(() => frappe.msgprint({ title: __("Connection Test Failed"), message: res.message, indicator: "red" }));
			}
			$result.empty().append(frappe.ui.alert({ title: res.message, theme: res.ok ? "green" : "red" }));
		}).catch(() => {});
	}

	// Intuit uses the saved keys, so keys typed on the screen are saved first.
	connect(values, doc) {
		const changed = values.client_id !== (doc.client_id || "") || values.client_secret || values.webhook_verifier_token;
		const save = changed ? this.call("save_connect", values) : Promise.resolve();
		return save
			.then(() => this.call("connect_url", { connection: this.connection }))
			.then((url) => {
				if (url) window.location.href = url;
			})
			.catch(() => {});
	}

	// ------------------------------------------------------------ 2 company

	render_company() {
		const doc = this.doc();
		const read = () => this.call("read_profile", { connection: this.connection }).then(() => {
			frappe.ui.toast({ message: __("Company profile read") });
			// A late answer does not pull the user back from a later step.
			return this.cur === "company" && this.load("company");
		}).catch(() => this.cur === "company" && this.load("company")); // A refused token locks the later steps again.
		const $read = frappe.ui.button({ label: doc.home_currency ? __("Read again") : __("Read QuickBooks company"), variant: "outline", onclick: read });
		const $profile = this.card(__("QuickBooks company"), $read);
		if (!doc.home_currency) {
			$profile.append(frappe.ui.empty_state({ icon: "building", title: __("The QuickBooks company is not read yet"), actions: [{ label: __("Read QuickBooks company"), variant: "solid", onclick: read }] }));
			this.set_gate(__("Read the QuickBooks company first."));
		} else {
			[
				[__("Name"), doc.qbo_company_name],
				[__("Country"), doc.country],
				[__("Region module"), doc.region_module],
				[__("Product"), doc.product_level],
				[__("Currency"), doc.home_currency],
				[__("Multi-currency"), doc.multi_currency_enabled ? __("On") : __("Off")],
			].forEach(([k, v]) => $profile.append(`<div class="qbs-kv"><span>${k}</span><span>${frappe.utils.escape_html(v || "—")}</span></div>`));
		}

		const $company = this.card(__("ERPNext company"));
		const $row = $('<div class="qbs-row"></div>').appendTo($company);
		$row.append(`<label class="control-label">${__("Company path")}</label>`);
		const path = frappe.ui
			.tab_buttons({
				label: __("Company path"),
				options: [
					{ label: __("New company"), value: "New Company" },
					{ label: __("Existing company"), value: "Existing Company" },
				],
				value: doc.company_path || "New Company",
				on_change: () => show_path_fields(),
			})
			.appendTo($row)
			.data("es-tab-buttons");
		const name = this.control($company, { fieldtype: "Data", label: __("New company name"), fieldname: "company_name", description: __("The setup creates this company with the QuickBooks country and currency.") }, doc.company || doc.qbo_company_name);
		const existing = this.control($company, { fieldtype: "Link", label: __("Existing company"), fieldname: "company", options: "Company", description: __("The currency of the company must be the QuickBooks currency.") }, doc.company);
		// Each path shows only its own company field.
		const show_path_fields = () => {
			const is_new = path.get_value() !== "Existing Company";
			name.$wrapper.toggle(is_new);
			existing.$wrapper.toggle(!is_new);
		};
		show_path_fields();
		this.save_step = () =>
			this.call("save_company", { connection: this.connection, path: path.get_value(), company: existing.get_value(), company_name: name.get_value() }).then(() => {
				frappe.ui.toast({ message: __("Company saved") });
				return "dates";
			});
	}

	// ------------------------------------------------------------ 3 dates

	render_dates() {
		const doc = this.doc();
		const $dates = this.card(__("Dates"));
		const cutover = this.control($dates, { fieldtype: "Date", label: __("Cutover date"), fieldname: "cutover_date", reqd: 1, description: __("Default: the last day of the last closed fiscal year.") }, doc.cutover_date || this.state.default_cutover_date);
		const history = this.control($dates, { fieldtype: "Date", label: __("History start date"), fieldname: "history_start_date", description: __("Optional. Transactions from this date come in as real documents.") }, doc.history_start_date);
		const $opening = $('<div class="qbs-kv"></div>').appendTo($dates);
		const show_opening = () => {
			const h = history.get_value();
			const opening = h ? frappe.datetime.add_days(h, -1) : cutover.get_value();
			$opening.html(`<span>${__("Opening date")}</span><span>${opening ? frappe.datetime.str_to_user(opening) : __("Not set")}</span>`);
		};
		cutover.df.change = history.df.change = show_opening;
		show_opening();
		const $mode = this.card(__("Mode"));
		$mode.append(`<div class="qbs-kv"><span>${__("Current mode")}</span><span>${frappe.utils.escape_html(__(doc.mode || "Not Started"))}</span></div>`);
		this.note($mode, __("Saving the dates sets the mode to Migrate. A sync mode opens after the migration is complete and reconciled."));
		this.save_step = () =>
			this.call("save_dates", { connection: this.connection, cutover_date: cutover.get_value(), history_start_date: history.get_value() }).then((r) => {
				frappe.ui.toast({ message: __("Opening date is {0}", [frappe.datetime.str_to_user(r.opening_date)]) });
				return "readiness";
			});
	}
}

qbs_add_steps(QuickBooksSetupFirstSteps);
