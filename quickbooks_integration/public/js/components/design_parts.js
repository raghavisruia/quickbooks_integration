frappe.provide("quickbooks_integration.parts");

// Small parts of the review design of 20 Dec 2026 (canvas "QuickBooks data patterns").
// Each part uses desk components where the component explorer has one. The parts below have
// no explorer component (owner review, 20 Dec 2026); each one names its gap.
//
// - text_link: an underlined text button ("Change", "Other option", "Use This Instead").
//   Gap: frappe.ui.button has no link variant.
// - section: a box with a header that opens and closes ("Data Patterns", "Individual Records",
//   "How ERPNext Places Each Account"). Gap: optional_sections adds and removes; it does not fold.
// - band: the gray heading strip of a group inside a box ("Write-Offs", "Accounts and Lines").
// - group_toggle: a gray row that folds a group ("Virginia" on the tax codes).
// - checklist: the numbered steps of a guide. SPEC 4.4 lists it as an allowed part.

const P = quickbooks_integration.parts;
const QBO_LOGO = "/assets/quickbooks_integration/images/quickbooks-logo.svg";
const ERP_LOGO = "/assets/erpnext/images/erpnext-logo.svg";

P.icon = (name, size = "sm") => $(frappe.utils.icon(name, size));

// The mark of the system a record lives in: a desk avatar with the product logo.
P.mark = (system, size = "xs") =>
	frappe.ui.avatar(
		system === "qbo"
			? { image: QBO_LOGO, label: "QuickBooks", size }
			: { image: ERP_LOGO, label: "ERPNext", size, shape: "square" }
	);

// An information icon with a desk tooltip. The text shows on hover and on focus.
P.info = (text) => {
	const $i = $('<span class="qbd-info" tabindex="0" role="img"></span>').attr("aria-label", text);
	$i.append(P.icon("info", "xs"));
	frappe.ui.tooltip($i, { text, text_align: "start" });
	return $i;
};

P.text_link = ({ label, onclick, small = false, expanded }) => {
	const $a = $('<button type="button" class="qbd-link"></button>').text(label);
	if (small) $a.addClass("qbd-link-sm");
	if (expanded !== undefined) $a.attr("aria-expanded", expanded ? "true" : "false");
	if (onclick) $a.on("click", onclick);
	return $a;
};

// A heading with an information icon, as over each group of cards.
P.heading = (label, hint, css_class = "") => {
	const $h = $(`<div class="qbd-heading ${css_class}"></div>`).append($("<span></span>").text(label));
	if (hint) $h.append(P.info(hint));
	return $h;
};

P.chevron = (open) => P.icon("chevron-right", "sm").addClass("qbd-chev").toggleClass("open", !!open);

// One box for a group of resolve cards (owner, 21 Dec 2026): the group heading is the header of
// the box, and the cards put in the returned box are its rows.
P.card_group = ($parent, { title, hint }) => {
	const $group = $('<div class="qbd-group"></div>').appendTo($parent);
	// No information icon in a card header (owner, 21 Dec 2026): `hint` is not shown.
	P.heading(title, null, "qbd-group-head").appendTo($group);
	return $group;
};

// A box with a header that folds its body. render_body($body) runs once, at the first open.
// arrow_end: the header looks like the header of a resolve card, with the arrow on the right
// (owner, 21 Dec 2026: "Other Checks" matches the cards above it).
P.section = ($parent, { title, hint, open = true, render_body, aside, arrow_end = false }) => {
	const $box = $('<div class="qbd-box"></div>').toggleClass("qbd-box-card", arrow_end).appendTo($parent);
	const $head = $('<button type="button" class="qbd-sec"></button>').toggleClass("qbd-sec-end", arrow_end).appendTo($box);
	const $body = $('<div class="qbd-sec-body"></div>').appendTo($box);
	if (!arrow_end) $head.append(P.chevron(open));
	$head.append($('<span class="qbd-sec-title"></span>').text(title));
	// A header in the card style has no information icon (owner, 21 Dec 2026).
	if (hint && !arrow_end) $head.append(P.info(hint));
	if (aside) $('<span class="qbd-sec-aside"></span>').text(aside).appendTo($head);
	if (arrow_end) $('<span class="qbd-sec-arrow"></span>').append(P.icon("chevron-down", "sm")).appendTo($head);
	let drawn = false;
	const paint = (is_open) => {
		$head.attr("aria-expanded", is_open ? "true" : "false").toggleClass("open", is_open);
		$head.find(".qbd-chev, .qbd-sec-arrow").toggleClass("open", is_open);
		$body.toggle(is_open);
		if (is_open && !drawn && render_body) {
			render_body($body);
			drawn = true;
		}
	};
	$head.on("click", (e) => {
		if ($(e.target).closest(".qbd-info").length) return;
		paint(!$head.hasClass("open"));
	});
	paint(open);
	return $box;
};

