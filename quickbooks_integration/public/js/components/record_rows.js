frappe.provide("quickbooks_integration.parts");

// The rows of the Exceptions page, Check Your Data and the Move Data screen (design of
// 20 Dec 2026). Gap: frappe.DataTable always draws a header row and cannot hold a hover mark,
// a link with a product mark or a row menu, and the design has no header row.
//
// - pattern_row: one data pattern (title, why, counts, and the arrow that opens it). How ERPNext
//   found the pattern is in the information icon next to the title.
// - record_row: one record (the direction mark, type, record link, amount, reason, Resolve, ⋯).
// - check_row: one check of Check Your Data (open or done, text, rule, count, arrow).
// - step_row: one numbered row of the Move Data screen (number, title, line, actions).

const P = quickbooks_integration.parts;

const DIRECTION_TEXT = { in: __("Update in ERPNext"), out: __("Update in QuickBooks") };

P.pattern_row = ($parent, { title, why, rule, count, types, amount, scope, action, onclick }) => {
	const $row = $('<div class="qbd-prow"></div>').appendTo($parent);
	const $text = $('<div class="qbd-prow-text"></div>').appendTo($row);
	const $title = $('<span class="qbd-prow-title"></span>').append($("<span></span>").text(title)).appendTo($text);
	if (rule) $title.append(P.info(__("How ERPNext found it: {0}", [rule])));
	$('<span class="qbd-muted-6"></span>').text(why).appendTo($text);
	const fig = (a, b) => $('<div class="qbd-prow-fig"></div>').append($("<b></b>").text(a), $('<span class="qbd-small"></span>').text(b)).appendTo($row);
	fig(count, types);
	fig(amount, scope);
	$('<div class="qbd-prow-go"></div>').append(P.go({ tooltip: action, onclick })).appendTo($row);
	return $row;
};

// The direction of a record: the source mark, an arrow and the destination mark. The words show
// in a desk tooltip on hover and focus.
P.direction = (dir) => {
	const text = DIRECTION_TEXT[dir] || DIRECTION_TEXT.in;
	const $m = $('<span class="qbd-dir" tabindex="0" role="img"></span>').attr("aria-label", text);
	const [from, to] = dir === "out" ? ["erp", "qbo"] : ["qbo", "erp"];
	$m.append(P.mark(from), P.icon("arrow-right", "xs"), P.mark(to));
	frappe.ui.tooltip($m, { text, side: "bottom", align: "start" });
	return $m;
};

// A record link that shows where it opens. QuickBooks links carry the sign-in hint (OI-15).
P.record_link = ({ label, system, href, onclick }) => {
	if (!system) {
		return $('<span class="qbd-nolink"></span>').append(
			$("<b></b>").text(label),
			$('<span class="qbd-small"></span>').text(__("No record to open"))
		);
	}
	const hint =
		system === "qbo"
			? __("Opens in QuickBooks, in a new tab. If QuickBooks asks you to sign in, click the link again after the sign-in.")
			: __("Open in ERPNext");
	const $a = $(href ? "<a></a>" : '<button type="button"></button>').addClass("qbd-olink");
	if (href) $a.attr({ href, target: system === "qbo" ? "_blank" : null, rel: "noopener" });
	if (onclick) $a.on("click", onclick);
	$a.append(P.mark(system), $('<span class="qbd-olink-text"></span>').text(label));
	if (system === "qbo") $a.append(P.icon("arrow-up-right", "xs").addClass("qbd-olink-out"));
	frappe.ui.tooltip($a, { text: hint, text_align: "start" });
	return $a;
};

P.record_row = ($parent, { dir, type, record, amount, reason, on_resolve, menu }) => {
	const $row = $('<div class="qbd-er"></div>').appendTo($parent);
	$("<span></span>").append(P.direction(dir)).appendTo($row);
	$('<span class="qbd-muted-7"></span>').text(type).appendTo($row);
	$('<span class="qbd-er-record"></span>').append(P.record_link(record)).appendTo($row);
	$('<span class="qbd-er-amount"></span>').text(amount).appendTo($row);
	$('<span class="qbd-er-reason"></span>').text(reason).appendTo($row);
	const $act = $('<span class="qbd-er-actions"></span>').appendTo($row);
	// A reader has no Resolve: only a QuickBooks Manager runs the actions.
	if (on_resolve) frappe.ui.button({ label: __("Resolve"), variant: "subtle", onclick: on_resolve }).addClass("qbd-resolve-btn").appendTo($act);
	if (menu && menu.length) {
		frappe.ui
			.dropdown({ button: { variant: "ghost", icon: "ellipsis", tooltip: __("More actions") }, options: menu, align: "end" })
			.appendTo($act);
	}
	return $row;
};

// One check of "Check Your Data". state: "open" (needs a choice) or "done". A row with no
// onclick has no arrow ("Nothing needs your attention").
P.check_row = ($parent, { state, text, rule, count, action, onclick }) => {
	const $row = $('<div class="qbd-check"></div>').appendTo($parent);
	// Open: a dot. Done: a green tick, and the rule under the text with an information icon.
	const $mark = $(`<span class="qbd-check-mark ${state}"></span>`).appendTo($row);
	if (state === "done") $mark.append(P.icon("check", "sm"));
	else $mark.append('<span class="qbd-check-dot open"></span>');
	const $t = $('<div class="qbd-check-text"></div>').appendTo($row);
	$("<b></b>").text(text).appendTo($t);
	if (rule) $('<span class="qbd-fix"></span>').append(P.icon("info", "xs"), $("<span></span>").text(rule)).appendTo($t);
	$('<span class="qbd-check-count"></span>').text(count).appendTo($row);
	const $go = $("<span></span>").appendTo($row);
	if (onclick) $go.append(P.go({ tooltip: action, onclick }));
	return $row;
};

// One numbered row of the Move Data screen. state: "done" (a green tick) or "open" (the number).
// actions: [{ icon, tooltip, onclick }].
P.step_row = ($parent, { num, state, title, line, render_more, actions = [] }) => {
	const $row = $('<div class="qbd-numrow"></div>').appendTo($parent);
	const $n = $(`<span class="qbd-step-num ${state}"></span>`).appendTo($row);
	if (state === "done") $n.append(P.icon("check", "xs"));
	else $n.text(num);
	const $t = $('<div class="qbd-numrow-text"></div>').appendTo($row);
	$("<b></b>").text(title).appendTo($t);
	$('<span class="qbd-muted-6"></span>').text(line).appendTo($t);
	if (render_more) render_more($t);
	const $a = $('<div class="qbd-numrow-actions"></div>').appendTo($row);
	actions.forEach((a) => frappe.ui.button({ variant: "ghost", icon: a.icon, tooltip: a.tooltip, onclick: a.onclick }).appendTo($a));
	return $row;
};
