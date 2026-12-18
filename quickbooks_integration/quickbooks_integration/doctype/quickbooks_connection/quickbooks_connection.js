// QuickBooks Connection form: status, secret hints, and the connection actions.

const STATUS_COLORS = {
	"Not Connected": "gray",
	Connected: "green",
	"Reconnect Needed": "red",
	Disconnected: "orange",
};
// The Intuit tab sends this when the sign-in ends (SIGNIN_CHANNEL in api/oauth.py).
const SIGNIN_CHANNEL = "quickbooks_signin";

frappe.ui.form.on("QuickBooks Connection", {
	// Before the first render of this document, so the controls draw their help without the line.
	onload(frm) {
		hide_repeated_time_zones(frm);
		watch_signin(frm);
	},

	refresh(frm) {
		frm.trigger("show_status");
		frm.trigger("show_intro");
		frm.trigger("show_secret_hints");
		frm.trigger("show_redirect_uri");
		frm.trigger("show_features");
		frm.trigger("show_call_budget");
		frm.trigger("add_buttons");
	},

	monthly_call_budget(frm) {
		frm.trigger("show_call_budget");
	},

	// The URI must be copied exactly into the Intuit portal: monospace, broken only between
	// characters of the URI, with a copy button.
	show_redirect_uri(frm) {
		const field = frm.fields_dict.redirect_uri_html;
		if (!field) return;
		const uri = frm.doc.redirect_uri;
		if (!uri) return field.$wrapper.empty();
		const $box = $(`
			<div class="form-group">
				<div class="clearfix"><label class="control-label">${__("Redirect URI")}</label></div>
				<div class="qbo-uri-box" style="display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px; border-radius: var(--radius-sm, 6px); background: var(--surface-gray-2, var(--control-bg));">
					<code class="qbo-uri" style="flex: 1; min-width: 0; padding: 0; background: none; color: var(--ink-gray-8); font-size: var(--text-sm, 13px); line-height: 20px; overflow-wrap: anywhere;"></code>
				</div>
				<p class="help-box small text-extra-muted">${__("Add this URI to the Intuit app before you connect.")}</p>
			</div>
		`);
		$box.find(".qbo-uri").text(uri);
		const $copy = frappe.ui.button({
			icon: "copy",
			size: "sm",
			variant: "ghost",
			tooltip: __("Copy"),
			onclick: () => frappe.utils.copy_to_clipboard(uri),
		});
		$box.find(".qbo-uri-box").append($copy);
		field.$wrapper.empty().append($box);
	},

	// The features that QuickBooks reported for this company, as on/off badges, not raw JSON.
	show_features(frm) {
		const field = frm.fields_dict.enabled_features_html;
		if (!field) return;
		field.$wrapper.empty();
		let features;
		try {
			features = JSON.parse(frm.doc.enabled_features || "null");
		} catch (e) {
			features = null;
		}
		if (!features || typeof features !== "object") return;
		field.$wrapper.append(features_html(features));
	},

	// An Int input shows no digit grouping, so the description says the number in the format of the user.
	show_call_budget(frm) {
		const budget = cint(frm.doc.monthly_call_budget);
		const text = budget > 0 ? __("{0} calls a month.", [format_number(budget, null, 0)]) : "";
		frm.set_df_property("monthly_call_budget", "description", text);
	},

	show_status(frm) {
		if (frm.is_new()) return;
		const status = frm.doc.status || "Not Connected";
		frm.page.set_indicator(__(status), STATUS_COLORS[status]);
	},

	// One intro for the state of the connection, with the one next step. A step that needs a
	// button of the QuickBooks group goes only to a user who sees that group.
	show_intro(frm) {
		const [message, color] = intro_for(frm);
		frm.set_intro(intro_html(message), color);
	},

	// The hints show only to a user who can change the secrets; the server gives a reader none.
	show_secret_hints(frm) {
		if (frm.is_new() || !frm.has_perm("write")) return;
		frm.call({ method: "get_secret_hints", doc: frm.doc }).then((r) => {
			const hints = r.message || {};
			set_hint(frm, "client_secret", hints.client_secret);
			set_hint(frm, "webhook_verifier_token", hints.webhook_verifier_token);
		});
	},

	add_buttons(frm) {
		// Every action writes, so a reader sees none of them.
		if (frm.is_new() || !frm.has_perm("write")) return;
		const group = __("QuickBooks");
		// A refresh can run twice, and a label changes with the state. Remove every label
		// first, so each add returns its button and no stale label stays in the group.
		["Connect to QuickBooks", "Reconnect to QuickBooks", "Test Connection", "Pause", "Resume", "Sync Now", "Disconnect"].forEach((label) => frm.remove_custom_button(__(label), group));
		const add = (label, fn) => frm.add_custom_button(label, fn, group);
		const connected = frm.doc.status === "Connected";
		// A group item is a link, so a disabled state does not hold. Each handler checks for
		// unsaved changes instead (require_saved).
		add(connected ? __("Reconnect to QuickBooks") : __("Connect to QuickBooks"), () => start_connect(frm));
		add(__("Test Connection"), () => test_connection(frm));
		add(frm.doc.paused ? __("Resume") : __("Pause"), () => set_paused(frm, frm.doc.paused ? 0 : 1));
		add(__("Sync Now"), () =>
			frm.call("sync_now").then((r) => {
				const result = r.message || {};
				if (result.reason) frappe.msgprint({ title: __("No Poll"), message: frappe.utils.escape_html(result.reason), indicator: "orange" });
				else frappe.ui.toast({ message: __("ERPNext checks QuickBooks now. The QuickBooks Sync page shows the result.") });
			})
		);
		if (["Connected", "Reconnect Needed"].includes(frm.doc.status)) add(__("Disconnect"), () => disconnect(frm));
		frm.remove_custom_button(__("Import Supplier Tax IDs"), group);
		if (frm.doc.status === "Connected" && frm.doc.company) add(__("Import Supplier Tax IDs"), () => import_tax_ids(frm));
	},
});

