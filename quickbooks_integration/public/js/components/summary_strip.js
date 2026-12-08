frappe.provide("quickbooks_integration");

// The strip of counts above the tabs, a copy of the SummaryStrip of the TaxJar app. It uses the
// summary items of the desk (frappe.utils.build_summary_item), so it looks like a report summary.
//
// - The cards stand in groups. Each group has a caption, and a rule separates two groups.
// - A click on a card opens the tab that the card counts. A click on the open card clears it.
//
//   new quickbooks_integration.SummaryStrip({
//       $wrapper,
//       on_select: (card) => {},   // card.value_key, or null when the user clears the card
//       groups: [{ label: __("Done"), cards: [{ label, value, value_key, indicator }] }],
//   });
quickbooks_integration.SummaryStrip = class SummaryStrip {
	constructor(options) {
		Object.assign(this, options);
		this.groups = this.groups || [];
		this.active_key = null;
		this.render();
	}

	render() {
		this.$wrapper.empty().addClass("qbs-summary-strip");
		this.groups.forEach((group) => {
			const $group = $('<div class="qbs-summary-group"></div>').appendTo(this.$wrapper);
			// A group grows by its count of cards, so each card gets the same width.
			$group.css("flex-grow", group.cards.length || 1);
			$('<div class="qbs-summary-group-label"></div>').text(group.label).appendTo($group);
			const $cards = $('<div class="report-summary"></div>').appendTo($group);
			group.cards.forEach((card) => this.render_card($cards, card));
		});
		this.paint_active();
	}

	render_card($cards, card) {
		// A card with no label keeps the label line, so its number is on the line of the others.
		const $card = frappe.utils
			.build_summary_item({ label: card.label || " ", value: card.value, datatype: card.datatype || "Int", indicator: card.indicator })
			.appendTo($cards);
		if (card.value_key == null) return;
		// The whole card is the target, and the pointer cursor says so.
		$card.addClass("qbs-summary-clickable").attr({ role: "button", tabindex: 0, "data-value-key": card.value_key });
		$card.on("click", () => this.select(card));
		$card.on("keydown", (e) => {
			if (e.key !== "Enter" && e.key !== " ") return;
			e.preventDefault();
			this.select(card);
		});
	}

	select(card) {
		const cleared = this.active_key === card.value_key;
		this.set_active(cleared ? null : card.value_key);
		this.on_select && this.on_select(cleared ? null : card);
	}

	set_active(value_key) {
		this.active_key = value_key;
		this.paint_active();
	}

	paint_active() {
		this.$wrapper.find(".qbs-summary-clickable").each((_, el) => {
			$(el).attr("aria-pressed", $(el).attr("data-value-key") === this.active_key);
		});
	}

	update(groups) {
		this.groups = groups;
		this.render();
	}
};