// The gray strip that names a group inside a box. `aside` is muted text on the right.
P.band = ($parent, { label, hint, aside, flush = false }) => {
	// flush: the strip starts at the box edge, as over the rows of Check Your Data.
	const $b = $('<div class="qbd-band"></div>').toggleClass("qbd-band-flush", flush).appendTo($parent);
	$b.append($("<span></span>").text(label));
	if (hint) $b.append(P.info(hint));
	if (aside) $('<span class="qbd-band-aside"></span>').text(aside).appendTo($b);
	return $b;
};

// A gray row that folds one group, with muted text on the right ("Ready", "1 to review").
P.group_toggle = ($parent, { label, aside, open = false, render_body }) => {
	const $row = $('<button type="button" class="qbd-gh"></button>').appendTo($parent);
	const $body = $('<div class="qbd-gh-body"></div>').appendTo($parent);
	$row.append(P.chevron(open), $("<span></span>").text(label));
	if (aside) $('<span class="qbd-gh-aside"></span>').text(aside).appendTo($row);
	let drawn = false;
	const paint = (is_open) => {
		$row.attr("aria-expanded", is_open ? "true" : "false").find(".qbd-chev").toggleClass("open", is_open);
		$body.toggle(is_open);
		if (is_open && !drawn && render_body) {
			render_body($body);
			drawn = true;
		}
	};
	$row.on("click", () => paint($row.attr("aria-expanded") !== "true"));
	paint(open);
	return $row;
};

// A search field with a search icon at its start (owner, 21 Dec 2026): a desk Data control,
// with the icon over the left padding of its input.
P.search_icon = (control) => {
	control.$wrapper.addClass("qbd-search");
	control.$input.before($('<span class="qbd-search-icon"></span>').append(P.icon("search", "sm")));
	return control;
};

// The arrow button that opens the screen of a row (memory rule: an arrow icon, not text).
P.go = ({ tooltip, onclick }) => frappe.ui.button({ variant: "ghost", icon: "arrow-right", tooltip, onclick });

// The "Preview", "Back to Review" and "Fetch Updates" actions: an icon and text, no frame.
P.icon_action = ({ label, icon, tooltip, onclick }) =>
	frappe.ui.button({ variant: "ghost", icon, label, tooltip, onclick }).addClass("qbd-icon-action");

// The numbered steps of a guide. steps: [{ title, summary, render($body, done) }]. One step is
// open at a time; done steps show a tick and their summary.
P.checklist = ($parent, { steps, on_finish }) => {
	const $box = $('<div class="qbd-box qbd-steps"></div>').appendTo($parent);
	let current = 0;
	const paint = () => {
		$box.empty();
		steps.forEach((step, i) => {
			const state = i < current ? "done" : i === current ? "open" : "next";
			const $step = $(`<div class="qbd-step ${state}"></div>`).appendTo($box);
			const $line = $('<div class="qbd-step-line"></div>').appendTo($step);
			const $num = $('<span class="qbd-step-num"></span>').appendTo($line);
			if (state === "done") $num.append(P.icon("check", "xs"));
			else $num.text(i + 1);
			$('<span class="qbd-step-title"></span>').text(step.title).appendTo($line);
			$('<span class="qbd-step-summary"></span>').text(state === "done" ? step.summary || "" : "").appendTo($line);
			if (state !== "open") return;
			const $body = $('<div class="qbd-step-body"></div>').appendTo($step);
			step.render($body, () => {
				current += 1;
				paint();
				if (current === steps.length && on_finish) on_finish();
			});
		});
	};
	paint();
	return $box;
};