// QuickBooks masks each tax ID in its API. The Vendor Contact List report shows them in full, so
// the user exports it and uploads it here. The server checks the last four digits of each row.
function import_tax_ids(frm) {
	const method = "quickbooks_integration.setup.tax_ids";
	frappe.call({ method: `${method}.tax_id_status`, args: { connection: frm.doc.name } }).then((r) => {
		const status = r.message || {};
		const missing = status.missing || 0;
		const dialog = new frappe.ui.Dialog({
			title: __("Import Supplier Tax IDs"),
			fields: [
				{
					fieldtype: "HTML",
					options: `<p>${__("QuickBooks has a tax ID for {0} suppliers. {1} of them have no tax ID in ERPNext.", [(status.rows || []).length, missing])}</p>
						<ol>
							<li><a href="${status.report_url}" target="_blank" rel="noopener">${__("Open the Vendor Contact List in QuickBooks")}</a></li>
							<li>${__("Click Customize, add the column Tax ID, and run the report.")}</li>
							<li>${__("Export it as CSV or Excel, then attach the file here.")}</li>
						</ol>
						<p class="text-muted small">${__("ERPNext checks the last four digits of each tax ID against QuickBooks, and does not keep the file.")}</p>`,
				},
				{ fieldtype: "Attach", fieldname: "file_url", label: __("Vendor Contact List"), reqd: 1 },
			],
			primary_action_label: __("Import"),
			primary_action(values) {
				dialog.hide();
				frappe
					.call({ method: `${method}.import_tax_ids`, args: { connection: frm.doc.name, file_url: values.file_url }, freeze: true })
					.then((res) => show_tax_id_results(res.message || {}));
			},
		});
		dialog.show();
	});
}

function show_tax_id_results(result) {
	const rows = (result.results || [])
		.map(
			(row) =>
				`<tr><td>${frappe.utils.escape_html(row.vendor)}</td><td>${frappe.utils.escape_html(row.tax_id || "")}</td><td>${__(row.status)}</td><td>${frappe.utils.escape_html(row.note || row.supplier || "")}</td></tr>`
		)
		.join("");
	frappe.msgprint({
		title: __("{0} tax IDs imported", [result.applied || 0]),
		message: `<table class="table table-bordered small"><thead><tr><th>${__("Vendor")}</th><th>${__("Tax ID")}</th><th>${__("Result")}</th><th>${__("Note")}</th></tr></thead><tbody>${rows}</tbody></table>`,
		wide: true,
	});
}

// The intro sets the text and the colour of the message; the desk draws its close button over the
// right end of the text, so the text keeps clear of it.
function intro_html(message) {
	return message ? `<div style="padding-right: var(--padding-md, 16px);">${message}</div>` : message;
}

