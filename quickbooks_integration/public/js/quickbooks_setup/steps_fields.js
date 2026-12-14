// Connections: the screen "Bring your custom fields along" (design "QuickBooks Migration v2",
// 4 Dec 2026). It replaces the raw QuickBooks Field Map list. Loaded through page_js.
//
// Two sections, "Fields in ERPNext" and "Fields in QuickBooks": the custom fields of each system,
// each with its map or "Not mapped". A map row has a ⋯ menu (Edit, Remove);
// a row with no map has "Map". "Map a field" opens the same dialog empty. Each change saves at once,
// so the section does not wait on the Continue of the step. The dialog offers only the choices that
// the server accepts; the server checks them again.

const FIELD_METHOD = "quickbooks_integration.quickbooks_integration.page.quickbooks_setup.quickbooks_setup";
const FIELD_DIRECTIONS = {
	Inbound: { icon: "arrow-right", label: __("Into ERPNext") },
	Outbound: { icon: "arrow-left", label: __("Into QuickBooks") },
	Both: { icon: "arrow-left-right", label: __("Both ways") },
};
const OTHER_QBO_FIELD = "__other__";

const FIELD_NOTES = {
	qb: __("Values keep copying into ERPNext after the move."),
	both: __("Values keep copying both ways after the move."),
	none: __("Values copy once, during the move."),
};

class QuickBooksSetupFieldSteps {
	// The screen is optional: Continue opens the Review screen with or without a map.
	render_fields() {
		this.render_custom_fields();
		this.note(this.$body, FIELD_NOTES[this.doc().direction] || FIELD_NOTES.qb);
		this.save_step = () => "review";
	}

	render_custom_fields() {
		const $section = $('<section class="qbs-fields"></section>').appendTo(this.$body);
		this.$fields = $('<div class="qbs-fields-body"></div>').appendTo($section);
		// A skeleton in the shape of the list, so the step does not jump when it loads.
		this.$fields.append($('<div class="qbs-fields-loading"></div>').append([1, 2, 3].map(() => frappe.ui.skeleton({ width: "100%", height: "40px" }))));
		this.load_fields();
	}

	load_fields() {
		return frappe
			.xcall(`${FIELD_METHOD}.get_field_maps`, { connection: this.connection })
			.then((state) => {
				this.field_state = state;
				this.paint_fields();
			})
			.catch(() => this.$fields.empty().append($('<div class="qbs-fieldnote"></div>').text(__("The custom fields could not load. Open the step again."))));
	}

	// Two sections, one for each system: its custom fields, each with the field of the other system
	// that it maps to, or "Not mapped" (owner decision of 14 Dec 2026). A map joins one field of each
	// system, so it shows in both sections. The arrow points the way that the values go.
	paint_fields() {
		const state = this.field_state;
		const can_write = !!state.can_write;
		this.$fields.empty();
		const maps = state.maps.map((m) => ({ kind: "map", map: m }));
		this.field_section({
			title: __("Fields in ERPNext"),
			own: __("ERPNext field"),
			other: __("QuickBooks field"),
			side: "erpnext",
			rows: [...maps, ...state.erpnext_unmapped.map((f) => ({ kind: "erpnext", field: f }))],
			empty: __("The synced documents have no ERPNext custom field."),
			can_write,
		});
		this.field_section({
			title: __("Fields in QuickBooks"),
			own: __("QuickBooks field"),
			other: __("ERPNext field"),
			side: "qbo",
			rows: [...maps, ...state.qbo_unmapped.map((f) => ({ kind: "qbo", field: f }))],
			empty: __("QuickBooks has no custom field on its sales or purchase forms."),
			can_write,
		});
		if (can_write) {
			this.$fields.append(frappe.ui.button({ label: __("Map another field"), icon: "plus", variant: "subtle", onclick: () => this.field_dialog({}) }));
		}
	}

	field_section({ title, own, other, side, rows, empty, can_write }) {
		const $section = $('<div class="qbs-field-section"></div>').appendTo(this.$fields);
		$('<h3 class="qbs-field-section-title"></h3>').text(title).appendTo($section);
		if (!rows.length) {
			$('<div class="qbs-fieldnote"></div>').text(empty).appendTo($section);
			return;
		}
		const $list = $('<div class="qbs-box qbs-field-list" role="table"></div>').appendTo($section);
		const $head = $('<div class="qbs-field-row qbs-field-head" role="row"></div>').appendTo($list);
		$head.append($("<span></span>").text(own), $("<span></span>"), $("<span></span>").text(other), $("<span></span>"));
		rows.forEach((row) => this.field_row($list, row, side, can_write));
	}

