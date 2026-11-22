// QuickBooks Setup: the steps "Before you start", "Connect", and "Company" (wireframes W1 to W3).
// Loaded through page_js.

const INTUIT_SIGN_UP = "https://developer.intuit.com/app/developer/homepage";
const INTUIT_APPS = "https://developer.intuit.com/app/developer/dashboard";

class QuickBooksSetupFirstSteps {
	// ------------------------------------------------------------ W1 Before you start

	render_start() {
		const uri = this.state.redirect_uri || "";
		const icon = frappe.utils.icon("external-link", "xs");
		// The numbered checklist: minimal CSS. The component explorer has no numbered
		// list of link cards (gap noted in the phase 11 report).
		const $list = $(`
			<ol class="qbs-check">
				<li><a class="qbs-check-link" href="${INTUIT_SIGN_UP}" target="_blank" rel="noopener noreferrer">
					<span class="qbs-check-num">1</span>
					<span class="qbs-check-text">${__("Create an Intuit developer account")}${icon}</span></a></li>
				<li><a class="qbs-check-link" href="${INTUIT_APPS}" target="_blank" rel="noopener noreferrer">
					<span class="qbs-check-num">2</span>
					<span class="qbs-check-text">${__("Create an app and copy its Client ID and Client Secret")}${icon}</span></a></li>
				<li><div class="qbs-check-link">
					<span class="qbs-check-num">3</span>
					<span class="qbs-check-text">${__("Add this redirect URI to the app")}
						<span class="qbs-uri-row"><code class="qbs-uri"></code><span class="qbs-uri-copy"></span></span>
					</span></div></li>
				<li><div class="qbs-check-link">
					<span class="qbs-check-num">4</span>
					<span class="qbs-check-text">${__("Choose the date you start in ERPNext")}
						<ul class="qbs-check-sub"><li>${__("Usually the last day of your last closed year")}</li></ul>
					</span></div></li>
			</ol>
		`).appendTo(this.$body);
		$list.find(".qbs-uri").text(uri || __("The site has no host name yet."));
		if (uri) {
			$list.find(".qbs-uri-copy").append(
				frappe.ui.button({
					label: __("Copy"),
					icon: "copy",
					variant: "outline",
					size: "sm",
					onclick: () => frappe.utils.copy_to_clipboard(uri),
				})
			);
		}
		this.save_step = () => {
			this.cur = "connect";
			this.render();
			return null;
		};
	}

	// ------------------------------------------------------------ W2 Connect

	render_connect() {
		const doc = this.doc();
		// A new render starts the wait for the profile again, and drops the old status block.
		this.profile_tries = 0;
		this.$connected = null;
		const connected = doc.status === "Connected";

		const $env = this.card(null);
		const $env_input = this.setting_row($env, __("Environment"), null, true);
		const env = this.toggle_buttons(
			$env_input,
			["Sandbox", "Production"].map((v) => ({
				label: __(v),
				value: v,
				disabled: !!doc.name && doc.environment !== v,
				title: doc.name ? __("The environment stays the same after the first save.") : undefined,
			})),
			doc.environment || "Sandbox"
		);

		const $app = this.card(null);
		const $keys = $('<div class="qbs-grid"></div>').appendTo($app);
		const cid = this.control($keys, { fieldtype: "Data", label: __("Client ID"), fieldname: "client_id", reqd: 1 }, doc.client_id);
		const hint = doc.secret_hints && doc.secret_hints.client_secret;
		const secret = this.control($keys, {
			fieldtype: "Password",
			label: __("Client Secret"),
			fieldname: "client_secret",
			reqd: !hint,
			description: hint ? __("The saved secret ends with {0}. Keep the field empty to keep it.", [hint.slice(-4)]) : "",
		});
		const keys = () => ({ connection: doc.name || null, environment: env.get_value(), client_id: cid.get_value(), client_secret: secret.get_value() });
		$('<div class="qbs-actions"></div>')
			.append(
				frappe.ui.button({
					label: connected ? __("Connect again") : __("Connect to QuickBooks"),
					icon_right: "external-link",
					variant: "outline",
					onclick: () => this.connect(keys()),
				})
			)
			.appendTo($app);
		this.render_connected($app, doc);

		const $live = this.card(null);
		const live = this.control($live, {
			fieldtype: "Switch",
			fieldname: "live_updates",
			label: __("Live updates from QuickBooks"),
			description: __("QuickBooks tells ERPNext about changes at once."),
		});
		const $token = $('<div class="qbs-sub"></div>').appendTo($live);
		const token_hint = doc.secret_hints && doc.secret_hints.webhook_verifier_token;
		const verifier = this.control($token, {
			fieldtype: "Password",
			fieldname: "webhook_verifier_token",
			label: __("Webhook verifier token"),
			description: token_hint ? __("The saved token ends with {0}. Keep the field empty to keep it.", [token_hint.slice(-4)]) : __("Copy it from the Webhooks page of your Intuit app."),
		});
		live.set_value(token_hint ? 1 : 0);
		const show_token = () => $token.toggle(!!live.get_value());
		live.df.change = show_token;
		$token.toggle(!!token_hint);

		if (!connected) this.set_gate(__("Connect to QuickBooks first."));
		else if (!doc.home_currency) this.set_gate(__("Wait until ERPNext reads your QuickBooks company."));
		this.save_step = () =>
			this.call("save_connect", { ...keys(), webhook_verifier_token: verifier.get_value(), live_updates: live.get_value() ? 1 : 0 }).then((r) => {
				this.connection = r.connection;
				frappe.ui.toast({ message: __("Connection saved") });
				return "company";
			});
	}