// The words of the intro and its color. A link to the guided setup ends in "→", outside the
// translated text, and goes only to a user who can open that page (the same roles that can write
// the connection). "Review" when setup is done: the setup page then opens on the summary. The link
// is bold and underlined in the colour of the message, so it does not read as plain text, and it
// does not wrap, so the arrow stays with its words.
function intro_for(frm) {
	const doc = frm.doc;
	const writer = frm.has_perm("write");
	// `step` opens that step of the setup page, for example "connect" for a fix that needs consent.
	const setup = (label, step) => {
		if (!writer) return "";
		const query = frm.is_new() ? "" : `?connection=${encodeURIComponent(doc.name)}${step ? `&step=${step}` : ""}`;
		return ` <a href="/desk/quickbooks/quickbooks-setup${query}" style="color: inherit; font-weight: 600; text-decoration: underline; text-underline-offset: 2px; white-space: nowrap;">${label} →</a>`;
	};
	if (frm.is_new()) return [__("Add a QuickBooks company in the guided setup.") + setup(__("Go to guided setup")), "blue"];
	if (doc.status === "Reconnect Needed") {
		if (!writer) return [`${__("QuickBooks refused the stored sign-in, so no job runs.")} ${__("A QuickBooks Manager can connect it again.")}`, "red"];
		return [__("QuickBooks refused the stored sign-in, so no job runs.") + setup(__("Connect again"), "connect"), "red"];
	}
	if (doc.status !== "Connected") {
		// The reason of the last failed sign-in, for example after the return from Intuit.
		if (doc.last_error) return [frappe.utils.escape_html(doc.last_error) + setup(__("Connect again"), "connect"), "orange"];
		return [__("This connection is not connected to QuickBooks.") + setup(__("Connect to QuickBooks"), "connect"), "blue"];
	}
	if (doc.paused) {
		const fix = writer ? __("Click QuickBooks > Resume to run the jobs again.") : __("A QuickBooks Manager can resume it.");
		return [`${__("This connection is paused, so no job runs.")} ${fix}`, "orange"];
	}
	if (doc.setup_complete) return [__("QuickBooks Integration is set up.") + setup(__("Review configuration")), "green"];
	return [__("The guided setup of this connection is not finished.") + setup(__("Continue the guided setup")), "blue"];
}

// The desk adds the time zone under each Datetime field. When the user and the site share the time
// zone, that line says nothing new, and on the read-only times of this form it repeats under each
// one, or reads as part of the field's own sentence. A user in another time zone keeps it.
function hide_repeated_time_zones(frm) {
	if (!frappe.datetime.is_system_time_zone()) return;
	frm.meta.fields.forEach((df) => {
		if (df.fieldtype !== "Datetime" || !df.read_only) return;
		// The form draws each field from its copy of the field for this document.
		const copy = frappe.meta.get_docfield(frm.doctype, df.fieldname, frm.docname);
		if (copy) copy.hide_timezone = 1;
	});
}

const QBC_FEATURE_LABELS = {
	sales_tax: __("Sales tax"),
	inventory: __("Inventory"),
	item_categories: __("Item categories"),
	payroll: __("Payroll"),
	multi_currency: __("Multi-currency"),
	class_tracking: __("Class tracking"),
	department_tracking: __("Location tracking"),
};

function feature_label(key) {
	return QBC_FEATURE_LABELS[key] || frappe.utils.to_title_case(key.replace(/_/g, " "));
}