	// One row: the field of this section's system, the arrow of the copy, the field of the other
	// system or "Not mapped", and the action.
	field_row($list, row, side, can_write) {
		const $row = $('<div class="qbs-field-row" role="row"></div>').appendTo($list);
		const cell = (main, sub) => $('<span class="qbs-field-cell"></span>').append($('<span class="qbs-field-main"></span>').text(main), sub ? $('<span class="qbs-field-sub"></span>').text(sub) : null);
		const none = () => $('<span class="qbs-field-cell qbs-field-none"></span>').text(__("Not mapped"));
		if (row.kind === "map") {
			const m = row.map;
			const direction = FIELD_DIRECTIONS[m.direction] || FIELD_DIRECTIONS.Both;
			// The icons point left to right for QuickBooks → ERPNext. The ERPNext section has ERPNext
			// on the left, so its one-way arrows turn round.
			const turn = { "arrow-right": "arrow-left", "arrow-left": "arrow-right" };
			const icon = side === "erpnext" ? turn[direction.icon] || direction.icon : direction.icon;
			const $arrow = $('<span class="qbs-field-arrow" role="img"></span>').attr("aria-label", direction.label).html(frappe.utils.icon(icon, "sm"));
			frappe.ui.tooltip($arrow, { text: direction.label });
			const qbo = cell(m.qbo_label, m.entity_label);
			const erpnext = cell(m.field_label, __(m.document_type));
			$row.append(side === "erpnext" ? erpnext : qbo, $arrow, side === "erpnext" ? qbo : erpnext);
			if (!m.enabled) $row.addClass("is-off");
			const $menu = $('<span class="qbs-field-actions"></span>').appendTo($row);
			if (!can_write) return;
			const $trigger = frappe.ui.button({ icon: "ellipsis", variant: "ghost", size: "sm", tooltip: __("Actions") }).appendTo($menu);
			const dropdown = new frappe.ui.Dropdown({
				trigger: $trigger[0],
				align: "end",
				options: [
					{ label: __("Edit"), icon: "pencil", onclick: () => this.field_dialog(m) },
					{ label: __("Remove"), icon: "trash-2", theme: "red", onclick: () => this.remove_field_map(m) },
				],
			});
			$trigger.on("click", () => dropdown.open());
			return;
		}
		const f = row.field;
		const label = row.kind === "qbo" ? cell(f.label, f.side === "purchase" ? __("Purchase orders") : __("Sales forms")) : cell(__(f.label), __(f.document_type));
		$row.append(label, $('<span class="qbs-field-arrow"></span>'), none());
		const $actions = $('<span class="qbs-field-actions"></span>').appendTo($row);
		if (can_write) $actions.append(frappe.ui.button({ label: __("Map"), variant: "outline", size: "sm", onclick: () => this.field_dialog(this.prefill_of(row)) }));
	}

	// A row with no map opens the dialog with its own side filled in.
	prefill_of(row) {
		const entities = this.field_state.entities;
		if (row.kind === "qbo") {
			const entity = entities.find((e) => e.side === row.field.side);
			return { qbo_entity: entity && entity.entity, document_type: entity && entity.doctypes[0], qbo_field_path: row.field.path };
		}
		const fits = entities.filter((e) => e.doctypes.includes(row.field.document_type));
		const entity = fits.find((e) => e.primary) || fits[0];
		return { qbo_entity: entity && entity.entity, document_type: row.field.document_type, fieldname: row.field.fieldname };
	}

	// ------------------------------------------------------------ the dialog

