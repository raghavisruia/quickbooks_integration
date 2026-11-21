// QuickBooks Connection form. Phase 1: status, secret hints, and the Connect action.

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
		frm.page.set_indicator(__(frm.doc.status), STATUS_COLORS[frm.doc.status] || "gray");
	},

	show_intro(frm) {
		if (frm.is_new()) {
			frm.set_intro(
				__("Enter the Intuit app keys, save, then use Connect to QuickBooks."),
				"blue"
			);
			return;
		}
		if (frm.doc.status === "Reconnect Needed") {
			frm.set_intro(
				__("QuickBooks refused the stored token. Use Connect to QuickBooks to give consent again."),
				"red"
			);
		} else if (frm.doc.status !== "Connected") {
			frm.set_intro(
				__("Add the redirect URI to the Intuit app, then use Connect to QuickBooks."),
				"blue"
			);
		} else {
			frm.set_intro("");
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
		if (frm.is_new()) return;
		const group = __("QuickBooks");
		const connect_label =
			frm.doc.status === "Connected" ? __("Reconnect to QuickBooks") : __("Connect to QuickBooks");
		const connect = frm.add_custom_button(connect_label, () => start_connect(frm), group);
		if (frm.is_dirty()) {
			connect.prop("disabled", true).attr("title", __("Save the form before you connect."));
		}
	},
});

function set_hint(frm, fieldname, hint) {
	const text = hint ? __("Stored value ends with {0}.", [hint.slice(-4)]) : __("No value stored.");
	frm.set_df_property(fieldname, "description", text);
}

function start_connect(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint({
			title: __("Unsaved Changes"),
			message: __("The form has unsaved changes, so save it before you connect."),
			indicator: "red",
		});
		return;
	}
	frm.call({ method: "get_connect_url", doc: frm.doc, freeze: true, freeze_message: __("Opening Intuit...") }).then(
		(r) => {
			if (!r.message) return;
			frappe.ui.toast({ message: __("Give consent in Intuit. This page refreshes after the redirect.") });
			window.location.href = r.message;
		}
	);
}