// On first, then off: green badges for what the company uses, gray for the rest. The other facts
// follow as label and value rows.
function features_html(features) {
	const flags = Object.entries(features).filter(([, value]) => typeof value === "boolean");
	const badges = (on) =>
		flags
			.filter(([, value]) => value === on)
			.map(([key]) => frappe.ui.badge.html({ label: feature_label(key), theme: on ? "green" : "gray" }))
			.join("");
	const facts = [];
	if ("fiscal_year_start_month" in features) facts.push([__("Fiscal year starts in"), features.fiscal_year_start_month ? __(features.fiscal_year_start_month) : "—"]);
	if ("book_close_date" in features) facts.push([__("Books closed until"), features.book_close_date ? frappe.datetime.str_to_user(features.book_close_date) : __("Not set")]);
	if (Array.isArray(features.custom_fields)) facts.push([__("Custom fields"), String(features.custom_fields.length)]);
	const row = (label, content) => `
		<div style="display: flex; gap: 8px; align-items: baseline;">
			<span class="text-muted" style="flex: 0 0 136px;">${frappe.utils.escape_html(label)}</span>
			<span style="display: flex; flex-wrap: wrap; gap: 4px; min-width: 0;">${content}</span>
		</div>`;
	return `
		<div class="form-group">
			<div class="clearfix"><label class="control-label">${__("Enabled QuickBooks Features")}</label></div>
			<div style="display: flex; flex-direction: column; gap: 8px; font-size: var(--text-sm, 13px);">
				${row(__("On"), badges(true) || "—")}
				${row(__("Off"), badges(false) || "—")}
				${facts.map(([label, value]) => row(label, frappe.utils.escape_html(value))).join("")}
			</div>
		</div>`;
}

function set_hint(frm, fieldname, hint) {
	const text = hint ? __("Stored value ends with {0}.", [hint.slice(-4)]) : __("No value stored.");
	frm.set_df_property(fieldname, "description", text);
}

// The actions work on the saved connection. Unsaved edits would be lost or ignored.
function require_saved(frm) {
	if (!frm.is_dirty()) return true;
	frappe.msgprint({ title: __("Unsaved Changes"), message: __("The form has unsaved changes, so save it before you use this action."), indicator: "red" });
	return false;
}

// Intuit opens in a new tab. The tab opens before the call, because a browser blocks a tab that
// opens after a wait. When the browser blocks it, this tab goes to Intuit.
function start_connect(frm) {
	if (!require_saved(frm)) return;
	const tab = window.open("", "_blank");
	if (tab) tab.opener = null;
	frm.call({ method: "get_connect_url", doc: frm.doc, args: { new_tab: !!tab }, freeze: true, freeze_message: __("Opening Intuit...") })
		.then((r) => {
			if (!r.message) return tab && tab.close();
			if (!tab) {
				window.location.href = r.message;
				return;
			}
			tab.location.href = r.message;
			frappe.show_alert({ message: __("Sign in to Intuit in the new tab. This form shows the result."), indicator: "blue" });
		})
		.catch(() => tab && tab.close());
}

// When the Intuit tab ends the sign-in, the open form of that connection reads it again. The desk
// keeps one form object for the doctype, so one channel is enough.
function watch_signin(frm) {
	if (frm.qbo_signin_channel || !window.BroadcastChannel) return;
	frm.qbo_signin_channel = new BroadcastChannel(SIGNIN_CHANNEL);
	frm.qbo_signin_channel.onmessage = ({ data }) => {
		if (data && !frm.is_new() && data.connection === frm.doc.name) frm.reload_doc();
	};
}

function test_connection(frm) {
	if (!require_saved(frm)) return;
	frm.call({ method: "test_connection", doc: frm.doc, freeze: true, freeze_message: __("Testing...") }).then((r) => {
		const res = r.message || {};
		if (res.ok) {
			frappe.ui.toast({ message: res.message, type: "success" });
		} else {
			frappe.msgprint({ title: __("Connection Test Failed"), message: frappe.utils.escape_html(res.message), indicator: "red" });
		}
		// The test can change the stored status, so the form shows the new one.
		frm.reload_doc();
	});
}

function set_paused(frm, paused) {
	if (!require_saved(frm)) return;
	frm.call({ method: "set_paused", doc: frm.doc, args: { paused }, freeze: true }).then(() => {
		frappe.ui.toast({ message: paused ? __("Connection paused") : __("Connection resumed") });
		frm.reload_doc();
	});
}

function disconnect(frm) {
	if (!require_saved(frm)) return;
	frappe.confirm(__("Disconnect from QuickBooks? The stored sign-in is removed and sync stops."), () => {
		frm.call({ method: "disconnect", doc: frm.doc, freeze: true }).then((r) => {
			if (r.message && r.message.revoked === false) {
				// The tokens are gone here, but the grant may still be active at Intuit.
				frappe.msgprint({ title: __("Revoke Not Confirmed"), message: __("Intuit did not confirm the revoke, so remove the app under Apps in QuickBooks if it is still listed."), indicator: "orange" });
			} else {
				frappe.ui.toast({ message: __("Disconnected") });
			}
			frm.reload_doc();
		});
	});
}
