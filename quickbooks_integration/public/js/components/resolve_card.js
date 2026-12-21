frappe.provide("quickbooks_integration.parts");

// The resolve card of the review design (20 Dec 2026). Gap: the component explorer has no card
// that compares two systems and holds a choice.
//
// The rows: as they are in QuickBooks, an arrow, and as ERPNext will hold them (the old value
// struck through, then the new one). They use the full width of the card and always show.
// The card has a header with the heading. Under the rows, the band (owner, 21 Dec 2026): "Suggested",
// the suggested action as a heading, why, then Accept with "Other Option" beside it. The whole card
// folds to its header, with an arrow that opens it. Only the first card that waits is open. After a
// choice the card folds, and the header also shows "Change".
//
//   quickbooks_integration.parts.resolve_card($parent, {
//       heading, hint,
//       left_caption: __("QuickBooks"), right_caption: __("ERPNext"),
//       rows: [{ left: { num, text, note }, right: { old, text, note, input } }],
//       suggested: { title, why },
//       other: { title, why, input: { label, value } },
//       on_choose: (choice, value) => ({ title, text }),   // choice: "suggested" | "other"
//       on_change: () => {},
//       done: { title, text },                               // a choice made earlier
//       title, title_hint,   // the same as heading and hint (the tax step)
//       open: true,          // open the card (default: only the first card that waits)
//       single: true,        // the QuickBooks side only (no ERPNext column)
//       foot: "text",        // a muted line under the rows
//       limit: 5,            // show the first rows, with "Show N More" for the rest (the chart step)
//   });
// on_choose may return a promise. A result of null keeps the card open (the page paints again).

const P = quickbooks_integration.parts;
// Past these lengths, a note goes under its name, and an old value goes above its new value.
const NOTE_UNDER_AT = 34;
const OLD_LINE_AT = 34;

// The name and its note (a balance, "Inactive"). A long name keeps one line: the note goes under it.
// `under` is decided once for a whole column, so all the rows of a card look the same.
function cell_body($cell, text, note, is_new, under) {
	const $text = $('<span class="qbd-cell-text"></span>').toggleClass("qbd-new", !!is_new).text(text);
	if (!note) return $cell.append($text);
	if (!under) return $cell.append($text, $('<span class="qbd-cell-note"></span>').text(note));
	$('<span class="qbd-cell-stack"></span>').append($text, $('<span class="qbd-cell-note qbd-cell-sub"></span>').text(note)).appendTo($cell);
}

// row.left.system: the mark of the left side, "qbo" (default) or "erp" (an ERPNext account).
P.compare_rows = ($parent, { left_caption, right_caption, rows, single }) => {
	const $grid = $('<div class="qbd-compare"></div>').toggleClass("qbd-compare-single", !!single).appendTo($parent);
	$('<span class="qbd-caption"></span>').text(left_caption).appendTo($grid);
	if (!single) {
		$("<span></span>").appendTo($grid);
		$('<span class="qbd-caption"></span>').text(right_caption).appendTo($grid);
	}
	const long = (side) => rows.some((r) => r[side] && r[side].note && `${r[side].text}${r[side].note}`.length > NOTE_UNDER_AT);
	const under_left = long("left");
	const under_right = long("right");
	rows.forEach((row) => {
		const $l = $('<div class="qbd-cell"></div>').appendTo($grid).append(P.mark(row.left.system || "qbo"));
		if (row.left.num) $('<span class="qbd-num"></span>').text(row.left.num).appendTo($l);
		cell_body($l, row.left.text, row.left.note, false, under_left);
		if (single) return;
		$('<div class="qbd-compare-arrow"></div>').append(P.icon("arrow-right", "xs")).appendTo($grid);
		const $r = $('<div class="qbd-cell"></div>').appendTo($grid).append(P.mark("erp"));
		// A long old value and a long new value do not fit on one line: the old value goes on a
		// small line above the new one.
		const old_line = row.right.old && !row.right.input && `${row.right.old}${row.right.text}`.length > OLD_LINE_AT;
		const $where = old_line ? $('<span class="qbd-cell-stack"></span>').appendTo($r) : $r;
		if (row.right.old) {
			const $old = old_line ? $('<span class="qbd-old-line"></span>').appendTo($where) : $where;
			$('<span class="qbd-old"></span>').text(row.right.old).appendTo($old);
			if (!old_line) $('<span class="qbd-old-arrow"></span>').append(P.icon("arrow-right", "xs")).appendTo($old);
		}
		if (row.right.input) row.right.input($r);
		if (old_line) {
			$('<span class="qbd-cell-text qbd-new"></span>').text(row.right.text).appendTo($where);
			if (row.right.note) $('<span class="qbd-cell-note"></span>').text(row.right.note).appendTo($r);
		} else {
			cell_body($r, row.right.text, row.right.note, !!row.right.old, under_right);
		}
	});
	return $grid;
};

