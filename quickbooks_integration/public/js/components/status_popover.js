frappe.provide("quickbooks_integration");

// The popover of a status pill, a copy of the sync popover of the TaxJar Transaction Sync page.
// It opens at once on hover, and on a click for a touch screen. It is a delegated listener on the
// table wrapper, because the table draws its rows again as it scrolls.
//
//   new quickbooks_integration.StatusPopover({ $wrapper, selector, content: ($trigger) => $body });
quickbooks_integration.StatusPopover = class StatusPopover {
	// The time the popover waits after the pointer leaves the trigger, so the pointer can reach a
	// link in the popover. It is half the close delay of frappe.ui.HoverCard: the popover sits 6px
	// from its trigger.
	static GRACE_MS = 150;

	constructor(options) {
		Object.assign(this, options);
		this.$wrapper.on("mouseenter", this.selector, (e) => this.show($(e.currentTarget)));
		this.$wrapper.on("mouseleave", this.selector, () => this.hide(StatusPopover.GRACE_MS));
		this.$wrapper.on("click", this.selector, (e) => {
			e.stopPropagation();
			this.show($(e.currentTarget));
		});
	}

	show($trigger) {
		this.hide();
		const $body = this.content($trigger);
		if (!$body) return;
		const $pop = $('<div class="qbs-status-pop"></div>').append($body).appendTo("body");
		$pop.on("mouseenter", () => clearTimeout(this.timer));
		$pop.on("mouseleave", () => this.hide());
		// A click on a link goes to the link. The popover closes on the next tick, because the
		// browser follows the link after the click event ends.
		$pop.on("click", (e) => {
			e.stopPropagation();
			setTimeout(() => this.hide());
		});
		// position: fixed and getBoundingClientRect() both use the viewport, so no scroll offset is
		// necessary. The popover is measured at the top left first, at the width of its content, so a
		// place near the right edge cannot squeeze it. Then it moves back inside the screen.
		$pop.css({ top: 0, left: 0 });
		const rect = $trigger[0].getBoundingClientRect();
		const left = Math.min(rect.left, window.innerWidth - $pop.outerWidth() - 12);
		// With no room under the trigger, the popover opens above it.
		const below = rect.bottom + 6 + $pop.outerHeight() <= window.innerHeight - 12;
		const top = below ? rect.bottom + 6 : Math.max(12, rect.top - 6 - $pop.outerHeight());
		$pop.css({ top, left: Math.max(12, left) });
		this.$pop = $pop;
		$(document).on("click.qbsStatusPop", () => this.hide());
	}

	// A delay only moves the hide later. Each other call hides the popover now.
	hide(delay) {
		clearTimeout(this.timer);
		if (delay) {
			this.timer = setTimeout(() => this.hide(), delay);
			return;
		}
		this.$pop?.remove();
		this.$pop = null;
		$(document).off("click.qbsStatusPop");
	}
};
