frappe.provide("quickbooks_integration.parts");

// The proposed chart of accounts (design of 20 Dec 2026). Gap: the DataTable tree view and the
// desk tree view cannot drag a row to another parent before anything is saved.
//
// - A group row folds its children. A group under a root can get a new group ("Add Group").
// - An account row shows its number, name, entries, and how it got there (with the rule in a
//   tooltip). The handle on the left shows on hover and on focus. Drag it onto a group, or onto an
//   account of another group, to move the account. A click on it opens the group picker
//   (frappe.ui.combobox), so the keyboard can move an account too.
// - The drag uses pointer events, so it works with a mouse, a pen and a finger.
//
//   const tree = quickbooks_integration.parts.account_tree($parent, {
//       groups: [{ id, label, parent, is_new }],
//       accounts: [{ id, num, name, group, entries, how, rule }],
//       on_move: (account, group) => {}, on_add_group: (parent, label) => {},
//   });
//   tree.render();

const P = quickbooks_integration.parts;

P.account_tree = ($parent, opts) => {
	const $box = $('<div class="qbd-box qbd-tree"></div>').appendTo($parent);
	const closed = {};
	const state = { query: "", picker: null, adding: null, drop: null };
	const kids = (id) => opts.groups.filter((g) => g.parent === id);
	const path = (id) => {
		const g = opts.groups.find((x) => x.id === id);
		return g ? (g.parent ? path(g.parent) + " › " : "") + g.label : "";
	};
	const visible = (a) => !state.query || `${a.num} ${a.name}`.toLowerCase().includes(state.query);
	const has_hit = (id) => opts.accounts.some((a) => a.group === id && visible(a)) || kids(id).some((c) => has_hit(c.id));

	const move = (account_id, group_id) => {
		const a = opts.accounts.find((x) => x.id === account_id);
		if (!a || a.group === group_id) return;
		a.group = group_id;
		a.how = __("Moved by you");
		opts.on_move && opts.on_move(a, group_id);
		frappe.ui.toast({ message: __("{0} moved to {1}.", [a.name, path(group_id)]) });
	};

	const group_row = (g, depth) => {
		const open = state.query ? true : closed[g.id] === undefined ? depth < 1 : !closed[g.id];
		const $row = $(`<div class="qbd-tree-group depth-${Math.min(depth, 1)}"></div>`).attr("data-drop", g.id);
		$row.css("padding-left", 18 + depth * 22 + "px").toggleClass("drop-on", state.drop === g.id);
		const $t = $('<button type="button" class="qbd-tree-toggle"></button>').attr("aria-expanded", open ? "true" : "false");
		$t.append(P.chevron(open), $("<span></span>").text(g.label));
		if (g.is_new) $('<span class="qbd-small"></span>').text(__("New group")).appendTo($t);
		$t.on("click", () => ((closed[g.id] = open), render()));
		$row.append($t);
		if (depth >= 1) P.text_link({ label: __("Add Group"), small: true, onclick: () => ((state.adding = g.id), render()) }).appendTo($row);
		$box.append($row);
		if (state.adding === g.id) add_row(g, depth);
		return open;
	};

	const add_row = (g, depth) => {
		const $r = $('<div class="qbd-tree-add"></div>').css("padding-left", 40 + depth * 22 + "px").appendTo($box);
		const $in = $('<input type="text" class="form-control input-xs">').attr({ placeholder: __("Name of the new group"), "aria-label": __("Name of the new group") }).appendTo($r);
		frappe.ui.button({ label: __("Add"), onclick: () => {
			const label = ($in.val() || "").trim();
			if (!label) return;
			opts.groups.push({ id: "new-" + opts.groups.length, label, parent: g.id, is_new: true });
			state.adding = null;
			closed[g.id] = false;
			opts.on_add_group && opts.on_add_group(g, label);
			render();
		} }).appendTo($r);
		P.text_link({ label: __("Cancel"), onclick: () => ((state.adding = null), render()) }).appendTo($r);
		setTimeout(() => $in.trigger("focus"), 0);
	};

	const account_row = (a, depth) => {
		const $row = $('<div class="qbd-tree-acct"></div>').attr("data-drop", a.group);
		$row.css("padding-left", 40 + depth * 22 + "px").toggleClass("drop-on", state.drop === a.group);
		const $grip = $('<button type="button" class="qbd-grip"></button>').attr({ "data-drag": a.id, "aria-label": __("Move {0}", [a.name]) });
		$grip.append(P.icon("grip-vertical", "sm"));
		frappe.ui.tooltip($grip, { text: __("Drag to another group, or click to pick one") });
		$grip.on("click", () => {
			if (drag.just_dropped) return (drag.just_dropped = false);
			state.picker = state.picker === a.id ? null : a.id;
			render();
		});
		$row.append(
			$grip,
			$('<span class="qbd-tree-num"></span>').text(a.num || "—"),
			$('<span class="qbd-tree-name"></span>').text(a.name),
			$('<span class="qbd-tree-entries"></span>').text(a.entries),
			$('<span class="qbd-tree-how"></span>').append($("<span></span>").text(a.how), P.info(a.rule))
		);
		$box.append($row);
		if (state.picker === a.id) picker_row(a, depth);
	};

	const picker_row = (a, depth) => {
		const $r = $('<div class="qbd-tree-pick"></div>').css("padding-left", 40 + depth * 22 + 66 + "px").appendTo($box);
		$('<span class="qbd-muted-6"></span>').text(__("Move to")).appendTo($r);
		const leaves = opts.groups.filter((g) => g.parent || !kids(g.id).length);
		frappe.ui
			.combobox({ options: leaves.map((g) => ({ label: path(g.id), value: g.id })), value: a.group,
				on_change: (value) => { move(a.id, value); render(); } })
			.appendTo($('<div class="qbd-pick"></div>').appendTo($r));
		frappe.ui.button({ label: __("Done"), onclick: () => ((state.picker = null), render()) }).appendTo($r);
	};

	const walk = (g, depth) => {
		if (state.query && !has_hit(g.id)) return;
		if (!group_row(g, depth)) return;
		kids(g.id).forEach((c) => walk(c, depth + 1));
		opts.accounts
			.filter((a) => a.group === g.id && visible(a))
			.sort((x, y) => (x.num || "z").localeCompare(y.num || "z") || x.name.localeCompare(y.name))
			.forEach((a) => account_row(a, depth));
	};

	const render = () => {
		$box.empty();
		opts.groups.filter((g) => !g.parent).forEach((g) => walk(g, 0));
	};

	// The drag: a pointer down on a handle, a move of 5px starts it, a label follows the pointer,
	// the group under the pointer shows a frame, and the release moves the account there.
	const drag = { start: null, ghost: null, just_dropped: false };
	const target = (e) => {
		const el = document.elementFromPoint(e.clientX, e.clientY);
		const z = el && el.closest("[data-drop]");
		return z && $box[0].contains(z) ? z.getAttribute("data-drop") : null;
	};
	const end = () => {
		drag.ghost && drag.ghost.remove();
		drag.ghost = null;
		drag.start = null;
		document.body.classList.remove("qbd-dragging");
	};
	$box.on("pointerdown", "[data-drag]", (e) => {
		if (e.button !== 0) return;
		drag.just_dropped = false;
		drag.start = { id: e.currentTarget.getAttribute("data-drag"), x: e.clientX, y: e.clientY, on: false };
	});
	$(document).on("pointermove.qbd-tree", (e) => {
		const s = drag.start;
		if (!s) return;
		if (!s.on) {
			if (Math.abs(e.clientX - s.x) + Math.abs(e.clientY - s.y) < 5) return;
			s.on = true;
			const a = opts.accounts.find((x) => x.id === s.id);
			drag.ghost = $('<div class="qbd-drag-ghost"></div>').text(`${a.num ? a.num + " " : ""}${a.name}`).appendTo(document.body)[0];
			document.body.classList.add("qbd-dragging");
		}
		e.preventDefault();
		drag.ghost.style.left = e.clientX + 12 + "px";
		drag.ghost.style.top = e.clientY + 8 + "px";
		const g = target(e);
		if (g !== state.drop) {
			state.drop = g;
			$box.find(".drop-on").removeClass("drop-on");
			if (g) $box.find(`[data-drop="${CSS.escape(g)}"]`).addClass("drop-on");
		}
	});
	$(document).on("pointerup.qbd-tree pointercancel.qbd-tree", (e) => {
		const s = drag.start;
		if (!s) return;
		end();
		if (!s.on) return;
		drag.just_dropped = true;
		const g = e.type === "pointerup" ? target(e) : null;
		state.drop = null;
		if (g) move(s.id, g);
		render();
	});

	return {
		render,
		search: (q) => ((state.query = (q || "").toLowerCase()), render()),
		destroy: () => $(document).off(".qbd-tree"),
	};
};

