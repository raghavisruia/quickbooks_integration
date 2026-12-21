// QuickBooks Setup, step Accounts: the view "Proposed Structure" (design of 20 Dec 2026, OI-19).
// Loaded through page_js after steps_accounts.js. The tree is quickbooks_integration.parts
// .account_tree: drag an account by the handle on its left (or click the handle to pick a group),
// add a group under a group. Each change goes to the server, which keeps the plan. The rules of the
// placement are in a folded section below the tree.

const QBS_HOW = { rule: __("By rule"), moved: __("Moved by you"), standard: __("Standard") };

class QuickBooksSetupAccountsTree {
	paint_accounts_tree() {
		const P = quickbooks_integration.parts;
		const $head = $('<div class="qbs-acc-tree-head"></div>').appendTo(this.$body);
		$('<span class="qbs-acc-tree-title"></span>').text(__("Proposed Structure")).appendTo($head);
		const search = frappe.ui.form.make_control({
			df: { fieldtype: "Data", fieldname: "account_search", placeholder: __("Search an account name or number") },
			parent: $('<div class="qbs-acc-search"></div>').appendTo($head),
			render_input: true,
			only_input: true,
		});
		search.refresh();
		quickbooks_integration.parts.search_icon(search);
		const $tree = $('<div class="qbs-acc-tree"></div>').appendTo(this.$body);
		if (this.accounts_tree) this.accounts_tree.destroy();
		const tree = (this.accounts_tree = P.account_tree($tree, {
			groups: this.chart.tree.groups.map((g) => ({ id: g.id, label: g.label, parent: g.parent || null, is_new: !!g.is_new })),
			accounts: this.chart.tree.accounts.map((a) => ({
				id: a.id,
				num: a.num,
				name: a.off ? __("{0} (off)", [a.name]) : a.name,
				group: a.group,
				entries: a.entries,
				how: QBS_HOW[a.how] || a.how,
				rule: a.how === "standard" ? a.rule : __("QuickBooks type: {0}", [a.rule]),
			})),
			on_move: (account, group) => this.move_account(account, group),
			on_add_group: (parent, label) => this.add_account_group(parent, label),
		}));
		tree.render();
		search.$input.on("input", frappe.utils.debounce(() => tree.search(search.$input.val()), 200));
		P.section(this.$body, {
			title: __("How ERPNext Places Each Account"),
			hint: __("Each QuickBooks type and detail type always gives the same ERPNext group. No rule reads an account name."),
			open: false,
			render_body: ($b) => {
				P.rule_cards($('<div class="qbs-acc-rules"></div>').appendTo($b), {
					groups: this.chart.rules.map((g) => ({ root: g.root, rules: g.rules.map((r) => ({ type: r.type, detail: r.detail, group: r.group, is_new: r.is_new })) })),
					note: __("A QuickBooks sub-account stays under its QuickBooks parent, which becomes a group."),
				});
			},
		}).addClass("qbs-acc-rules-box");
	}

	// Only an account from QuickBooks moves here; a standard ERPNext account goes back to its group.
	move_account(account, group) {
		if (!String(account.id).startsWith("qbo:")) {
			frappe.ui.toast({ message: __("Only an account from QuickBooks can move in this step."), type: "warning" });
			return this.paint_accounts();
		}
		this.call("move_chart_account", { connection: this.connection, account: account.id, group })
			.then((state) => {
				this.chart = state;
				this.paint_accounts_stats();
			})
			.catch(() => this.paint_accounts());
	}

	add_account_group(parent, label) {
		this.call("add_chart_group", { connection: this.connection, parent: parent.id, label })
			.then((state) => {
				this.chart = state;
				this.paint_accounts();
				frappe.ui.toast({ message: __("Group {0} added under {1}.", [label, parent.label]) });
			})
			.catch(() => this.paint_accounts());
	}
}

qbs_add_steps(QuickBooksSetupAccountsTree);
