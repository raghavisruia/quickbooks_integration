frappe.provide("quickbooks_integration.parts");

// The tax code card of the review design (20 Dec 2026). Gap: frappe.ui.progress shows one value,
// and this card shows each part of a rate as its own part of one bar.
//
// The card: the code name and its total rate, one bar with a part for each rate part (state,
// county, city, district), a legend line for each part, then the ERPNext template with a pencil
// that opens the template picker (frappe.ui.combobox), and a muted line ("3 tax rows · Not used
// yet"). Each part is a shade of gray; the legend names the shades.
//
//   quickbooks_integration.parts.rate_card($parent, {
//       name, rate, parts: [{ label, kind, pct }],   // kind: state | county | city | district
//       template, choices: [name], on_template: (name) => {}, line,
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

P.rate_card = ($parent, opts) => {
	const $card = $('<div class="qbd-card qbd-rate"></div>').appendTo($parent);
	const $head = $('<div class="qbd-rate-head"></div>').appendTo($card);
	$('<b class="qbd-rate-name"></b>').text(opts.name).appendTo($head);
	$('<span class="qbd-rate-total"></span>').text(pct(opts.rate)).appendTo($head);

	const $bar = $('<div class="qbd-rate-bar" role="img"></div>').appendTo($card);
	$bar.attr("aria-label", opts.parts.map((p) => `${p.label} ${pct(p.pct)}`).join(", "));
	const $legend = $('<div class="qbd-rate-parts"></div>').appendTo($card);
	if (!opts.parts.length) {
		$('<span class="qbd-rate-seg kind-none"></span>').css("flex", "1").appendTo($bar);
		$('<div class="qbd-rate-part"></div>').append($("<span></span>").text(__("No tax, on sales and purchases")), $("<span></span>").text("0%")).appendTo($legend);
	}
	opts.parts.forEach((p) => {
		$(`<span class="qbd-rate-seg kind-${p.kind}"></span>`).css("flex", `${p.pct} 1 0`).attr("title", `${p.label} ${pct(p.pct)}`).appendTo($bar);
		$('<div class="qbd-rate-part"></div>')
			.append($('<span class="qbd-rate-part-label"></span>').append(swatch(p.kind), $("<span></span>").text(p.label)), $("<span></span>").text(pct(p.pct)))
			.appendTo($legend);
	});

	const $foot = $('<div class="qbd-rate-foot"></div>').appendTo($card);
	const $tpl = $('<div class="qbd-rate-template"></div>').appendTo($foot);
	const paint_template = (editing) => {
		$tpl.empty();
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
		$tpl.append(P.mark("erp"), $('<span class="qbd-cell-text"></span>').text(opts.template));
		frappe.ui
			.button({ variant: "ghost", icon: "pencil", tooltip: __("Change the template"), onclick: () => paint_template(true) })
			.addClass("qbd-rate-edit")
			.appendTo($tpl);
	};
	paint_template(false);
	$('<span class="qbd-small"></span>').text(opts.line).appendTo($foot);
	return $card;
};
