// Connections: the screens of the Connect phase (Welcome, Books, Intuit app, Sign in), and the
// screens Company and "After the move" (design "QuickBooks Migration v2", 4 Dec 2026). Loaded
// through page_js. The radio cards, the card box and the logos are in setup_components.js;
// everything else is a desk component.

// The Intuit developer homepage. From there, My Hub > Workspaces opens the apps and their keys.
const INTUIT_APPS = "https://developer.intuit.com/app/developer/homepage";
// The YouTube id of the setup walkthrough on the Welcome screen, as on the TaxJar setup. With no
// id, the screen shows no video tile: a play button that opens nothing is worse than none.
// For now it is the TaxJar setup video (owner decision of 4 Dec 2026), until a QuickBooks one exists.
const QBS_SETUP_VIDEO_ID = "2RnyQMNnjME";
// The walkthrough on the done screen of the move. For now the TaxJar features video (owner decision
// of 4 Dec 2026), until a QuickBooks one exists.
const QBS_DONE_VIDEO_ID = "Y-ppuE5RsLg";

class QuickBooksSetupFirstSteps {
	// ------------------------------------------------------------ Welcome

	render_start() {
		// The question first, then the walkthrough, then the cards: as on the TaxJar setup.
		this.video_tile(this.$body, { video_id: QBS_SETUP_VIDEO_ID, title: __("Set up QuickBooks"), description: __("A short walkthrough: create the Intuit app, connect, and move your books.") });
		// One card for each thing to have ready, as on the TaxJar setup. A card that has a page to
		// open is one link, with the external icon after its title.
		const $list = $('<ul class="qbs-check"></ul>').appendTo(this.$body);
		[
			{ title: __("Sign in to QuickBooks"), href: "https://qbo.intuit.com/app/" },
			{ title: __("Create an Intuit Developer App"), href: INTUIT_APPS, sub: [__("Client ID"), __("Client Secret")] },
			{ title: __("Choose your go-live date") },
		].forEach((item, i) => {
			const $li = $("<li></li>").appendTo($list);
			const $card = item.href ? $('<a class="qbs-check-link" target="_blank" rel="noopener noreferrer"></a>').attr("href", item.href) : $('<div class="qbs-check-link"></div>');
			$card.appendTo($li);
			$('<span class="qbs-check-num"></span>').text(i + 1).appendTo($card);
			const $text = $('<span class="qbs-check-text"></span>').appendTo($card);
			$('<span class="qbs-check-title"></span>').text(item.title).appendTo($text);
			if (item.href) $text.find(".qbs-check-title").append(frappe.utils.icon("external-link", "xs"));
			if (item.note) $('<span class="qbs-check-note"></span>').text(item.note).appendTo($text);
			if (item.sub) {
				const $sub = $('<ul class="qbs-check-sub"></ul>').appendTo($text);
				item.sub.forEach((line) => $("<li></li>").text(line).appendTo($sub));
			}
		});
		this.save_step = () => this.next_screen();
	}

