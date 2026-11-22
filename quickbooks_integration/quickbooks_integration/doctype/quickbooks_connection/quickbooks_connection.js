// QuickBooks Connection form: status, secret hints, and the connection actions.

const STATUS_COLORS = {
	"Not Connected": "gray",
	Connected: "green",
	"Reconnect Needed": "red",
	Disconnected: "orange",
};

frappe.ui.form.on("QuickBooks Connection", {
	refresh(frm) {
		frm.trigger("show_status");
		frm.trigger("show_intro");
		frm.trigger("show_secret_hints");
		frm.trigger("add_buttons");
	},

	show_status(frm) {
		if (frm.is_new()) return;
		const status = frm.doc.status || "Not Connected";
		frm.page.set_indicator(__(status), STATUS_COLORS[status]);
	},

	show_intro(frm) {
		const route = frm.is_new() ? "/desk/quickbooks/quickbooks-setup" : `/desk/quickbooks/quickbooks-setup?connection=${encodeURIComponent(frm.doc.name)}`;
		const wizard = `<a href="${route}">${__("QuickBooks Setup")}</a>`;
		if (frm.is_new()) {
			frm.set_intro(__("The guided setup at {0} walks through connect, company, dates, readiness, and mapping.", [wizard]), "blue");
		} else if (frm.doc.status === "Reconnect Needed") {
			frm.set_intro(__("QuickBooks refused the stored token. Use Connect to QuickBooks to give consent again."), "red");
		} else if (frm.doc.status !== "Connected") {
			frm.set_intro(__("Add the redirect URI to the Intuit app, then use Connect to QuickBooks, or continue in {0}.", [wizard]), "blue");
		} else if (frm.doc.paused) {
			frm.set_intro(__("This connection is paused. No job runs until you resume it."), "orange");
		} else {
			frm.set_intro(__("Continue the guided setup at {0}.", [wizard]), "blue");
		}
	},

	show_secret_hints(frm) {
		if (frm.is_new()) return;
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
	},
});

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

function start_connect(frm) {
	if (!require_saved(frm)) return;
	frm.call({ method: "get_connect_url", doc: frm.doc, freeze: true, freeze_message: __("Opening Intuit...") }).then((r) => {
		if (!r.message) return;
		window.location.href = r.message;
	});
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
	frappe.confirm(__("Disconnect from QuickBooks? The stored tokens are removed and sync stops."), () => {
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