// The rules of "How ERPNext Places Each Account": one card for each root, each rule a row
// (QuickBooks type → ERPNext group). Gap: no explorer card holds a list of mappings.
// groups: [{ root, rules: [{ type, detail, group, is_new }] }]
P.rule_cards = ($parent, { groups, note }) => {
	const $grid = $('<div class="qbd-rules"></div>').appendTo($parent);
	groups.forEach((g) => {
		const $c = $('<div class="qbd-rule-card"></div>').appendTo($grid);
		$('<b class="qbd-rule-root"></b>').text(g.root).appendTo($c);
		g.rules.forEach((r) => {
			const $r = $('<div class="qbd-rule"></div>').appendTo($c);
			$('<span class="qbd-rule-side"></span>').append(P.mark("qbo"), $("<span></span>").text(r.type), r.detail ? $('<span class="qbd-small"></span>').text("› " + r.detail) : null).appendTo($r);
			$('<span class="qbd-rule-arrow"></span>').append(P.icon("arrow-right", "xs")).appendTo($r);
			$('<span class="qbd-rule-side"></span>').append(P.mark("erp"), $("<span></span>").text(r.group), r.is_new ? $('<span class="qbd-small"></span>').text(__("New")) : null).appendTo($r);
		});
	});
	if (note) $('<span class="qbd-small"></span>').text(note).appendTo($parent);
	return $grid;
};
