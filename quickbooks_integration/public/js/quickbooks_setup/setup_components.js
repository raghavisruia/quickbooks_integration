// QuickBooks Setup: the three parts of the design that the component explorer has no component for.
// The owner approved each one (4 Dec 2026). They use only Espresso tokens, so they follow the
// theme. Everything else on the page is a desk component.
//
// - qbs_radio_cards: a radio group of cards (What are you connecting? Where will your team work?).
// - qbs_box: a bordered card box for the company list and the connected company.
// - qbs_timeline: the bar of the History step (opening balances, copied transactions, sync).

// The two product marks, as desk avatars. The direction icon sits between them.
function qbs_logos(icon, size = "md") {
	const $logos = $('<span class="qbs-logos" aria-hidden="true"></span>');
	$logos.append(frappe.ui.avatar({ image: "/assets/quickbooks_integration/images/quickbooks-logo.svg", label: "QuickBooks", size }));
	$('<span class="qbs-logos-icon"></span>').html(frappe.utils.icon(icon, "sm")).appendTo($logos);
	$logos.append(frappe.ui.avatar({ image: "/assets/erpnext/images/erpnext-logo.svg", label: "ERPNext", size, shape: "square" }));
	return $logos;
}

// A bordered card box. `as` = "button" makes the whole box one target (an "In setup" card).
function qbs_box($parent, { as = "div", onclick, css_class = "" } = {}) {
	const $box = $(`<${as} class="qbs-box ${css_class}"></${as}>`).appendTo($parent);
	if (as === "button") $box.attr("type", "button");
	if (onclick) $box.on("click", onclick);
	return $box;
}

// options: [{ value, title, description, icon, visual: () => element, details: [text], disabled_reason }]
// `details` adds short facts under a rule at the foot of the card.
// A disabled card stays in the tab order and in reach of the pointer: its desk tooltip says why.
// Arrow keys move the choice, as in a native radio group; the group takes one tab stop.
function qbs_radio_cards($parent, { label, options, value, on_change, css_class = "" }) {
	const $group = $(`<div class="qbs-radio-cards ${css_class}" role="radiogroup"></div>`).attr("aria-label", label || "").appendTo($parent);
	let current = value;
	const cards = options.map((option) => {
		const $card = $('<button type="button" class="qbs-radio-card" role="radio"></button>').appendTo($group);
		$card.attr("data-value", option.value);
		$('<span class="qbs-radio-dot" aria-hidden="true"></span>').appendTo($card);
		if (option.visual) $('<span class="qbs-radio-visual"></span>').append(option.visual()).appendTo($card);
		else if (option.icon) $('<span class="qbs-radio-icon"></span>').html(frappe.utils.icon(option.icon, "md")).appendTo($card);
		const $text = $('<span class="qbs-radio-text"></span>').appendTo($card);
		$('<span class="qbs-radio-title"></span>').text(option.title).appendTo($text);
		if (option.description) $('<span class="qbs-radio-desc"></span>').text(option.description).appendTo($text);
		if (option.details && option.details.length) {
			const $details = $('<span class="qbs-radio-details"></span>').appendTo($card);
			option.details.forEach((detail) => $('<span class="qbs-radio-detail"></span>').append(frappe.utils.icon("check", "xs"), $("<span></span>").text(detail)).appendTo($details));
		}
		if (option.disabled_reason) {
			$card.attr("aria-disabled", "true");
			frappe.ui.tooltip($card, { text: option.disabled_reason });
		}
		$card.on("click", () => select(option.value, true));
		return { option, $card };
	});
	const enabled = () => cards.filter((c) => !c.option.disabled_reason);
	const paint = () => {
		cards.forEach(({ option, $card }) => {
			const on = option.value === current;
			$card.attr({ "aria-checked": String(on), tabindex: on || (!current && option === enabled()[0]?.option) ? 0 : -1 });
		});
	};
	const select = (next, focus) => {
		const card = cards.find((c) => c.option.value === next);
		if (!card || card.option.disabled_reason || next === current) return;
		current = next;
		paint();
		if (focus) card.$card.trigger("focus");
		on_change && on_change(current);
	};
	$group.on("keydown", (e) => {
		const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
		if (!(e.key in keys)) return;
		e.preventDefault();
		const list = enabled();
		const i = list.findIndex((c) => c.option.value === current);
		select(list[(i + keys[e.key] + list.length) % list.length].option.value, true);
	});
	paint();
	return { $el: $group, get_value: () => current, set_value: (next) => select(next) };
}

// The History bar: three parts and two markers. The labels and the texts change with the dates.
function qbs_timeline($parent) {
	const $root = $(`
		<div class="qbs-timeline">
			<div class="qbs-timeline-parts">
				<div class="qbs-timeline-part" data-part="before"><b></b><span></span></div>
				<div class="qbs-timeline-part" data-part="copy"><b></b><span></span></div>
				<div class="qbs-timeline-part" data-part="after"><b></b><span></span></div>
			</div>
			<div class="qbs-timeline-bar" aria-hidden="true">
				<span data-part="before"></span><span data-part="copy"></span><span data-part="after"></span>
			</div>
		</div>
	`).appendTo($parent);
	// parts: { before, copy, after }, each { title, text }. A part with no title is hidden (no copy).
	const update = (parts) => {
		Object.entries(parts).forEach(([key, part]) => {
			$root.find(`.qbs-timeline-part[data-part="${key}"] b`).text(part ? part.title : "");
			$root.find(`.qbs-timeline-part[data-part="${key}"] span`).text(part ? part.text : "");
			$root.find(`[data-part="${key}"]`).toggleClass("hide", !part);
		});
		// With no copied transactions the bar has two parts.
		$root.toggleClass("qbs-timeline-two", !parts.copy);
	};
	return { $el: $root, update };
}
