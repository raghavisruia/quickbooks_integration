// QuickBooks status badge on a synced document form (SPEC 8). A badge in the sidebar with a hover
// card (status, reason, last synced), and a "QuickBooks" button group: Retry, Open in QuickBooks,
// View Log. Loaded through doctype_js for each synced doctype.

const QBS_BADGE_METHOD = "quickbooks_migrate_sync.api.document_sync";
const QBS_BADGE_THEME = { Synced: "green", Failed: "red", "In Review": "orange", Conflict: "red", Excluded: "gray", Queued: "blue" };

frappe.provide("quickbooks_migrate_sync");

quickbooks_migrate_sync.form_badge = async function (frm) {
	$(frm.page.sidebar).find(".qbs-sync-badge").remove();
	if (frm.is_new() || !frm.doc.qbo_connection) return;
	const sync = await frappe.xcall(`${QBS_BADGE_METHOD}.get_document_sync`, { doctype: frm.doctype, name: frm.doc.name });
	if (!sync) return;
	const no_retry = sync.status === "Failed" ? __("A QuickBooks Manager can retry.") : __("Only a failed record can be tried again.");
	const view_log = () => frappe.set_route("List", "QuickBooks API Log", { connection: sync.connection, entity: sync.qbo_entity });
	const retry = async () => {
		await frappe.xcall(`${QBS_BADGE_METHOD}.retry_document`, { doctype: frm.doctype, name: frm.doc.name });
		frappe.ui.toast({ message: __("The record was tried again.") });
		frm.reload_doc();
	};
	const $holder = $('<div class="qbs-sync-badge sidebar-section"></div>').prependTo($(frm.page.sidebar));
	const $badge = frappe.ui.badge({ label: __("QuickBooks: {0}", [__(sync.status)]), theme: QBS_BADGE_THEME[sync.status] || "gray" });
	$holder.append($badge);
	frappe.ui.hover_card($badge, {
		side: "right",
		content: () => {
			const $card = $('<div class="qbs-sync-card"></div>');
			$("<div></div>").text(__("Status: {0}", [__(sync.status)])).appendTo($card);
			if (sync.reason) $('<div class="text-muted"></div>').text(sync.reason).appendTo($card);
			if (sync.last_synced) $('<div class="text-muted"></div>').text(__("Last synced: {0}", [frappe.datetime.str_to_user(sync.last_synced)])).appendTo($card);
			// SPEC 8: the card has the actions too.
			const $actions = $('<div class="qbs-sync-card-actions"></div>').appendTo($card);
			$actions.append(frappe.ui.button({ label: __("Open in QuickBooks"), size: "xs", href: sync.qbo_url }));
			$actions.append(frappe.ui.button({ label: __("View Log"), size: "xs", onclick: () => view_log() }));
			// Rule 4.4.6: Retry stays visible; it is disabled with the reason when it cannot run.
			$actions.append(frappe.ui.button({ label: __("Retry"), size: "xs", onclick: () => retry(), disabled: !sync.can_retry, tooltip: sync.can_retry ? undefined : no_retry }));
			return $card;
		},
	});
	const group = __("QuickBooks");
	frm.add_custom_button(__("Open in QuickBooks"), () => window.open(sync.qbo_url, "_blank", "noopener"), group);
	frm.add_custom_button(__("View Log"), () => view_log(), group);
	const $retry = frm.add_custom_button(__("Retry"), () => sync.can_retry && retry(), group);
	// A grouped button is a link in a menu: the class shows it disabled, and the handler checks too.
	if (!sync.can_retry) $retry.addClass("disabled").attr({ title: no_retry, "aria-disabled": "true" });
};

// doctype_js loads this file once for each doctype, so the handlers register one time only.
if (!quickbooks_migrate_sync.form_badge_ready) {
	quickbooks_migrate_sync.form_badge_ready = true;
	for (const doctype of ["Sales Invoice", "Payment Entry", "Quotation", "Purchase Invoice", "Purchase Order", "Journal Entry", "Stock Reconciliation"]) {
		frappe.ui.form.on(doctype, { refresh: (frm) => quickbooks_migrate_sync.form_badge(frm) });
	}
}
