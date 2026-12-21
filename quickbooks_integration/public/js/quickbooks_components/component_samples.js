// Part 2 of the QuickBooks Components page: the parts built by hand, each with sample data in the
// form the design uses it. Sample data only; nothing is read or saved.

frappe.provide("quickbooks_integration");

quickbooks_integration.component_samples = (page) => {
	const P = quickbooks_integration.parts;
	const toast = (message) => frappe.ui.toast({ message });

	page.item(__("1. Resolve Card"), __("built by hand: resolve_card.js"), __("Accounts (Pending to Review), Taxes (Pending to Review)"), ($d) => {
		P.resolve_card($d, {
			heading: __("Deleted in QuickBooks, Not Used"),
			hint: __("QuickBooks keeps a deleted account as inactive, and ERPNext reads it too."),
			left_caption: __("QuickBooks"), right_caption: __("ERPNext"),
			rows: [
				{ left: { text: "39004 Paid-in Capital", note: __("Inactive") }, right: { old: "Cash In Hand", text: __("Left out"), note: __("0 entries") } },
				{ left: { text: "Loan to Officer", note: __("Inactive") }, right: { old: "Cash In Hand", text: __("Left out"), note: __("0 entries") } },
				{ left: { text: "Interest Paid", note: __("Inactive") }, right: { old: "Other Expenses", text: __("Left out"), note: __("0 entries") } },
			],
			suggested: { title: __("Leave Them Out"), why: __("QuickBooks deleted them and no entry posts to them, so the chart is cleaner without them. No balance changes.") },
			other: { title: __("Keep Them Turned Off"), why: __("The accounts come in, turned off, so no new entry can use them.") },
			on_choose: (choice) => choice === "suggested"
				? { title: __("Leave Them Out"), text: __("The 3 deleted accounts are left out.") }
				: { title: __("Keep Them Turned Off"), text: __("The 3 deleted accounts come in, turned off.") },
		});
		P.resolve_card($d, {
			heading: __("Same Number Twice"),
			hint: __("Two QuickBooks accounts use one number. ERPNext needs a different number for each."),
			left_caption: __("QuickBooks"), right_caption: __("ERPNext"),
			rows: [
				{ left: { num: "20200", text: "Notes Payable - Bank (liability)", note: __("18 entries") }, right: { text: "20200 · Loans (Liabilities) · " + __("no change") } },
				{ left: { num: "20200", text: "Notes Payable - Bank (asset, Cash)", note: __("3 entries") }, right: { old: "Cash In Hand", text: __("Entries move to the liability, then off") } },
			],
			suggested: { title: __("Move the Entries"), why: __("It is one note payable. A Journal Entry moves the 3 asset entries to the liability, then the asset account is turned off.") },
			other: { title: __("Give the Asset a New Number"), why: __("Keep both accounts. The asset account gets the next free number.") , input: { label: __("New number"), value: "20201" } },
			on_choose: (choice, value) => choice === "suggested"
				? { title: __("Move the Entries"), text: __("A Journal Entry moves the 3 entries to the liability.") }
				: { title: __("Give the Asset a New Number"), text: __("The asset account is now {0}.", [value]) },
		});
		P.resolve_card($d, {
			heading: __("Repeated Names"),
			hint: __("Two QuickBooks tax codes have one name. ERPNext needs a different template name for each."),
			left_caption: __("QuickBooks"), right_caption: __("ERPNext"),
			rows: [
				{ left: { text: "DC", note: "5.75%" }, right: { old: "DC (QuickBooks)", text: "DC 5.75%", note: "- APC" } },
				{ left: { text: "DC", note: "6%" }, right: { old: "DC", text: "DC 6%", note: "- APC" } },
			],
			suggested: { title: __("Rename Both"), why: __("ERPNext needs a different template name for each code. The new names add what tells them apart.") },
			other: { title: __("Keep the Names"), why: __("The second template keeps “(QuickBooks)” in its name.") },
			done: { title: __("Rename Both"), text: __("The templates are DC 5.75% and DC 6%.") },
			on_choose: () => ({ title: __("Rename Both"), text: __("The templates are DC 5.75% and DC 6%.") }),
		});
	});

	page.item(__("2. Folding Section, Group Strip and Pattern Row"), __("built by hand: design_parts.js, record_rows.js"), __("Exceptions (Data Patterns)"), ($d) => {
		P.section($d, {
			title: __("Data Patterns"), hint: __("Records that share one cause. One choice fixes all of them."),
			render_body: ($b) => {
				P.band($b, { label: __("Write-Offs"), hint: __("Minus lines on an account with the treatment Write-Off.") });
				P.pattern_row($b, { title: __("Write-Off Added After Payment"), why: __("An invoice got a minus line on a write-off account after it was paid."), rule: __("line on a Write-Off account, added in an edit after the first payment"), count: __("719 records"), types: __("Invoices"), amount: "$33,489.53", scope: __("1 account"), action: __("Choose a Fix"), onclick: () => toast(__("Opens the pattern screen.")) });
				P.band($b, { label: __("Lines and Accounts"), hint: __("Lines that ERPNext cannot hold as they are.") });
				P.pattern_row($b, { title: __("Discount on a Bill"), why: __("A bill has a minus line for a supplier discount."), rule: __("minus line on an expense account"), count: __("42 records"), types: __("Bills"), amount: "$1,204.00", scope: __("3 accounts"), action: __("Review the Suggestion"), onclick: () => toast(__("Opens the pattern screen.")) });
			},
		});
	});

	page.item(__("3. Record Row"), __("built by hand: record_rows.js"), __("Exceptions (Individual Records)"), ($d) => {
		P.section($d, {
			title: __("Individual Records"), hint: __("Records that stop for a cause of their own."),
			render_body: ($b) => {
				const menu = [{ label: __("Retry Now"), onclick: () => toast(__("Retry started.")) }, { label: __("Skip This Record") }];
				P.band($b, { label: __("Missing Records"), hint: __("A record points to another record that is not in ERPNext.") });
				P.record_row($b, { dir: "in", type: __("Invoice"), record: { label: "Invoice 1203", system: "qbo", href: "#" }, amount: "1,200.00", reason: __("The customer Blue Lake Farms is not in ERPNext."), menu, on_resolve: () => toast(__("Opens the guide.")) });
				P.record_row($b, { dir: "out", type: __("Payment"), record: { label: "ACC-PAY-2026-00012", system: "erp", href: "#" }, amount: "450.00", reason: __("QuickBooks refused the payment: the invoice is closed."), menu, on_resolve: () => toast(__("Opens the guide.")) });
				P.band($b, { label: __("Deleted in QuickBooks") });
				P.record_row($b, { dir: "in", type: __("Bill"), record: { label: "Bill 88", system: null }, amount: "75.00", reason: __("QuickBooks deleted the bill after the move."), menu, on_resolve: () => toast(__("Opens the guide.")) });
			},
		});
	});

	page.item(__("4. Guide Steps"), __("the numbered checklist (SPEC 4.4)"), __("the Resolve guide of a record"), ($d) => {
		P.checklist($d, {
			steps: [
				{ title: __("See the Cause"), summary: __("Blue Lake Farms is missing"), render: ($b, next) => {
					$('<span class="qbd-muted-7"></span>').text(__("The invoice points to the customer Blue Lake Farms, which is not in ERPNext.")).appendTo($b);
					frappe.ui.button({ label: __("Continue"), variant: "solid", onclick: next }).appendTo($("<div></div>").appendTo($b));
				} },
				{ title: __("Choose the Fix"), summary: __("Bring the customer in"), render: ($b, next) => {
					qbs_radio_cards($b, { label: __("Fix"), value: "bring", css_class: "qbs-radio-row", options: [{ value: "bring", title: __("Bring the Customer In"), description: __("ERPNext reads it from QuickBooks.") }, { value: "map", title: __("Use Another Customer"), description: __("Pick one in ERPNext.") }] });
					frappe.ui.button({ label: __("Continue"), variant: "solid", onclick: next }).appendTo($("<div></div>").appendTo($b));
				} },
				{ title: __("Retry the Record"), summary: __("Invoice 1203 came in"), render: ($b, next) => {
					$('<span class="qbd-small"></span>').text(__("Nothing goes to QuickBooks.")).appendTo($b);
					frappe.ui.button({ label: __("Retry Now"), variant: "solid", onclick: next }).appendTo($("<div></div>").appendTo($b));
				} },
			],
			on_finish: () => frappe.ui.toast({ message: __("Invoice 1203 came in."), type: "success" }),
		});
	});

	page.item(__("5. Check Rows"), __("built by hand: record_rows.js (check_row)"), __("Move Data (Check Your Data)"), ($d) => {
		const $box = $('<div class="qbd-box"></div>').appendTo($d);
		P.band($box, { label: __("Accounts and Lines"), hint: __("Lines that ERPNext cannot hold as they are."), aside: __("1 to choose"), flush: true });
		P.check_row($box, { state: "open", text: __("Accounts with No Treatment"), count: __("3 accounts"), action: __("Set Treatments") });
		P.check_row($box, { state: "done", text: __("Write-Off Added After Payment"), rule: __("Journal Entry on the invoice date"), count: __("719 records"), action: __("See the Rule") });
		P.band($box, { label: __("Customers and Suppliers"), aside: __("Ready"), flush: true });
		P.check_row($box, { state: "done", text: __("Supplier Tax IDs"), rule: __("298 of 312 matched"), count: __("312 suppliers"), action: __("See the Tax IDs") });
	});

	page.item(__("6. Numbered Rows"), __("built by hand: record_rows.js (step_row)"), __("Move Data (Before the Sync Starts)"), ($d) => {
		const $box = $('<div class="qbd-box"></div>').appendTo($d);
		P.step_row($box, { num: 1, state: "done", title: __("No Exceptions"), line: __("Every record came in."), actions: [{ icon: "arrow-right", tooltip: __("Open Exceptions") }] });
		P.step_row($box, { num: 2, state: "open", title: __("Books Do Not Match"), line: __("2 of 6 checks differ."), render_more: ($t) => P.text_link({ label: __("Show the Checks"), small: true }).appendTo($t), actions: [{ icon: "refresh-cw", tooltip: __("Check the books again") }, { icon: "arrow-right", tooltip: __("Open the books check") }] });
	});

	page.item(__("7. Account Tree with the Drag Handle"), __("built by hand: account_tree.js"), __("Accounts (Proposed Structure)"), ($d) => {
		const groups = [
			{ id: "A", label: __("Assets") }, { id: "a1", label: __("Current Assets"), parent: "A" }, { id: "a2", label: __("Bank Accounts"), parent: "a1" }, { id: "a3", label: __("Fixed Assets"), parent: "A" },
			{ id: "L", label: __("Liabilities") }, { id: "l1", label: __("Duties and Taxes"), parent: "L" },
			{ id: "Q", label: __("Equity") },
		];
		const accounts = [
			{ id: "x1", num: "10100", name: "Operating Bank", group: "a2", entries: __("32 entries"), how: __("By rule"), rule: __("QuickBooks type: Bank › Checking") },
			{ id: "x2", num: "15000", name: "Equipment", group: "a3", entries: __("4 entries"), how: __("By rule"), rule: __("QuickBooks type: Fixed Asset › Machinery and Equipment") },
			{ id: "x3", num: "39003", name: "Common Stock", group: "Q", entries: __("1 entry"), how: __("By rule"), rule: __("QuickBooks type: Equity › Common Stock") },
			{ id: "x4", num: "", name: "Capital Stock", group: "Q", entries: __("No entries"), how: __("Standard"), rule: __("ERPNext standard account") },
			{ id: "x5", num: "23100", name: "Sales Tax Payable", group: "l1", entries: __("22 entries"), how: __("By rule"), rule: __("QuickBooks type: Other Current Liability › Sales Tax Payable") },
		];
		const $search = $('<div class="qbc-title-row"></div>').appendTo($d);
		$('<b></b>').text(__("Proposed Structure")).appendTo($search);
		const c = frappe.ui.form.make_control({ df: { fieldtype: "Data", placeholder: __("Search an account name or number") }, parent: $('<div class="qbc-search"></div>').appendTo($search), render_input: true, only_input: true });
		c.refresh();
		const tree = P.account_tree($d, { groups, accounts });
		c.$input.on("input", () => tree.search(c.$input.val()));
		tree.render();
		P.section($d, {
			title: __("How ERPNext Places Each Account"), hint: __("Fixed rules from the QuickBooks type. No rule reads an account name."), open: false,
			render_body: ($b) => {
				const $pad = $('<div class="qbc-pad"></div>').appendTo($b);
				P.rule_cards($pad, {
					groups: [
						{ root: __("Assets"), rules: [{ type: "Bank", group: __("Bank Accounts") }, { type: "Other Current Asset", detail: "Inventory", group: __("Stock Assets") }, { type: "Fixed Asset", detail: "Accumulated Depreciation", group: __("Accumulated Depreciation"), is_new: true }] },
						{ root: __("Liabilities"), rules: [{ type: "Credit Card", group: __("Credit Cards"), is_new: true }, { type: "Other Current Liability", detail: "Sales Tax Payable", group: __("Duties and Taxes") }] },
					],
					note: __("A QuickBooks sub-account stays under its QuickBooks parent, which becomes a group."),
				});
			},
		});
	});

	page.item(__("8. Tax Code Cards"), __("built by hand: tax_cards.js"), __("Taxes (Successfully Imported)"), ($d) => {
		const $box = $('<div class="qbd-box"></div>').appendTo($d);
		const $intro = $('<div class="qbc-tax-intro"></div>').appendTo($box);
		$("<span></span>").text(__("Each QuickBooks tax code becomes one ERPNext tax template. Each part of its rate becomes one tax row in that template.")).appendTo($intro);
		P.rate_legend().appendTo($intro);
		const choices = ["VA-Alexandria City-57310", "VA-Arlington-57310", "VA-Caroline"];
		P.group_toggle($box, { label: "Virginia", aside: __("Ready"), open: true, render_body: ($b) => {
			P.rate_card($b, { name: "VA-Alexandria City-57310", rate: 6, parts: [{ label: "Virginia State", kind: "state", pct: 4.3 }, { label: "Northern Virginia District", kind: "district", pct: 0.7 }, { label: "Alexandria City", kind: "city", pct: 1 }], template: "VA-Alexandria City-57310", choices, line: __("3 tax rows · Not used yet") });
			P.rate_card($b, { name: "VA-Caroline", rate: 5.3, parts: [{ label: "Virginia State", kind: "state", pct: 4.3 }, { label: "Caroline County", kind: "county", pct: 1 }], template: "VA-Caroline", choices, line: __("2 tax rows · Used on 4 invoices") });
			P.rate_card($b, { name: "Out of scope", rate: 0, parts: [], template: __("No template"), choices, line: __("No tax row") });
		} });
		P.group_toggle($box, { label: "Texas", aside: __("Ready"), render_body: ($b) => {
			P.rate_card($b, { name: "TX-Houston", rate: 8.25, parts: [{ label: "Texas State", kind: "state", pct: 6.25 }, { label: "Houston City", kind: "city", pct: 1 }, { label: "Houston Mta District", kind: "district", pct: 1 }], template: "TX-Houston", choices, line: __("3 tax rows · Not used yet") });
		} });
	});

	page.item(__("9. Direction Mark and Record Link"), __("built by hand: record_rows.js (direction, record_link)"), __("Exceptions rows"), ($d) => {
		const $r = $('<div class="qbc-row"></div>').appendTo($d);
		$r.append(P.direction("in"), P.direction("out"), P.record_link({ label: "Invoice 1203", system: "qbo", href: "#" }), P.record_link({ label: "SINV-2026-00041", system: "erp", href: "#" }));
	});

	page.item(__("10. Text Link"), __("built by hand: design_parts.js (text_link)"), __("Change, Use This Instead, Add Group, Show the Checks"), ($d) => {
		const $r = $('<div class="qbc-row"></div>').appendTo($d);
		$r.append(P.text_link({ label: __("Change"), small: true }), P.text_link({ label: __("Use This Instead") }), P.text_link({ label: __("Add Group"), small: true }));
	});
};