	// After the return from Intuit: "Connected", then the company name, country, and currency.
	render_connected($app, doc) {
		const $status = $('<div class="qbs-connected"></div>').appendTo($app);
		// Only the waiting branch keeps a reference for the refresh (round 3).
		this.$connected = null;
		// A connected company with an old error shows as connected (round 1 of phase 11).
		if (doc.last_error && !(doc.status === "Connected" && doc.home_currency)) {
			const retry = doc.status === "Connected" ? () => this.read_profile_again() : null;
			this.error_alert($status, __("QuickBooks did not connect"), doc.last_error, retry);
			return;
		}
		if (doc.status === "Reconnect Needed") {
			$status.append(frappe.ui.alert({ title: __("Connect again to give ERPNext access to QuickBooks."), theme: "yellow" }));
			return;
		}
		if (doc.status !== "Connected") return;
		$status.append(frappe.ui.badge({ label: __("Connected"), theme: "green", icon: "check" }));
		if (doc.home_currency) {
			const parts = [doc.qbo_company_name, doc.country_name || doc.country, doc.home_currency].filter(Boolean);
			$('<span class="qbs-connected-text"></span>').text(parts.join(" · ")).appendTo($status);
			return;
		}
		// The profile read runs in a short job after the return. Its event, or a poll, reads the
		// state again; only this block changes, so typed keys stay.
		$status.append(frappe.ui.skeleton({ width: "240px", height: "14px" }));
		$('<span class="qbs-connected-text text-muted"></span>').text(__("Reading your QuickBooks company…")).appendTo($status);
		this.$connected = $status;
		this.profile_tries = (this.profile_tries || 0) + 1;
		if (this.profile_tries <= 24) this.poll(() => this.refresh_connect(), 5000);
		else this.error_alert($status.empty(), __("ERPNext could not read your QuickBooks company"), __("Try again."), () => this.read_profile_again());
	}

	refresh_connect() {
		return this.read_state()
			.then((state) => {
				if (this.cur !== "connect" || !this.$connected) return;
				this.state = { ...state, companies: this.state.companies };
				const doc = this.doc();
				const $app = this.$connected.parent();
				this.$connected.remove();
				this.render_connected($app, doc);
				if (doc.home_currency || doc.last_error) {
					this.profile_tries = 0;
					this.set_gate(doc.home_currency ? null : __("Read your QuickBooks company first."));
				}
			})
			.catch(() => {});
	}

	read_profile_again() {
		this.profile_tries = 0;
		return this.call("read_profile", { connection: this.connection })
			.then(() => this.load("connect"))
			.catch(() => this.load("connect"));
	}

