// The QuickBooks status row on a document form (SPEC Phase 12, wireframe W10).
// One sidebar row after the meta details: the QuickBooks logo, the muted caption "QuickBooks", and
// a status badge on the right. A hover card on the badge gives the reason, or "Synced {time}",
// with one link. The "QuickBooks" toolbar group keeps Retry and View Log. The realtime event
// qbo_document_sync_update repaints the row without a reload. Loaded through doctype_js.

const QBS_SYNC_METHOD = "quickbooks_integration.api.document_sync";
const QBS_SYNC_EVENT = "qbo_document_sync_update";
const QBS_LOGO = "/assets/quickbooks_integration/images/quickbooks-logo.svg";

frappe.provide("quickbooks_integration");

// Each form has its own sidebar, and the desk keeps old forms in the page, hidden. So the row
// goes into the sidebar of this form only (round 1 of phase 12).
quickbooks_integration.remove_sync_row = function (frm) {
	$(frm.page.sidebar).find(".qbs-sync-row-section").remove();
};

quickbooks_integration.render_sync_row = async function (frm) {
	quickbooks_integration.remove_sync_row(frm);
	if (frm.is_new()) return;
	// The realtime handler repaints this form (window.cur_frm can point to another form).
	quickbooks_integration.sync_frm = frm;
	const docname = frm.doc.name;
	const sync = await frappe.xcall(`${QBS_SYNC_METHOD}.get_document_sync`, { doctype: frm.doctype, name: docname });
	// A late answer for another document draws nothing.
	if (!sync || frm.doc.name !== docname) return;
	quickbooks_integration.remove_sync_row(frm);

	const $section = $(`
		<div class="sidebar-section qbs-sync-row-section border-bottom">
			<div class="qbs-sync-row" style="display: flex; align-items: center; justify-content: space-between; gap: 8px;">
				<div style="display: flex; align-items: center; gap: 6px;">
					<img class="qbs-sync-logo" src="${QBS_LOGO}" alt="" width="20" height="20">
					<span class="qbs-sync-caption text-muted" style="font-weight: 600;">${__("QuickBooks")}</span>
				</div>
			</div>
		</div>
	`);
	const $badge = frappe.ui.badge({ label: sync.label, theme: sync.theme });
	$section.find(".qbs-sync-row").append($badge);
	$(frm.page.sidebar).find(".sidebar-meta-details").first().after($section);

	const text = sync.last_synced ? __("Synced {0}", [frappe.datetime.prettyDate(sync.last_synced)]) : sync.text;
	if (text || sync.link) {
		$badge.css("cursor", "pointer");
		frappe.ui.hover_card($badge, {
			side: "bottom",
			align: "end",
			open_delay: 200,
			close_delay: 150,
			content: () => quickbooks_integration.sync_card(text, sync.link, sync.can_retry ? () => quickbooks_integration.retry_sync(frm) : null),
		});
	}
	quickbooks_integration.add_sync_buttons(frm, sync);
};

// The hover card: one sentence and one link. The reason comes from QuickBooks or ERPNext, so it
// is text, never HTML.
quickbooks_integration.sync_card = function (text, link, retry) {
	const $card = $('<div class="qbs-sync-card" style="display: flex; flex-direction: column; gap: 6px; max-width: 280px;"></div>');
	if (text) $("<div></div>").text(text).appendTo($card);
	if (link) {
		const $a = $('<a class="qbs-sync-card-link"></a>').attr("href", link.url).text(`${link.label} →`);
		if (link.external) $a.attr({ target: "_blank", rel: "noopener noreferrer" });
		$card.append($a);
	}
	// A failed record that the user may retry: the card offers Retry too (phase 12 follow-up 5).
	if (retry) {
		$('<a href="#" class="qbs-sync-card-link"></a>')
			.text(`${__("Retry")} →`)
			.on("click", (e) => {
				e.preventDefault();
				retry();
			})
			.appendTo($card);
	}
	return $card;
};

quickbooks_integration.retry_sync = async function (frm) {
	await frappe.xcall(`${QBS_SYNC_METHOD}.retry_document`, { doctype: frm.doctype, name: frm.doc.name });
	frappe.ui.toast({ message: __("QuickBooks tries the record again.") });
};

quickbooks_integration.add_sync_buttons = function (frm, sync) {
	if (!sync.connection) return;
	const group = __("QuickBooks");
	frm.remove_custom_button(__("Retry"), group);
	frm.remove_custom_button(__("View Log"), group);
	const view_log = () => frappe.set_route("List", "QuickBooks API Log", { connection: sync.connection, entity: sync.qbo_entity });
	// The retry runs as a job; the realtime event repaints the row when it ends.
	const retry = () => quickbooks_integration.retry_sync(frm);
	const $retry = frm.add_custom_button(__("Retry"), () => sync.can_retry && retry(), group);
	// A disabled control stays visible and says why (SPEC 4.4 rule 6).
	if (!sync.can_retry) {
		const reason = sync.status === "Failed" ? __("A QuickBooks Manager can try again.") : __("Only a failed record can be tried again.");
		$retry.addClass("disabled").attr({ title: reason, "aria-disabled": "true" });
	}
	frm.add_custom_button(__("View Log"), () => view_log(), group);
};

// doctype_js loads this file once for each doctype, so the handlers register one time only.
if (!quickbooks_integration.sync_row_ready) {
	quickbooks_integration.sync_row_ready = true;
	for (const doctype of ["Sales Invoice", "Payment Entry", "Quotation", "Purchase Invoice", "Purchase Order", "Journal Entry", "Stock Reconciliation"]) {
		frappe.ui.form.on(doctype, { refresh: (frm) => quickbooks_integration.render_sync_row(frm) });
	}
	// A job changed the status: repaint the row of the open form (P12-S05).
	frappe.realtime.on(QBS_SYNC_EVENT, (data) => {
		const frm = quickbooks_integration.sync_frm;
		const on_form = frappe.get_route()[0] === "Form";
		if (frm && data && on_form && frm.doctype === data.doctype && frm.doc.name === data.name) quickbooks_integration.render_sync_row(frm);
	});
}
