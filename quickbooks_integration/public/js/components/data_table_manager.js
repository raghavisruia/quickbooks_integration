frappe.provide("quickbooks_integration");

// A wrapper over frappe.DataTable for the QuickBooks pages. It is a copy of the DataTableManager of
// the TaxJar app, so the tables of the two apps look and act the same.
//
// - The table has no inner scroll: fit_height() makes the body as tall as its rows.
// - The inline filter row searches on the server, not in the one page of rows in memory.
// - `searchable` names the columns that the server can search. The other columns show no filter box.
// - The library puts a native title on each cell. The wrapper removes it on hover.
// - `fit: true` gives each column the width of its widest cell over all rows, and shares the free
//   width of the holder out to the columns, as the fluid layout does. The fluid layout measures
//   only the header and the first row, so a long cell further down is cut.
quickbooks_integration.DataTableManager = class DataTableManager {
	constructor(options) {
		Object.assign(this, options);
		this.data = this.data || [];
		this.make();
	}

	make() {
		this.$wrapper.addClass("qbs-datatable");
		if (this.fit) this.options = { ...this.options, layout: "fixed" };
		this.render_datatable();
		this.setup_server_filters();
		this.suppress_native_tooltips();
		this.hide_unsearchable_filters();
		this.fit_height();
		if (this.fit) this.watch_width();
	}

	// A new width of the holder (a window resize, the sidebar) shares out the free width again.
	watch_width() {
		this.holder_width = this.$wrapper.width();
		const fit = frappe.utils.debounce(() => {
			if (!this.$wrapper.is(":visible") || Math.abs(this.$wrapper.width() - this.holder_width) < 1) return;
			this.holder_width = this.$wrapper.width();
			const checked = this.datatable.rowmanager.getCheckedRows();
			this.refresh(this.data);
			checked.forEach((i) => this.datatable.rowmanager.checkRow(i, true));
		}, 200);
		new ResizeObserver(fit).observe(this.$wrapper[0]);
	}

	// The rows are drawn by HyperList, which reads the computed height of the body as its viewport.
	// An auto height is 0px and shows no rows, so the body gets the exact height of its rows.
	fit_height() {
		const $scrollable = this.$wrapper.find(".dt-scrollable");
		const el = $scrollable.get(0);
		if (!el) return;
		const cell_height = this.options?.cellHeight || 34;
		const rows = Math.max(this.data.length, 1);
		// A horizontal scroll bar takes height inside the body: without it the last row is cut.
		const scrollbar = el.scrollWidth > el.clientWidth ? 16 : 0;
		const height = `${rows * cell_height + scrollbar + 2}px`;
		if ($scrollable.css("height") === height) return;
		$scrollable.css("height", height);
		this.datatable.bodyRenderer.render();
	}

	render_datatable() {
		this.datatable = new frappe.DataTable(this.$wrapper.get(0), {
			dynamicRowHeight: true,
			checkboxColumn: true,
			inlineFilters: true,
			noDataMessage: __("No records found"),
			cellHeight: 34,
			// The columns share the width of the page: no empty space after the last column.
			layout: "fluid",
			// The page has pages, so a row number starts at 1 again on each page and says nothing.
			serialNoColumn: false,
			// The count of the selection shows beside the action that uses it, not in a toast.
			checkedRowStatus: false,
			// The server filters the rows (setup_server_filters), so the library keeps every row.
			filterRows: (rows) => rows.map((row) => row.meta.rowIndex),
			events: {
				onCheckRow: () => this.on_check_row && this.on_check_row(this.get_checked_items()),
			},
			...this.options,
			columns: this.get_dt_columns(),
			data: this.data,
		});
	}

	// The browser reads the title only after its hover delay, so a removal on mouseover is enough.
	suppress_native_tooltips() {
		this.$wrapper.on("mouseover", ".dt-cell__content[title]", (e) => $(e.currentTarget).removeAttr("title"));
	}

	// A filter box that does nothing must not show. The cell stays, so the columns keep their line.
	hide_unsearchable_filters() {
		if (!this.searchable) return;
		this.$wrapper.find(".dt-filter").each((_, input) => {
			const column = this.datatable.getColumn(input.dataset.colIndex);
			const off = !this.searchable.includes(column?.field);
			$(input).toggleClass("qbs-filter-off", off).attr({ tabindex: off ? -1 : 1, "aria-hidden": off ? "true" : null });
		});
	}

	// The filter row filters the whole result on the server. The library alone filters only the
	// rows of one page, so a record on page 3 would look as if it does not exist.
	setup_server_filters() {
		if (!this.on_filter_change) return;
		const push_filters = frappe.utils.debounce(() => {
			const filters = {};
			this.$wrapper.find(".dt-filter").each((_, input) => {
				const value = input.value.trim();
				if (!value) return;
				const column = this.datatable.getColumn(input.dataset.colIndex);
				if (column?.field) filters[column.field] = value;
			});
			this.on_filter_change(filters);
		}, 400);
		this.$wrapper.on("input", ".dt-filter", push_filters);
	}

	// datatable.refresh() builds the header again with empty filter boxes. The text, the focus and
	// the caret go back after the refresh, because a refresh can come while the user types.
	refresh(data) {
		this.data = data || [];
		const filter_state = this.get_filter_state();
		this.datatable.refresh(this.data, this.fit ? this.get_dt_columns() : undefined);
		this.restore_filter_state(filter_state);
		this.hide_unsearchable_filters();
		this.fit_height();
	}

	get_filter_state() {
		const $row = this.$wrapper.find(".dt-row-filter");
		const values = {};
		this.$wrapper.find(".dt-filter").each((_, input) => {
			if (input.value) values[input.dataset.colIndex] = input.value;
		});
		const focused = document.activeElement;
		const has_focus = focused?.classList.contains("dt-filter") && this.$wrapper[0].contains(focused);
		return {
			shown: $row.length > 0 && $row.css("display") !== "none",
			values,
			focus: has_focus ? { col_index: focused.dataset.colIndex, start: focused.selectionStart, end: focused.selectionEnd } : null,
		};
	}

	restore_filter_state({ shown, values, focus }) {
		if (!shown && !Object.keys(values).length) return;
		this.datatable.columnmanager.toggleFilter(true);
		this.$wrapper.find(".dt-filter").each((_, input) => {
			input.value = values[input.dataset.colIndex] || "";
			if (focus?.col_index !== input.dataset.colIndex) return;
			input.focus();
			input.setSelectionRange(focus.start, focus.end);
		});
	}

	// `_html` gives the HTML of a cell from its value and its row. Other cells go through frappe.format.
	// The width of the widest cell of a column (and of its header, with the room of its column
	// menu), from a hidden probe, plus the padding and the border of the cell.
	measure(column) {
		const $probe = $('<div class="datatable" aria-hidden="true"></div>')
			.css({ position: "absolute", visibility: "hidden", height: 0, overflow: "hidden", whiteSpace: "nowrap" })
			.appendTo(this.$wrapper);
		const htmls = [`<span style="padding-right: 24px">${frappe.utils.escape_html(column.label)}</span>`, ...this.data.map((row) => (column._html ? column._html(row[column.fieldname], row) : frappe.utils.escape_html(row[column.fieldname] ?? "")))];
		const widest = Math.max(...htmls.map((html) => $('<span style="display: inline-block"></span>').html(html).appendTo($probe)[0].getBoundingClientRect().width));
		$probe.remove();
		return Math.ceil(widest) + 2 * 8 + 2;
	}

	// The widths of the columns: the widest cell of each, and an equal share of the free width.
	// Each cell has a 1px border, and the tick column is 32px.
	// A `flex` column (long text that wraps) gets all the free width instead, and at least its
	// `min_width`. A `fixed` column (a column of marks) keeps the width of its widest cell.
	fit_widths() {
		const columns = this.columns || [];
		const flex = columns.find((column) => column.flex);
		const widths = columns.map((column) => (column.flex ? 0 : this.measure(column)));
		const ticks = this.options?.checkboxColumn === false ? 0 : 33;
		const used = widths.reduce((a, b) => a + b + 1, 0) + ticks + 1;
		const free = Math.floor(this.$wrapper.width() - used);
		if (flex) widths[columns.indexOf(flex)] = Math.max(flex.min_width || 200, free);
		const shares = columns.filter((column) => !column.fixed).length || 1;
		const extra = flex ? 0 : Math.max(0, Math.floor(free / shares));
		return Object.fromEntries(columns.map((column, i) => [column.fieldname, widths[i] + (column.fixed ? 0 : extra)]));
	}

	get_dt_columns() {
		const widths = this.fit ? this.fit_widths() : {};
		return (this.columns || []).map((column) => {
			const docfield = {
				options: column.options || column.doctype,
				fieldname: column.fieldname,
				fieldtype: column.fieldtype,
				precision: column.precision,
			};
			const format = (value, row, col, data) => {
				if (col._html) return col._html(value, data);
				return frappe.format(value, col, { always_show_decimals: true }, data);
			};
			// No width by default: a column then takes the width of its widest cell, so no text is cut.
			return {
				...(widths[column.fieldname] ? { width: widths[column.fieldname], resizable: false } : {}),
				id: column.fieldname,
				field: column.fieldname,
				name: column.label,
				content: column.label,
				editable: false,
				format,
				docfield,
				...column,
			};
		});
	}

	get_checked_items() {
		return this.datatable.rowmanager.getCheckedRows().map((index) => this.data[index]);
	}

	clear_checked_items() {
		const { rowmanager } = this.datatable;
		rowmanager.getCheckedRows().map((index) => rowmanager.checkRow(index, false));
	}
};