P.resolve_card = ($parent, opts) => {
	const $card = $('<div class="qbd-card qbd-resolve"></div>').appendTo($parent);
	// The header of the card: the heading (or the title) and its information icon. After a choice it
	// also holds "Change" and the arrow that opens the card.
	const $head = $('<div class="qbd-resolve-head"></div>').appendTo($card);
	// No information icon in a card header (owner, 21 Dec 2026): opts.hint is not shown.
	P.heading(opts.heading || opts.title || "", null, "qbd-resolve-heading").appendTo($head);
	const $aside = $('<div class="qbd-resolve-aside"></div>').appendTo($head);
	const $body = $('<div class="qbd-resolve-body"></div>').appendTo($card);
	const $left = $('<div class="qbd-resolve-rows"></div>').appendTo($body);
	const $right = $('<div class="qbd-resolve-band"></div>').appendTo($body);
	// A long list shows its first rows; a text link shows the rest (and folds them again).
	const paint_rows = (all) => {
		$left.find(".qbd-compare, .qbd-more").remove();
		const rows = opts.limit && !all ? opts.rows.slice(0, opts.limit) : opts.rows;
		P.compare_rows($left, { ...opts, rows }).prependTo($left);
		if (!opts.limit || opts.rows.length <= opts.limit) return;
		const label = all ? __("Show Fewer") : __("Show {0} More", [opts.rows.length - opts.limit]);
		P.text_link({ label, small: true, onclick: () => paint_rows(!all) }).addClass("qbd-more").insertAfter($left.find(".qbd-compare"));
	};
	paint_rows(false);
	if (opts.foot) $('<span class="qbd-small"></span>').text(opts.foot).appendTo($left);
	let done = opts.done || null;
	let other_open = false;
	// The whole card folds to its header (owner, 21 Dec 2026). Only the first card that waits for a
	// choice is open. A card with a decision is folded.
	let open = opts.open !== undefined ? !!opts.open : !done && first_pending($parent);
	let other_value = opts.other && opts.other.input ? opts.other.input.value : "";

	const choose = (choice) =>
		Promise.resolve(opts.on_choose(choice, other_value)).then((result) => {
			if (!result) return;
			done = result;
			open = false;
			paint();
		});
	// The sparkle is made once, so it does not come in again when the card paints again.
	const $magic = P.magic_icon();
	const paint_open = () => {
		// The text on the left, the actions on the right (owner, 21 Dec 2026). A moving sparkle marks
		// the suggestion, in place of the word "Suggested". The text starts under the title.
		const $row = $('<div class="qbd-band-row"></div>').appendTo($right);
		const $text = $('<div class="qbd-band-text"></div>').appendTo($row);
		$('<span class="qbd-suggest-line"></span>')
			.append($magic, $('<span class="qbd-action-title"></span>').text(opts.suggested.title))
			.appendTo($text);
		P.sentence_lines(opts.suggested.why, "qbd-why qbd-indent").appendTo($text);
		const $actions = $('<div class="qbd-band-actions"></div>').appendTo($row);
		frappe.ui
			.button({ label: __("Accept"), variant: "subtle", size: "md", onclick: () => choose("suggested") })
			.addClass("qbd-accept")
			.appendTo($actions);
		if (!opts.other) return;
		// An underlined text link, with no arrow (owner, 21 Dec 2026).
		P.text_link({
			label: __("Other Option"),
			small: true,
			expanded: other_open,
			onclick: () => {
				other_open = !other_open;
				paint();
			},
		})
			.addClass("qbd-other-link")
			.appendTo($actions);
		if (!other_open) return;
		const $alt = $('<div class="qbd-other qbd-indent"></div>').appendTo($right);
		$('<span class="qbd-other-title"></span>').text(opts.other.title).appendTo($alt);
		P.sentence_lines(opts.other.why, "qbd-why qbd-why-sm").appendTo($alt);
		if (opts.other.input) {
			const $label = $('<label class="qbd-other-input"></label>').appendTo($alt);
			$('<span></span>').text(opts.other.input.label).appendTo($label);
			$('<input type="text" class="form-control input-xs">')
				.val(other_value)
				.on("input", (e) => (other_value = e.target.value))
				.appendTo($label);
		}
		P.text_link({ label: __("Use This Instead"), onclick: () => choose("other") }).appendTo($alt);
	};
	// After a choice: "Change" in the header, no "Done" label. The open card shows the action taken.
	const paint_done = () => {
		P.text_link({
			label: __("Change"),
			small: true,
			onclick: () => {
				done = null;
				other_open = false;
				open = true;
				if (opts.on_change) opts.on_change();
				paint();
			},
		}).appendTo($aside);
		// The choice made lines up with the text of a suggestion: 24 px in, where the sparkle ends.
		$('<span class="qbd-action-title qbd-indent"></span>').text(done.title).appendTo($right);
		P.sentence_lines(done.text, "qbd-why qbd-why-sm qbd-indent").appendTo($right);
	};
	// The arrow at the right of the header opens and folds the whole card.
	const paint_arrow = () =>
		frappe.ui
			.button({
				variant: "ghost",
				icon: "chevron-down",
				tooltip: open ? __("Collapse") : __("Expand"),
				onclick: () => {
					open = !open;
					paint();
				},
			})
			.addClass("qbd-band-arrow")
			.toggleClass("open", open)
			.attr("aria-expanded", open ? "true" : "false")
			.appendTo($aside);
	const paint = () => {
		$magic.detach();
		$right.empty();
		$aside.empty();
		$card.toggleClass("resolved", !!done).toggleClass("qbd-pending", !done).toggleClass("folded", !open);
		if (done) paint_done();
		else paint_open();
		paint_arrow();
	};
	// A click on the header (not on its link, icon or arrow) also opens and folds the card.
	$head.on("click", (e) => {
		if ($(e.target).closest("button, a, .qbd-info").length) return;
		open = !open;
		paint();
	});
	paint();
	return $card;
};

