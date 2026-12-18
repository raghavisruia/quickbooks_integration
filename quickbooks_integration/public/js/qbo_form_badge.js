// The QuickBooks status row on a document form (SPEC Phase 12, wireframe W10).
// One sidebar row after the meta details: the QuickBooks logo, the caption "QuickBooks", and a status
// badge on the right. The row uses the markup of the native rows below it (Assign, Attachments, Tags,
// Share), so its logo, caption, padding, and right edge sit in their lanes. The row is as tall as their
// "+" buttons, so it keeps their rhythm. A hover card on the badge gives the reason, or "Synced {time}",
// with its links. A failed record that the user may retry also gets one toolbar button. The realtime event
// qbo_document_sync_update repaints the row without a reload. Loaded through doctype_js.

const QBS_SYNC_METHOD = "quickbooks_integration.api.document_sync";
const QBS_SYNC_EVENT = "qbo_document_sync_update";
const QBS_LOGO = "/assets/quickbooks_integration/images/quickbooks-logo.svg";
// The links of the hover card use the text ink with an underline, as the hover card of the QuickBooks
// Sync page does (the blue link ink is about 3.4:1 on white). The underline takes the full colour on hover.
if (!document.getElementById("qbs-sync-card-style")) {
	$(`<style id="qbs-sync-card-style">
		.qbs-sync-card-link { color: var(--ink-gray-9); text-decoration: underline; text-decoration-color: var(--outline-gray-3); text-underline-offset: 3px; }
		.qbs-sync-card-link:hover { color: var(--ink-gray-9); text-decoration-color: currentColor; }
	</style>`).appendTo(document.head);
}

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
	// An answer that cannot be read draws no row: a guess about the sync state can be wrong.
	const sync = await frappe
		.xcall(`${QBS_SYNC_METHOD}.get_document_sync`, { doctype: frm.doctype, name: docname })
		.catch(() => null);
	// A late answer for another document draws nothing.
	if (!sync || frm.doc.name !== docname) return;
	quickbooks_integration.remove_sync_row(frm);

	const $section = $(`
		<div class="sidebar-section qbs-sync-row-section">
			<span class="form-sidebar-items qbs-sync-row" style="min-height: var(--es-bt-h, 28px);">
				<span class="form-sidebar-label">
					<img class="qbs-sync-logo" src="${QBS_LOGO}" alt="" width="16" height="16">
					<span class="qbs-sync-caption ellipsis">${__("QuickBooks")}</span>
				</span>
			</span>
		</div>
	`);
	// The "+" buttons of the native rows are square ghost buttons with a 16px icon in the middle.
	// The badge ends where those icons end, not at the edge of the button.
	const $badge = frappe.ui.badge({ label: sync.label, theme: sync.theme }).css("margin-right", "calc((var(--es-bt-h, 28px) - 16px) / 2)");
	$section.find(".qbs-sync-row").append($badge);
	$(frm.page.sidebar).find(".sidebar-meta-details").first().after($section);
	quickbooks_integration.link_qbo_id(frm, sync);

	const text = sync.last_synced ? quickbooks_integration.synced_text(sync.last_synced) : quickbooks_integration.status_text(sync);
	if (text || sync.link || quickbooks_integration.log_url(sync)) {
		$badge.css("cursor", "pointer");
		frappe.ui.hover_card($badge, {
			side: "bottom",
			align: "end",
			open_delay: 200,
			close_delay: 150,
			content: () => quickbooks_integration.sync_card(text, sync.link, sync.can_retry ? () => quickbooks_integration.retry_sync(frm) : null, quickbooks_integration.log_url(sync)),
		});
	}
	quickbooks_integration.add_sync_buttons(frm, sync);
};

// "Synced 5 minutes ago". prettyDate gives "" for a time ahead of the browser clock (a server in a
// later time zone), so the caption falls back to the date and time, never to a blank.
quickbooks_integration.synced_text = function (last_synced) {
	const relative = frappe.datetime.prettyDate(last_synced);
	if (relative) return __("Synced {0}", [relative]);
	return __("Synced on {0}", [frappe.datetime.str_to_user(last_synced)]);
};

// A failed record that this user may not retry says who can (the Retry action is not shown).
quickbooks_integration.status_text = function (sync) {
	if (sync.status !== "Failed" || sync.can_retry) return sync.text;
	const who = __("A QuickBooks Manager can try it again.");
	return sync.text ? `${sync.text} ${who}` : who;
};