	field_dialog(values) {
		const state = this.field_state;
		const entity_of = (key) => state.entities.find((e) => e.entity === key);
		let options = [];
		// The field to select once the fields of the document load.
		let wanted = values.fieldname || null;
		// Side by side: the QuickBooks field on the left, the ERPNext field on the right, and the
		// direction of the copy under both.
		const dialog = new frappe.ui.Dialog({
			title: values.name ? __("Edit field map") : __("Map a field"),
			size: "large",
			fields: [
				{ fieldtype: "Column Break", label: __("QuickBooks") },
				{
					fieldname: "qbo_entity",
					fieldtype: "Select",
					label: __("Record"),
					reqd: 1,
					options: [{ label: "", value: "" }, ...state.entities.map((e) => ({ label: e.label, value: e.entity }))],
					change: () => on_entity(),
				},
				{ fieldname: "qbo_field", fieldtype: "Select", label: __("Field"), reqd: 1, change: () => on_qbo_field() },
				{
					fieldname: "qbo_field_path",
					fieldtype: "Data",
					label: __("Field path"),
					mandatory_depends_on: `eval:doc.qbo_field === "${OTHER_QBO_FIELD}"`,
					description: __("For example DocNumber or BillAddr.City."),
					depends_on: `eval:doc.qbo_field === "${OTHER_QBO_FIELD}"`,
				},
				{
					fieldname: "field_type",
					fieldtype: "Select",
					label: __("Value type"),
					options: [
						{ label: __("Text"), value: "Text" },
						{ label: __("Number"), value: "Number" },
						{ label: __("Date"), value: "Date" },
						{ label: __("Yes or no"), value: "Check" },
					],
					default: "Text",
					depends_on: `eval:doc.qbo_field === "${OTHER_QBO_FIELD}"`,
					change: () => paint_fields(),
				},
				{ fieldtype: "Column Break", label: __("ERPNext") },
				{ fieldname: "document_type", fieldtype: "Select", label: __("Document"), reqd: 1, change: () => load_fields() },
				{ fieldname: "fieldname", fieldtype: "Select", label: __("Field"), reqd: 1 },
				{ fieldtype: "Section Break" },
				{
					fieldname: "direction",
					fieldtype: "Select",
					label: __("Copy"),
					reqd: 1,
					default: "Inbound",
					options: Object.entries(FIELD_DIRECTIONS).map(([value, d]) => ({ label: d.label, value })),
				},
			],
			primary_action_label: __("Save"),
			primary_action: (v) => {
				const path = v.qbo_field === OTHER_QBO_FIELD ? v.qbo_field_path : v.qbo_field;
				frappe
					.xcall(`${FIELD_METHOD}.save_field_map`, {
						connection: this.connection,
						field_map: values.name || null,
						values: { qbo_entity: v.qbo_entity, document_type: v.document_type, qbo_field_path: path, field_type: v.field_type, fieldname: v.fieldname, direction: v.direction },
					})
					.then(() => {
						dialog.hide();
						frappe.ui.toast({ message: __("Field map saved. The next sync uses it."), type: "success" });
						this.load_fields();
					})
					.catch(() => {});
			},
		});

		// The QuickBooks fields of a record: its legacy custom fields, then any other field by path.
		const on_entity = () => {
			const entity = entity_of(dialog.get_value("qbo_entity"));
			const doctypes = entity ? entity.doctypes : [];
			dialog.set_df_property("document_type", "options", doctypes.map((d) => ({ label: __(d), value: d })));
			// One document type: the choice is fixed, but it shows, so both sides read as a pair.
			dialog.set_df_property("document_type", "read_only", doctypes.length < 2 ? 1 : 0);
			if (!doctypes.includes(dialog.get_value("document_type"))) dialog.set_value("document_type", doctypes[0] || "");
			const custom = entity && entity.side ? state.qbo_fields.filter((f) => f.side === entity.side) : [];
			dialog.set_df_property("qbo_field", "options", [...custom.map((f) => ({ label: f.label, value: f.path })), { label: __("Another field (by name)"), value: OTHER_QBO_FIELD }]);
			// With no custom field on this record, the one choice is a field by name.
			const current = dialog.get_value("qbo_field");
			if (!current || (current !== OTHER_QBO_FIELD && !custom.some((f) => f.path === current))) dialog.set_value("qbo_field", custom.length ? custom[0].path : OTHER_QBO_FIELD);
			load_fields();
		};
		const on_qbo_field = () => {
			// A legacy custom field holds text; another field takes the type the user picks.
			if (dialog.get_value("qbo_field") !== OTHER_QBO_FIELD) dialog.set_value("field_type", "Text");
			paint_fields();
		};
		const load_fields = () => {
			const doctype = dialog.get_value("document_type");
			if (!doctype) return;
			frappe.xcall(`${FIELD_METHOD}.get_field_options`, { connection: this.connection, document_type: doctype }).then((list) => {
				options = list;
				paint_fields();
			});
		};
		// The ERPNext fields that can hold the value: only those of a matching type.
		const paint_fields = () => {
			const type = dialog.get_value("qbo_field") === OTHER_QBO_FIELD ? dialog.get_value("field_type") || "Text" : "Text";
			const fit = options.filter((o) => o.type === type);
			const current = dialog.get_value("fieldname") || wanted;
			// A row with no map names an ERPNext field: its type decides the type of the QuickBooks value.
			const named = wanted && options.find((o) => o.fieldname === wanted);
			if (named && named.type !== type) {
				dialog.set_value("qbo_field", OTHER_QBO_FIELD);
				dialog.set_value("field_type", named.type);
				return;
			}
			dialog.set_df_property("fieldname", "options", [{ label: "", value: "" }, ...fit.map((o) => ({ label: o.label, value: o.fieldname }))]);
			if (current && fit.some((o) => o.fieldname === current)) {
				dialog.set_value("fieldname", current);
				wanted = null;
			}
		};

		// Fill in what the caller knows: a map to edit, or the side of a row with no map.
		dialog.set_value("qbo_entity", values.qbo_entity || "");
		on_entity();
		if (values.document_type) dialog.set_value("document_type", values.document_type);
		const known = (state.qbo_fields || []).some((f) => f.path === values.qbo_field_path);
		if (values.qbo_field_path) {
			dialog.set_value("qbo_field", known ? values.qbo_field_path : OTHER_QBO_FIELD);
			if (!known) dialog.set_value("qbo_field_path", values.qbo_field_path);
		}
		if (values.field_type && !known) dialog.set_value("field_type", values.field_type);
		if (values.direction) dialog.set_value("direction", values.direction);
		dialog.show();
	}

	remove_field_map(m) {
		frappe.confirm(__("Remove this field map? The sync stops copying {0} into {1}. Values that were already copied stay.", [m.qbo_label, m.field_label]), () =>
			frappe
				.xcall(`${FIELD_METHOD}.remove_field_map`, { connection: this.connection, field_map: m.name })
				.then(() => {
					frappe.ui.toast({ message: __("Field map removed."), type: "success" });
					this.load_fields();
				})
				.catch(() => {})
		);
	}
}

qbs_add_steps(QuickBooksSetupFieldSteps);