	// The walkthrough tile of the TaxJar setup: a thumbnail from i.ytimg.com with a play mark, the
	// title and one line. Nothing from youtube.com loads until the user presses play; then the row
	// becomes the player. maxresdefault does not exist for every video, so hqdefault is the fallback.
	video_tile($parent, { video_id, title, description }) {
		if (!video_id) return;
		const poster = `https://i.ytimg.com/vi/${encodeURIComponent(video_id)}`;
		const $tile = $('<div class="qbs-video"></div>').appendTo($parent);
		const $play = $('<button type="button" class="qbs-video-play"></button>').attr("aria-label", __("Play the walkthrough")).appendTo($tile);
		$('<img class="qbs-video-thumb" alt="">').attr("src", `${poster}/maxresdefault.jpg`).one("error", function () {
			this.src = `${poster}/hqdefault.jpg`;
		}).appendTo($play);
		$('<span class="qbs-video-mark"><svg viewBox="0 0 12 12" aria-hidden="true" focusable="false"><path d="M3 1.5 10 6l-7 4.5Z"/></svg></span>').appendTo($play);
		const $text = $('<div class="qbs-video-text"></div>').appendTo($tile);
		$('<p class="qbs-video-title"></p>').text(title).appendTo($text);
		$('<p class="qbs-video-desc"></p>').text(description).appendTo($text);
		$play.on("click", () => {
			$tile.addClass("is-playing");
			const src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(video_id)}?autoplay=1&rel=0`;
			const $frame = $('<div class="qbs-video-frame"><iframe allowfullscreen referrerpolicy="strict-origin-when-cross-origin" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"></iframe></div>');
			$frame.find("iframe").attr({ src, title: __("QuickBooks walkthrough") });
			$play.replaceWith($frame);
		});
	}

	// A screen that saves nothing opens the next screen on the page.
	next_screen() {
		this.cur = this.step_keys()[this.index() + 1];
		this.render();
		return null;
	}

	// ------------------------------------------------------------ Which books

	render_environment() {
		const doc = this.doc();
		// A saved company keeps its environment: the keys and the linked records belong to it.
		const fixed = doc.name ? __("A saved company keeps its environment. To move to your real books, use Set up production on the Sign in screen.") : null;
		const env = qbs_radio_cards(this.$body, {
			label: __("Which books are we connecting?"),
			css_class: "qbs-radio-cards-2",
			value: doc.environment || this.env || "Production",
			options: [
				{ value: "Production", icon: "building-2", title: __("Production"), description: __("Move your live QuickBooks company."), details: [__("Production keys"), __("Your real records")], disabled_reason: fixed && doc.environment !== "Production" ? fixed : null },
				{ value: "Sandbox", icon: "flask-conical", title: __("Sandbox"), description: __("Try the move on an Intuit test company."), details: [__("Development keys"), __("Safe to redo")], disabled_reason: fixed && doc.environment !== "Sandbox" ? fixed : null },
			],
			on_change: (value) => (this.env = value),
		});
		this.env = env.get_value();
		this.save_step = () => this.next_screen();
	}

	// ------------------------------------------------------------ Intuit app

	render_app() {
		const doc = this.doc();
		const environment = doc.environment || this.env || "Production";
		const uri = this.state.redirect_uri || "";
		const $uri = qbs_box(this.$body, { css_class: "qbs-app-box" });
		const $head = $('<div class="qbs-app-head"></div>').appendTo($uri);
		$('<div class="qbs-label"></div>').text(__("1. Add the redirect URI")).appendTo($head);
		$head.append(frappe.ui.button({ label: __("Open Intuit Developer"), icon_right: "external-link", variant: "ghost", size: "sm", onclick: () => window.open(INTUIT_APPS, "_blank", "noopener") }));
		this.copy_row($uri, uri);

		// The Webhooks page of the same Intuit app takes the endpoint URL and gives the verifier token.
		// The token sets the sync speed: with it, the sync is instant; without it, ERPNext checks
		// QuickBooks every 15 minutes.
		const $hooks = qbs_box(this.$body, { css_class: "qbs-app-box" });
		$('<div class="qbs-label"></div>').text(__("2. Set up webhooks")).appendTo($hooks);
		$('<p class="qbs-app-note"></p>').text(__("On the Webhooks page of your Intuit app, paste this Endpoint URL, select the events of the records to sync, and save.")).appendTo($hooks);
		this.copy_row($hooks, this.state.webhook_url || "");
		const token_hint = doc.secret_hints && doc.secret_hints.webhook_verifier_token;
		const token = this.secret_control($hooks, { fieldname: "webhook_verifier_token", label: __("Webhook Verifier Token"), description: __("Turn on Show verifier token on the same page and copy it here. With it, changes in QuickBooks come in at once. Without it, ERPNext checks QuickBooks every 15 minutes.") }, token_hint);

		// The keys come last (owner, 21 Dec 2026): the two Intuit pages first, then the keys.
		const $keys = qbs_box(this.$body, { css_class: "qbs-app-box" });
		$('<div class="qbs-label"></div>').text(__("3. Paste the keys")).appendTo($keys);
		const cid = this.control($keys, { fieldtype: "Data", label: __("Client ID"), fieldname: "client_id", reqd: 1 }, doc.client_id);
		const hint = doc.secret_hints && doc.secret_hints.client_secret;
		const secret = this.secret_control($keys, { label: __("Client Secret"), fieldname: "client_secret", reqd: !hint }, hint);
		this.save_step = () => {
			const keys = { connection: doc.name || null, environment, client_id: cid.get_value(), client_secret: secret.get_value(), webhook_verifier_token: token.get_value() || null };
			const missing = !keys.client_id ? __("Enter the Client ID first.") : !keys.client_secret && !hint ? __("Enter the Client Secret first.") : null;
			if (missing) {
				frappe.ui.toast({ message: missing, type: "warning" });
				return null;
			}
			// No toast after the save: the Sign in screen that opens is the confirmation.
			return this.call("save_connect", keys).then((r) => {
				this.connection = r.connection;
				return "connect";
			});
		};
	}

	// A URL of this site for an Intuit page, with a Copy button.
	copy_row($parent, url) {
		const $row = $('<div class="qbs-uri-row"></div>').appendTo($parent);
		$('<code class="qbs-uri"></code>').text(url || __("The site has no host name yet.")).appendTo($row);
		if (url) $row.append(frappe.ui.button({ label: __("Copy"), icon: "copy", variant: "subtle", size: "sm", onclick: () => frappe.utils.copy_to_clipboard(url) }));
	}

	// ------------------------------------------------------------ Sign in

	render_connect() {
		const doc = this.doc();
		this.profile_tries = 0;
		this.$connected = null;
		// Set up production: the way from a test company to the real books keeps the settings. It
		// shows first, open, so a sandbox is never mistaken for the real books.
		if (doc.name && doc.environment === "Sandbox" && doc.status === "Connected") {
			this.$body.append(
				frappe.ui.alert({
					title: __("This is a sandbox company"),
					description: __("Ready for your real books? ERPNext copies these settings to a production setup."),
					icon: "flask-conical",
					primary_action: { label: __("Set up production"), variant: "outline", onclick: () => this.open_production(doc) },
				})
			);
		}
		const $box = qbs_box(this.$body, { css_class: "qbs-signin" });
		this.$signin_logos = $('<div class="qbs-signin-logos"></div>').appendTo($box);
		const $state = $('<div class="qbs-signin-state"></div>').appendTo($box);
		this.render_connected($state, doc, doc.environment);
		this.save_step = () => "company";
	}

	// The connection between the two marks: a dot before the sign-in, a spinner while ERPNext reads
	// the company, and a tick when it is done.
	paint_signin_logos(state) {
		if (!this.$signin_logos) return;
		const icon = { idle: "minus", busy: "loader", done: "check", error: "x" }[state];
		this.$signin_logos.empty().append(qbs_logos(icon, "lg")).attr("data-state", state);
	}

	// The gate of the Sign in screen, from the state of the connection.
	connect_gate(doc) {
		if (doc.status === "Reconnect Needed" || this.signin_unfinished(doc)) return __("Sign in with Intuit again first.");
		if (doc.status !== "Connected") return __("Sign in with Intuit first.");
		if (doc.home_currency) return null;
		if (doc.last_error) return __("Click Try again to read your QuickBooks company.");
		return __("Wait until ERPNext reads your QuickBooks company.");
	}

	// The state of the sign-in: not connected with "Sign in with Intuit", reading, or connected with
	// the facts of the company.
	render_connected($state, doc, environment) {
		$state.empty();
		this.$connected = null;
		this.set_gate(this.connect_gate(doc));
		const $text = $('<div class="qbs-box-text"></div>').appendTo($state);
		const title = (text) => $('<div class="qbs-box-title"></div>').text(text).appendTo($text);
		const meta = (text) => $('<div class="qbs-box-meta"></div>').text(text).appendTo($text);
		const sign_in = (label, variant) => $state.append(frappe.ui.button({ label, icon_right: "external-link", variant, onclick: () => this.connect(doc) }));
		// A setup that read its company stays with it (api/oauth.py, realm_refusal). Its sign-in names
		// that company, and another company gets its own setup.
		const company = doc.realm_id && doc.qbo_company_name;
		const sign_in_again = () => {
			sign_in(__("Sign In to {0}", [company]), "solid");
			other_company();
		};
		const other_company = () => $state.append(frappe.ui.button({ label: __("Set Up Another Company"), variant: "subtle", onclick: () => this.start_new() }));
		const env = environment === "Production" ? __("Production") : __("Sandbox");
		// Only a new sign-in gives the realm, so this state has the sign-in button and no Try again.
		if (this.signin_unfinished(doc)) {
			this.paint_signin_logos("error");
			title(__("The sign-in did not finish"));
			meta(__("Sign in again to give ERPNext access to QuickBooks."));
			sign_in(__("Sign in with Intuit"), "solid");
			return;
		}
		// A connected company with an old error shows as connected (round 1 of phase 11).
		if (doc.last_error && !(doc.status === "Connected" && doc.home_currency)) {
			this.paint_signin_logos("error");
			title(company || __("QuickBooks did not connect"));
			meta(doc.last_error);
			if (doc.status === "Connected") $state.append(frappe.ui.button({ label: __("Try again"), variant: "outline", onclick: () => this.read_profile_again() }));
			else if (company) sign_in_again();
			else sign_in(__("Sign in with Intuit"), "solid");
			return;
		}
		// Without a company, the expired access has nothing to name: the sign-in is a first one.
		if (doc.status === "Reconnect Needed" && company) {
			this.paint_signin_logos("error");
			title(company);
			meta(__("The access expired. Sign in again to give ERPNext access to QuickBooks."));
			sign_in_again();
			return;
		}
		if (doc.status !== "Connected") {
			this.paint_signin_logos("idle");
			title(__("Not connected yet"));
			meta(env);
			sign_in(__("Sign in with Intuit"), "solid");
			return;
		}
		if (doc.home_currency) {
			this.paint_signin_logos("done");
			title(__("Connected to {0}", [doc.qbo_company_name || ""]));
			meta([env, doc.country_name || doc.country, doc.home_currency].filter(Boolean).join(" · "));
			return;
		}
		// The profile read runs in a short job after the return. Its event, or a poll, reads the
		// state again; only this part changes.
		this.paint_signin_logos("busy");
		title(__("Reading your QuickBooks company…"));
		$text.append(frappe.ui.skeleton({ width: "240px", height: "14px" }));
		this.$connected = $state;
		this.profile_tries = (this.profile_tries || 0) + 1;
		if (this.profile_tries <= 24) this.poll(() => this.refresh_connect(), 5000);
		else {
			// The read runs in a background job. After two minutes, the job is not running.
			$state.empty();
			this.paint_signin_logos("error");
			const $t = $('<div class="qbs-box-text"></div>').appendTo($state);
			$('<div class="qbs-box-title"></div>').text(__("ERPNext could not read your QuickBooks company")).appendTo($t);
			$('<div class="qbs-box-meta"></div>').text(__("The background job did not answer. Make sure the background workers run, then try again.")).appendTo($t);
			$state.append(frappe.ui.button({ label: __("Try again"), variant: "outline", onclick: () => this.read_profile_again() }));
			this.set_gate(__("Click Try again to read your QuickBooks company."));
		}
	}

	// QuickBooks gave tokens, but the return from Intuit failed before it stored the realm: the
	// tokens commit on their own (token_store.py). No company can be read without the realm.
	signin_unfinished(doc) {
		return doc.status === "Connected" && !doc.realm_id;
	}

	refresh_connect() {
		return this.read_state()
			.then((state) => {
				if (this.cur !== "connect" || !this.$connected) return;
				this.state = { ...state, companies: this.state.companies };
				const doc = this.doc();
				this.render_connected(this.$connected, doc, doc.environment);
				if (doc.home_currency || doc.last_error) this.profile_tries = 0;
			})
			.catch(() => {});
	}

	read_profile_again() {
		this.profile_tries = 0;
		return this.call("read_profile", { connection: this.connection })
			.then(() => this.load("connect"))
			.catch(() => this.load("connect"));
	}

	// Intuit uses the saved keys of the Intuit app screen. Intuit opens in a new tab, and this screen
	// reads the result when that tab ends the sign-in. The tab opens before the call, because a
	// browser blocks a tab that opens after a wait. When the browser blocks it, this tab goes to Intuit.
	connect(doc) {
		const tab = window.open("", "_blank");
		if (tab) tab.opener = null;
		return this.call("connect_url", { connection: doc.name, environment: doc.environment, client_id: doc.client_id, client_secret: null, new_tab: !!tab })
			.then((r) => {
				this.connection = r.connection;
				if (!r.url) return tab && tab.close();
				if (!tab) {
					window.location.href = r.url;
					return;
				}
				tab.location.href = r.url;
				frappe.ui.toast({ message: __("Sign in to Intuit in the new tab. This screen shows the result.") });
			})
			.catch(() => tab && tab.close());
	}

	// Set up production: a new Production connection with the settings of this test company.
	open_production(doc) {
		const dialog = new frappe.ui.Dialog({
			title: __("Set up production"),
			fields: [
				{ fieldtype: "HTML", fieldname: "intro" },
				{ fieldtype: "Data", fieldname: "company_name", label: __("New ERPNext company"), reqd: 1, description: __("Made on the Company screen.") },
			],
			primary_action_label: __("Continue"),
			primary_action: ({ company_name }) => {
				this.call("copy_to_production", { connection: doc.name, company_name })
					.then((r) => {
						dialog.hide();
						this.connection = r.connection;
						this.env = "Production";
						this.cur = "app";
						return this.load("app");
					})
					.catch(() => {});
			},
		});
		const $intro = dialog.fields_dict.intro.$wrapper;
		$('<p class="qbs-fieldnote"></p>').text(__("Your sandbox stays as it is. Production gets its own connection.")).appendTo($intro);
		const $cols = $('<div class="qbs-copy-cols"></div>').appendTo($intro);
		const col = (icon, title, items) => {
			const $col = $('<div class="qbs-copy-col"></div>').appendTo($cols);
			$('<div class="qbs-copy-title"></div>').append(frappe.utils.icon(icon, "sm"), $("<span></span>").text(title)).appendTo($col);
			items.forEach((item) => $('<div class="qbs-copy-item"></div>').text(item).appendTo($col));
		};
		col("copy-check", __("Copied"), [__("Tax mapping"), __("Sync direction"), __("Custom fields")]);
		col("sparkles", __("Set up fresh"), [__("Production keys"), __("ERPNext company"), __("Your real data")]);
		dialog.show();
	}

	// A saved secret shows as a mask in the empty field; an empty field keeps it. The strength
	// meter is off: it is for user passwords, and it sends each key press to the server.
	secret_control($parent, df, hint) {
		const control = this.control($parent, { fieldtype: "Password", ...df, placeholder: hint ? `••••••••${hint.slice(-4)}` : "" });
		control.disable_password_checks();
		control.$input.attr("autocomplete", "new-password");
		return control;
	}

	// ------------------------------------------------------------ Company

	render_company() {
		const doc = this.doc();
		const company = doc.migration_started ? this.render_company_fixed(doc) : this.render_company_choice(doc);
		this.save_step = () => this.call("save_company", { connection: this.connection, ...company() }).then(() => "sync");
	}

	render_company_choice(doc) {
		const path = this.toggle_buttons(
			this.$body,
			[
				{ label: __("Create a new company"), value: "New Company" },
				{ label: __("Use an existing one"), value: "Existing Company" },
			],
			doc.company_path || "New Company",
			() => show_path_fields()
		);
		const $fields = $('<div class="qbs-company-fields"></div>').appendTo(this.$body);
		const currency = doc.home_currency || "";
		const name = this.control($fields, { fieldtype: "Data", label: __("Company name"), fieldname: "company_name", description: __("In {0}, with the QuickBooks chart of accounts.", [currency]) }, doc.company || doc.new_company_name || doc.qbo_company_name);
		const existing = this.existing_company_control($fields, doc);
		const show_path_fields = () => {
			const is_new = path.get_value() !== "Existing Company";
			name.$wrapper.toggle(is_new);
			existing.$wrapper.toggle(!is_new);
		};
		show_path_fields();
		return () => ({ path: path.get_value(), company: existing.get_value(), company_name: name.get_value() });
	}

	// The picker offers only the companies that the save accepts: the QuickBooks currency, and no
	// link to another QuickBooks company. The server keeps the same checks.
	existing_company_control($parent, doc) {
		const others = (this.state.connections || []).filter((c) => c.name !== doc.name && c.company).map((c) => c.company);
		const filters = { default_currency: doc.home_currency };
		if (others.length) filters.name = ["not in", others];
		return this.control(
			$parent,
			{
				fieldtype: "Link",
				label: __("Company"),
				fieldname: "company",
				options: "Company",
				get_query: () => ({ filters }),
				description: __("Only companies in {0} show.", [doc.home_currency]),
			},
			doc.company
		);
	}

	// ------------------------------------------------------------ After the move

	render_sync() {
		const doc = this.doc();
		const directions = qbs_radio_cards(this.$body, {
			label: __("Where will your team work after the move?"),
			css_class: "qbs-radio-list",
			value: doc.direction || "qb",
			options: [
				{ value: "qb", visual: () => qbs_logos("arrow-right"), title: __("Sync QuickBooks to ERPNext"), description: __("Keep working in QuickBooks.") },
				{ value: "both", visual: () => qbs_logos("arrow-left-right"), title: __("Sync both ways"), description: __("Work in either system.") },
				{ value: "none", visual: () => qbs_logos("minus"), title: __("No sync"), description: __("Work only in ERPNext.") },
			],
			on_change: () => paint(),
		});

		const $settings = $('<div class="qbs-sync-settings"></div>').appendTo(this.$body);
		// No choice of speed (owner decision of 14 Dec 2026): the webhook verifier token on the Intuit
		// app screen sets it.

		const $more = this.disclosure($settings, __("More options"));
		const options = this.state.sync_options || {};
		const rule = (field, label) => this.control($more, { fieldtype: "Select", fieldname: field, label, options: (options[field] || []).map((o) => ({ label: __(o), value: o })) }, doc[field]);
		const conflict = rule("conflict_rule", __("When both systems change a record"));
		const edit = rule("edit_rule", __("When a synced document changes in QuickBooks"));

		const paint = () => {
			const dir = directions.get_value();
			$settings.toggle(dir !== "none");
			conflict.$wrapper.toggle(dir === "both");
		};
		paint();
		this.save_step = () => {
			const sync = {
				direction: directions.get_value(),
				rules: { conflict_rule: conflict.get_value(), edit_rule: edit.get_value() },
			};
			return this.call("save_sync", { connection: this.connection, sync }).then(() => "history");
		};
	}
}

// After the move starts, the company stays fixed: the screen shows it as one card, and a lock note
// says why it cannot change.
QuickBooksSetupFirstSteps.prototype.render_company_fixed = function (doc) {
	const $card = qbs_box(this.$body, { css_class: "qbs-company-card" });
	const $head = $('<div class="qbs-company-box"></div>').appendTo($card);
	$head.append(frappe.ui.avatar({ image: "/assets/erpnext/images/erpnext-logo.svg", label: "ERPNext", size: "xl", shape: "square" }));
	const $text = $('<div class="qbs-box-text"></div>').appendTo($head);
	$('<div class="qbs-box-title"></div>').text(doc.company || "").appendTo($text);
	$('<div class="qbs-box-meta"></div>').text(doc.company_path === "Existing Company" ? __("An existing company") : __("Made by this setup")).appendTo($text);
	if (doc.company) $head.append(frappe.ui.button({ label: __("Open"), icon_right: "arrow-up-right", variant: "subtle", onclick: () => frappe.set_route("Form", "Company", doc.company) }));

	// The facts of the company, read from its record: they fill the card while they load.
	const $facts = $('<dl class="qbs-company-facts"></dl>').appendTo($card);
	const fact = (label) => {
		const $dd = $("<dd></dd>").append(frappe.ui.skeleton({ width: "64px", height: "16px" }));
		$("<div></div>").append($("<dt></dt>").text(label), $dd).appendTo($facts);
		return $dd;
	};
	const facts = { country: fact(__("Country")), currency: fact(__("Currency")), abbr: fact(__("Abbreviation")), accounts: fact(__("Accounts")) };
	if (doc.company) {
		Promise.all([
			frappe.db.get_value("Company", doc.company, ["country", "default_currency", "abbr"]),
			frappe.db.count("Account", { filters: { company: doc.company, is_group: 0 } }),
		])
			.then(([r, accounts]) => {
				const c = (r && r.message) || {};
				facts.country.text(c.country || "—");
				facts.currency.text(c.default_currency || doc.home_currency || "—");
				facts.abbr.text(c.abbr || "—");
				facts.accounts.text(format_number(accounts || 0, null, 0));
			})
			.catch(() => Object.values(facts).forEach(($dd) => $dd.text("—")));
	}

	this.locked_mark(this.$body, __("The company cannot change, because data started moving into it."));
	return () => ({ path: doc.company_path || "New Company", company: doc.company, company_name: doc.company });
};

qbs_add_steps(QuickBooksSetupFirstSteps);