// The ID on the QuickBooks tab opens the record in QuickBooks, as the "Open in QuickBooks" link of the
// hover card does. A row in review has a link to its review item instead, and the ID stays text. The
// link goes in through the field's formatter, so each redraw of the field keeps it.
quickbooks_integration.qbo_id_links = {};
quickbooks_integration.link_qbo_id = function (frm, sync) {
	const df = frappe.meta.docfield_map[frm.doctype] && frappe.meta.docfield_map[frm.doctype].qbo_id;
	if (!df || !frm.doc.qbo_id) return;
	const links = (quickbooks_integration.qbo_id_links[frm.doctype] ||= {});
	if (sync.link && sync.link.external) links[frm.doc.qbo_id] = sync.link.url;
	else delete links[frm.doc.qbo_id];
	df.formatter = (value) => {
		const url = value && links[value];
		if (!url) return value;
		return $('<a target="_blank" rel="noopener noreferrer"></a>').attr("href", url).text(value).prop("outerHTML");
	};
	frm.refresh_field("qbo_id");
};

// The hover card: the status line, then one menu row for each place to go, as on the Activity
// table: the review item or the record in QuickBooks, Retry, and the API log. The reason comes from
// QuickBooks or ERPNext, so it is text, never HTML.
quickbooks_integration.sync_card = function (text, link, retry, log_url) {
	const $card = $('<div class="qbs-sync-card"></div>');
	if (text) $('<div class="qbs-status-text"></div>').text(text).appendTo($card);
	const $links = $('<div class="qbs-status-links"></div>').appendTo($card);
	const icon = (name) => $('<span class="qbs-card-mark"></span>').html(frappe.utils.icon(name, "xs"));
	const row = (href, label, mark, external) => {
		const $a = $('<a class="qbs-status-link"></a>').attr("href", href).append(mark, $("<span></span>").text(label)).appendTo($links);
		if (external) $a.attr({ target: "_blank", rel: "noopener noreferrer" }).append($('<span class="qbs-status-ext"></span>').html(frappe.utils.icon("external-link", "xs")));
		return $a;
	};
	if (link) {
		const mark = link.external ? $('<img class="qbs-status-logo" alt="">').attr("src", "/assets/quickbooks_integration/images/quickbooks-logo.svg") : icon("circle-alert");
		row(link.url, link.label, mark, link.external);
	}
	// A failed record that the user may retry: the card offers Retry too (phase 12 follow-up 5).
	if (retry)
		row("#", __("Retry"), icon("rotate-ccw")).on("click", (e) => {
			e.preventDefault();
			retry();
		});
	if (log_url) row(log_url, __("API log"), icon("scroll-text"));
	if (!$links.children().length) $links.remove();
	return $card;
};

quickbooks_integration.retry_sync = async function (frm) {
	await frappe.xcall(`${QBS_SYNC_METHOD}.retry_document`, { doctype: frm.doctype, name: frm.doc.name });
	// Blue: the retry is queued, not done. The row repaints when the job ends.
	frappe.ui.toast({ message: __("Retry queued. The status changes here when it ends."), type: "info" });
};

// The log list refuses a user who cannot read it, so that user gets no link to it.
quickbooks_integration.log_url = function (sync) {
	if (!sync.connection || !frappe.model.can_read("QuickBooks API Log")) return null;
	const query = new URLSearchParams({ connection: sync.connection, ...(sync.qbo_entity ? { entity: sync.qbo_entity } : {}) });
	return `/desk/quickbooks-api-log?${query}`;
};

// Retry only where it can work: a failed record, for a user who may write the connection. One plain
// button, not a menu of one; the log link is in the hover card. A reader gets no button, and the
// hover card says who can retry.
quickbooks_integration.add_sync_buttons = function (frm, sync) {
	frm.remove_custom_button(__("Retry QuickBooks Sync"));
	if (sync.connection && sync.can_retry) frm.add_custom_button(__("Retry QuickBooks Sync"), () => quickbooks_integration.retry_sync(frm));
};

// doctype_js loads this file once for each doctype, so the handlers register one time only.
if (!quickbooks_integration.sync_row_ready) {
	quickbooks_integration.sync_row_ready = true;
	for (const doctype of ["Sales Invoice", "Payment Entry", "Quotation", "Purchase Invoice", "Purchase Order", "Journal Entry", "Stock Reconciliation", "Stock Entry"]) {
		frappe.ui.form.on(doctype, { refresh: (frm) => quickbooks_integration.render_sync_row(frm) });
	}
	// A job changed the status: repaint the row of the open form (P12-S05).
	frappe.realtime.on(QBS_SYNC_EVENT, (data) => {
		const frm = quickbooks_integration.sync_frm;
		const on_form = frappe.get_route()[0] === "Form";
		if (frm && data && on_form && frm.doctype === data.doctype && frm.doc.name === data.name) quickbooks_integration.render_sync_row(frm);
	});
}
