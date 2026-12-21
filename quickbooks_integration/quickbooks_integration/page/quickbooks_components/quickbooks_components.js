// QuickBooks Components: one page with every part of the review design of 20 Dec 2026 (canvas
// "QuickBooks data patterns"), for the owner's review before the build. Part 1 shows the component
// explorer parts as the design uses them; part 2 shows the parts built by hand (the explorer has no
// component for them). The data on this page is sample data; nothing is read or saved.
//
// The setup page's own styles (the rail, the radio rows, the setting row) load from the page
// itself, so this page shows them exactly as the setup shows them.

frappe.pages["quickbooks-components"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("QuickBooks Components"), single_column: true });
	// frappe.ui.stat_card loads on demand, as the component explorer loads it (LAZY_BUNDLES).
	Promise.all([load_setup_styles(), frappe.require(["desk_charts.bundle.js", "desk_charts.bundle.css"])]).then(() => new QuickBooksComponents(page));
};

function load_setup_styles() {
	return frappe
		.call({ method: "frappe.desk.desk_page.getpage", args: { name: "quickbooks-setup" } })
		.then((r) => {
			const style = r.docs && r.docs[0] && r.docs[0].style;
			if (style) frappe.dom.set_style(style, "quickbooks-setup-styles");
		});
}

class QuickBooksComponents {
	constructor(page) {
		this.page = page;
		this.$body = $('<div class="qbc-page"></div>').appendTo(page.main);
		$('<p class="qbc-lede"></p>')
			.text(__("Every part of the new design, with sample data. Part 1 uses components of the component explorer. Part 2 lists the parts that the component explorer has no component for."))
			.appendTo(this.$body);
		this.part(__("Part 1. Component Explorer Parts"));
		this.explorer_parts();
		this.part(__("Part 2. Parts Built by Hand"));
		quickbooks_integration.component_samples(this);
	}

	part(title) {
		$('<h2 class="qbc-part"></h2>').text(title).appendTo(this.$body);
	}

	// One numbered item: its name, the component it uses, where the design uses it, and the demo.
	item(name, source, used_on, render) {
		const $item = $('<section class="qbc-item"></section>').appendTo(this.$body);
		const $head = $('<div class="qbc-item-head"></div>').appendTo($item);
		$('<h3 class="qbc-item-title"></h3>').text(name).appendTo($head);
		$('<span class="qbc-item-source"></span>').text(source).appendTo($head);
		$('<p class="qbc-item-used"></p>').text(__("Used on: {0}", [used_on])).appendTo($item);
		const $demo = $('<div class="qbc-demo"></div>').appendTo($item);
		render($demo);
		return $item;
	}