	// Intuit uses the saved keys, so the server saves the keys on the screen first.
	connect(keys) {
		if (!keys.client_id) {
			frappe.show_alert({ message: __("Enter the Client ID first."), indicator: "orange" });
			return;
		}
		return this.call("connect_url", keys)
			.then((r) => {
				this.connection = r.connection;
				if (r.url) window.location.href = r.url;
			})
			.catch(() => {});
	}

	// ------------------------------------------------------------ W3 Company

	render_company() {
		const doc = this.doc();
		if (doc.migration_started) return this.render_company_fixed(doc);
		const $company = this.card(null);
		const $path_input = this.setting_row($company, __("ERPNext company"), null, true);
		const path = this.toggle_buttons(
			$path_input,
			[
				{ label: __("Create new"), value: "New Company" },
				{ label: __("Use existing"), value: "Existing Company" },
			],
			doc.company_path || "New Company",
			() => show_path_fields()
		);
		const name = this.control($company, { fieldtype: "Data", label: __("Company name"), fieldname: "company_name", description: __("ERPNext makes this company with the QuickBooks country and currency.") }, doc.company || doc.qbo_company_name);
		const existing = this.control($company, { fieldtype: "Link", label: __("Company"), fieldname: "company", options: "Company", description: __("The company must use the QuickBooks currency.") }, doc.company);
		const show_path_fields = () => {
			const is_new = path.get_value() !== "Existing Company";
			name.$wrapper.toggle(is_new);
			existing.$wrapper.toggle(!is_new);
		};
		show_path_fields();

		const $dates = this.card(null);
		const $start_input = this.setting_row($dates, __("Start date in ERPNext"), __("ERPNext takes your balances on this date."), true, __("The QuickBooks balances on this date become the opening balances in ERPNext."));
		const start = this.control($start_input, { fieldtype: "Date", fieldname: "cutover_date" }, doc.cutover_date || this.state.default_cutover_date, true);
		const $older = $('<div class="qbs-sub-row"></div>').appendTo($dates);
		const older = this.control($older, {
			fieldtype: "Switch",
			fieldname: "bring_older",
			label: __("Bring older transactions"),
			description: __("Also copy invoices and bills from before the start date."),
		});
		const $from = $('<div class="qbs-sub"></div>').appendTo($dates);
		const $from_input = this.setting_row($from, __("From"), null);
		const from = this.control($from_input, { fieldtype: "Date", fieldname: "history_start_date" }, doc.history_start_date, true);
		older.set_value(doc.history_start_date ? 1 : 0);
		older.df.change = () => $from.toggle(!!older.get_value());
		$from.toggle(!!doc.history_start_date);

		this.save_step = () =>
			this.call("save_company", {
				connection: this.connection,
				path: path.get_value(),
				company: existing.get_value(),
				company_name: name.get_value(),
				cutover_date: start.get_value(),
				// "Bring older transactions" off clears the history start date (P11-S05).
				history_start_date: older.get_value() ? from.get_value() : null,
			}).then(() => {
				frappe.ui.toast({ message: __("Company saved") });
				return "taxes";
			});
	}
}

// After the migration starts, the company and the dates stay fixed: the step shows them.
QuickBooksSetupFirstSteps.prototype.render_company_fixed = function (doc) {
	const $card = this.card(null);
	const rows = [
		[__("ERPNext company"), doc.company],
		[__("Start date in ERPNext"), doc.cutover_date ? frappe.datetime.str_to_user(doc.cutover_date) : ""],
		[__("Older transactions from"), doc.history_start_date ? frappe.datetime.str_to_user(doc.history_start_date) : __("Not selected")],
	];
	rows.forEach(([label, value]) => {
		const $row = $('<div class="qbs-kv"><span></span><span></span></div>').appendTo($card);
		$row.find("span").first().text(label);
		$row.find("span").last().text(value || "");
	});
	this.note($card, __("The company and the dates stay the same after the migration starts."));
	this.set_next_label(__("Continue"));
	this.save_step = () => "taxes";
};

qbs_add_steps(QuickBooksSetupFirstSteps);
