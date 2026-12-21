frappe.provide("quickbooks_integration.parts");

// The tax code card of the review design (20 Dec 2026). Gap: frappe.ui.progress shows one value,
// and this card shows each part of a rate as its own part of one bar.
//
// The card: the code name with a pencil (shown on hover) that opens the template picker
// (frappe.ui.combobox), the total rate, a line for each rate part ("State  Texas  6.25%"), and the
// ERPNext template (no company suffix) only when its name differs from the code name.
//
//   quickbooks_integration.parts.rate_card($parent, {
//       name, rate, parts: [{ label, kind, pct }],   // kind: state | county | city | district
//       template, abbr, choices: [name], on_template: (name) => {},
//   });

const P = quickbooks_integration.parts;

P.RATE_KINDS = [
	["state", __("State")],
	["county", __("County")],
	["city", __("City")],
	["district", __("District")],
];

const pct = (v) => `${+Number(v).toFixed(3)}%`;
const swatch = (kind) => $(`<span class="qbd-swatch kind-${kind}"></span>`);

P.rate_legend = () => {
	const $l = $('<span class="qbd-legend"></span>');
	P.RATE_KINDS.forEach(([kind, label]) => $("<span></span>").append(swatch(kind), $("<span></span>").text(label)).appendTo($l));
	return $l;
};

// A name without the company abbreviation that ERPNext adds (" - HSD"): the Taxes step shows no
// company suffix (owner, 21 Dec 2026). The server keeps the full name.
P.short_name = (name, abbr) => (name && abbr && name.endsWith(` - ${abbr}`) ? name.slice(0, -(abbr.length + 3)) : name);

const KIND_LABELS = Object.fromEntries(P.RATE_KINDS);

// One part line (owner, 21 Dec 2026): the kind, the name without the kind word, the percent.
// "Austin Mta District 1%" reads "District  Austin Mta  1%".
function part_line(p) {
	const kind = KIND_LABELS[p.kind];
	const word = new RegExp(`\\s+${p.kind}$`, "i");
	const name = kind ? String(p.label || "").replace(word, "") : p.label;
	return $('<div class="qbd-rate-part"></div>').append(
		$('<span class="qbd-rate-kind"></span>').text(kind || ""),
		$('<span class="qbd-rate-part-name"></span>').text(name),
		$('<span class="qbd-rate-part-pct"></span>').text(pct(p.pct))
	);
}

P.rate_card = ($parent, opts) => {
	const $card = $('<div class="qbd-card qbd-rate"></div>').appendTo($parent);
	const $head = $('<div class="qbd-rate-head"></div>').appendTo($card);
	const $title = $('<span class="qbd-rate-title"></span>').appendTo($head);
	$('<b class="qbd-rate-name"></b>').text(opts.name).appendTo($title);
	$('<span class="qbd-rate-total"></span>').text(pct(opts.rate)).appendTo($head);

	// A line for each part, also for one part (owner, 21 Dec 2026): every card has the same shape,
	// and the line says what the rate is ("State  Maryland  6%"). No bar and no color legend.
	const $parts = $('<div class="qbd-rate-parts"></div>').appendTo($card);
	if (opts.parts.length) opts.parts.forEach((p) => part_line(p).appendTo($parts));
	else $('<div class="qbd-rate-part"></div>').append($('<span class="qbd-rate-part-name"></span>').text(__("No tax, on sales and purchases"))).appendTo($parts);

	// The template line shows only when its name differs from the code name (owner, 21 Dec 2026):
	// ERPNext names the template after the code, so the same name twice is noise. The pencil after
	// the code name opens the template picker.
	const $foot = $('<div class="qbd-rate-foot"></div>').appendTo($card);
	const $tpl = $('<div class="qbd-rate-template"></div>').appendTo($foot);
	const same_name = () => P.short_name(opts.template, opts.abbr) === opts.name;
	const paint_template = (editing) => {
		$tpl.empty();
		$foot.toggle(editing || !same_name());
		if (editing) {
			frappe.ui
				.combobox({
					options: opts.choices.map((c) => ({ label: c, value: c })),
					value: opts.template,
					on_change: (value) => {
						opts.template = value;
						opts.on_template && opts.on_template(value);
					},
				})
				.appendTo($('<div class="qbd-pick qbd-pick-fill"></div>').appendTo($tpl));
			frappe.ui.button({ label: __("Done"), onclick: () => paint_template(false) }).appendTo($tpl);
			return;
		}
		$tpl.append(P.mark("erp"), $('<span class="qbd-cell-text"></span>').text(P.short_name(opts.template, opts.abbr)));
	};
	frappe.ui
		.button({ variant: "ghost", icon: "pencil", tooltip: __("Change the template"), onclick: () => paint_template(true) })
		.addClass("qbd-rate-edit")
		.appendTo($title);
	paint_template(false);
	return $card;
};