	explorer_parts() {
		const P = quickbooks_integration.parts;
		this.item(__("Step Bar"), "frappe.ui.Progress (intervals) + step captions (SPEC 4.4)", __("every setup step"), ($d) => {
			const steps = [__("Before You Start"), __("Connect"), __("Company"), __("Accounts"), __("Migration"), __("Taxes & Fields"), __("Move Data")];
			const progress = new frappe.ui.Progress({ intervals: true, interval_count: steps.length });
			progress.set_value((4 / steps.length) * 100);
			$('<div class="qbs-rail"></div>').append(progress.$el).appendTo($d);
			const $c = $('<ol class="qbs-rail-captions"></ol>').appendTo($d);
			steps.forEach((s, i) => $("<li></li>").append($('<button type="button" class="qbs-rail-caption"></button>').text(s).toggleClass("filled", i <= 3).toggleClass("active", i === 3)).appendTo($c));
		});
		this.item(__("Page Heading with an Action"), "frappe.ui.button (ghost, icon)", __("Accounts (Preview, Back to Review), Taxes (Fetch Updates)"), ($d) => {
			[[__("Review Your Chart of Accounts"), __("Preview"), "eye"], [__("Review Your Chart of Accounts"), __("Back to Review"), "arrow-left"], [__("Review Tax Templates"), __("Fetch Updates"), "refresh-cw"]].forEach(([title, label, icon]) => {
				const $h = $('<div class="qbc-title-row"></div>').appendTo($d);
				$('<h1 class="qbs-title"></h1>').text(title).appendTo($h);
				P.icon_action({ label, icon, tooltip: label === __("Fetch Updates") ? __("Read the tax codes from QuickBooks again") : null, onclick: () => frappe.ui.toast({ message: label }) }).appendTo($h);
			});
		});
		this.item(__("Summary Figures"), "frappe.ui.stat_card", __("Accounts, Taxes, Exceptions"), ($d) => {
			const $g = $('<div class="qbc-grid-3"></div>').appendTo($d);
			[[__("QuickBooks Accounts"), "229", __("Placed by rule in 23 groups")], [__("Moved by You"), "0", __("Move any account in the structure")], [__("Pending to Review"), "7", __("Items to resolve before you apply")]].forEach(([label, value, caption]) =>
				frappe.ui.stat_card({ label, value, caption }).appendTo($g));
			const $g2 = $('<div class="qbc-grid-3"></div>').appendTo($d);
			frappe.ui.stat_card({ label: __("Manual Review"), value: "12", caption: __("1,840 records") }).appendTo($g2);
			frappe.ui.stat_card({ label: __("Auto-Resolved"), value: "3", caption: __("Suggestion awaiting approval") }).appendTo($g2);
			const $sync = $('<div class="qbd-card qbc-sync-card"></div>').appendTo($g2);
			$('<span class="qbd-muted-6"></span>').text(__("Resolve the Manual Review items, then continue.")).appendTo($sync);
			frappe.ui.button({ label: __("Continue Sync"), variant: "solid", disabled: true, tooltip: __("Resolve the Manual Review items first.") }).appendTo($sync);
		});
		this.item(__("Tabs"), "frappe.ui.tabs", __("Exceptions, Taxes"), ($d) => {
			frappe.ui.tabs({ tabs: [{ label: __("Manual Review") }, { label: __("Auto-Resolved") }, { label: __("All") }] }).addClass("qbd-view-tabs").appendTo($d);
			frappe.ui.tabs({ tabs: [{ label: __("Review") }, { label: __("Successfully Imported") }] }).addClass("qbd-view-tabs").appendTo($d);
		});
		this.item(__("Buttons and the Footer"), "frappe.ui.button", __("every screen: one solid button, the rest subtle"), ($d) => {
			const $f = $('<div class="qbc-foot"></div>').appendTo($d);
			frappe.ui.button({ label: __("Back") }).appendTo($f);
			const $r = $('<div class="qbc-foot-right"></div>').appendTo($f);
			$('<span class="qbd-small"></span>').text(__("Resolve the items to review first.")).appendTo($r);
			frappe.ui.button({ label: __("Review Structure"), variant: "solid", disabled: true, tooltip: __("Resolve the items to review first.") }).appendTo($r);
			const $f2 = $('<div class="qbc-foot"></div>').appendTo($d);
			frappe.ui.button({ label: __("Back") }).appendTo($f2);
			frappe.ui.button({ label: __("Apply Structure"), variant: "solid", onclick: () => frappe.ui.toast({ message: __("Structure applied."), type: "success" }) }).appendTo($f2);
			const $row = $('<div class="qbc-row"></div>').appendTo($d);
			frappe.ui.button({ label: __("Accept"), size: "md" }).appendTo($row);
			P.go({ tooltip: __("Open the pattern") }).appendTo($row);
		});
		this.item(__("Information Icon"), "frappe.ui.tooltip", __("each group heading, each rule"), ($d) => {
			P.heading(__("Deleted in QuickBooks, Not Used"), __("QuickBooks keeps a deleted account as inactive. ERPNext reads it too.")).appendTo($d);
		});
		this.item(__("Row Menu"), "frappe.ui.dropdown", __("Exceptions rows (⋯)"), ($d) => {
			frappe.ui.dropdown({ button: { variant: "ghost", icon: "ellipsis", tooltip: __("More actions") }, options: [{ label: __("Retry Now") }, { label: __("Skip This Record") }, { label: __("Copy the Error") }] }).appendTo($d);
		});
		this.item(__("Picker"), "frappe.ui.combobox", __("Move to (accounts), template (taxes)"), ($d) => {
			frappe.ui.combobox({ options: [__("Assets › Current Assets › Bank Accounts"), __("Liabilities › Current Liabilities › Duties and Taxes"), __("Equity")].map((l) => ({ label: l, value: l })), value: __("Equity") }).appendTo($('<div class="qbd-pick"></div>').appendTo($d));
		});
		this.item(__("Search"), "frappe.ui.form.make_control (Data)", __("Proposed Structure, Successfully Imported"), ($d) => {
			const c = frappe.ui.form.make_control({ df: { fieldtype: "Data", placeholder: __("Search an account name or number") }, parent: $('<div class="qbc-search"></div>').appendTo($d), render_input: true, only_input: true });
			c.refresh();
		});
		this.item(__("Product Marks"), "frappe.ui.avatar", __("each QuickBooks and ERPNext row, link and direction"), ($d) => {
			$('<div class="qbc-row"></div>').append(P.mark("qbo"), $("<span></span>").text("QuickBooks"), P.mark("erp"), $("<span></span>").text("ERPNext")).appendTo($d);
		});
		this.item(__("Choice List"), "qbs_radio_cards (approved 4 Dec 2026), row form", __("the pattern screen, the guide steps"), ($d) => {
			qbs_radio_cards($d, { label: __("Date of the Journal Entry"), value: "invoice", css_class: "qbs-radio-row", options: [
				{ value: "invoice", title: __("Invoice Date"), description: __("The ledgers match QuickBooks month by month.") },
				{ value: "edit", title: __("Date of the Edit"), description: __("Monthly totals differ from QuickBooks.") },
				{ value: "keep", title: __("Keep Them Here"), description: __("Post them by hand.") },
			] });
		});
		this.item(__("Setting Row"), "the setting row (SPEC 4.4)", __("Taxes (Opening Balance Account)"), ($d) => {
			const $row = $('<div class="qbs-setting"><div class="qbs-setting-text"><b></b><p></p></div><div class="qbs-setting-input"></div></div>').appendTo($('<div class="qbd-card qbc-pad"></div>').appendTo($d));
			$row.find("b").text(__("Opening Balance Account"));
			$row.find("p").text(__("The opening balances post against this account. Its balance is zero after the move."));
			$row.find(".qbs-setting-input").append($('<span class="qbc-row"></span>').append(P.mark("erp"), $("<span></span>").text("Temporary Opening")));
		});
		this.item(__("Before and After Table"), "frappe.DataTable", __("the pattern screen, the guide steps"), ($d) => {
			const $t = $('<div class="qbc-table"></div>').appendTo($d);
			new frappe.DataTable($t[0], { columns: [{ name: __("Line"), width: 260 }, { name: __("Account"), width: 220 }, { name: __("Amount"), width: 120, align: "right" }], data: [["Service, 3 months", "Sales", "1,200.00"], ["Bad debt", "Bad Debts", "-50.00"], ["Total", "", "1,150.00"]], layout: "fluid", serialNoColumn: false, checkboxColumn: false, inlineFilters: false });
		});
		this.item(__("Messages and States"), "frappe.ui.toast, frappe.ui.alert, frappe.ui.empty_state, frappe.ui.skeleton", __("after each action; the sync state; empty lists; loading"), ($d) => {
			frappe.ui.button({ label: __("Show a Message"), onclick: () => frappe.ui.toast({ message: __("Common Stock moved to Fixed Assets.") }) }).appendTo($('<div class="qbc-row"></div>').appendTo($d));
			frappe.ui.alert({ title: __("The Sync Is On"), description: __("ERPNext reads changes from QuickBooks every 15 minutes."), theme: "green" }).appendTo($d);
			$('<div class="qbd-card qbc-pad qbd-muted-6"></div>').text(__("Nothing is pending. Click Review Structure to check the structure, then apply it.")).appendTo($d);
			frappe.ui.empty_state({ icon: "check", title: __("No Exceptions"), description: __("Every record came in.") }).appendTo($d);
			const $sk = $('<div class="qbc-grid-3"></div>').appendTo($d);
			for (let i = 0; i < 3; i++) frappe.ui.stat_card({ label: __("Loading"), loading: true }).appendTo($sk);
		});
	}
}