// Two sparkles, a large one and a small one at its top left, that come in small from the left and grow as they move
// to their place, then pulse as one: the mark of a suggestion (owner, 21 Dec 2026: two, not three). The screen reader reads
// "Suggested"; the tooltip says it too. The motion stops when the user asks for reduced motion.
P.magic_icon = () => {
	const star = (cx, cy, r, cls) => {
		const w = r * 0.28;
		return `<path class="${cls}" d="M${cx} ${cy - r} C${cx + w} ${cy - w} ${cx + w} ${cy - w} ${cx + r} ${cy} C${cx + w} ${cy + w} ${cx + w} ${cy + w} ${cx} ${cy + r} C${cx - w} ${cy + w} ${cx - w} ${cy + w} ${cx - r} ${cy} C${cx - w} ${cy - w} ${cx - w} ${cy - w} ${cx} ${cy - r} Z"/>`;
	};
	const svg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">${star(14, 13, 8.5, "qbd-magic-a")}${star(4.5, 4.5, 3.5, "qbd-magic-b")}</svg>`;
	const $icon = $('<span class="qbd-magic" role="img"></span>').attr("aria-label", __("Suggested")).html(svg);
	if (frappe.ui.tooltip) frappe.ui.tooltip($icon[0], { text: __("Suggested") });
	else $icon.attr("title", __("Suggested"));
	return $icon;
};

// A text with each sentence on its own line (owner, 21 Dec 2026: at most two sentences, so at most
// two lines). A sentence ends at a full stop that is followed by a space and a capital letter.
P.sentence_lines = (text, css_class) => {
	const $text = $("<span></span>").addClass(css_class);
	String(text || "")
		.split(/(?<=[.!?])\s+(?=[A-Z])/)
		.forEach((sentence) => $('<span class="qbd-line"></span>').text(sentence).appendTo($text));
	return $text;
};

// True when no card before this one, on the same screen, waits for a choice.
function first_pending($parent) {
	let $scope = $parent.closest(".qbs-wizard, .layout-main-section");
	if (!$scope.length) $scope = $parent.parents().last();
	if (!$scope.length) $scope = $parent;
	return !$scope.find(".qbd-resolve.qbd-pending").length;
}
