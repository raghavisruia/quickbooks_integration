"""UX rules of the QuickBooks Sync page and the QuickBooks Reconciliation report.

Each test is named as the rule it keeps. The rules that need recorded rows are in test_monitor.py.
"""

import os
import re
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from quickbooks_integration.engine import monitor, monitor_rows
from quickbooks_integration.tests.utils import make_connection

PAGE = "quickbooks_integration/page/quickbooks_sync_monitor/quickbooks_sync_monitor"
BOOKS_JS = "quickbooks_integration/page/quickbooks_books_check/quickbooks_books_check.js"


def source(relative: str) -> str:
	with open(os.path.join(frappe.get_app_path("quickbooks_integration"), relative)) as fh:
		return fh.read()


def page_js() -> str:
	return source(f"{PAGE}.js")


def component(name: str) -> str:
	"""A shared component of the Sync and Review pages (the components of the TaxJar page)."""
	with open(frappe.get_app_path("quickbooks_integration", "public", "js", "components", f"{name}.js")) as fh:
		return fh.read()


def bundle_css() -> str:
	with open(frappe.get_app_path("quickbooks_integration", "public", "scss", "quickbooks_integration.bundle.scss")) as fh:
		return fh.read()


def row(**values):
	base = {
		"name": "QMS-ROW",
		"status": "Synced",
		"reason": None,
		"document_type": "Sales Invoice",
		"document_name": "QMS-SINV",
		"pending_operation": None,
		"modified": now_datetime(),
		"last_synced": now_datetime(),
	}
	return frappe._dict({**base, **values})


class TestSyncPageRules(IntegrationTestCase):
	def decorate(self, rows, docstatus=1, mode="Two-way Sync"):
		connection = frappe._dict(name=self.connection.name, mode=mode)
		states = {(r.document_type, r.document_name): docstatus for r in rows}
		with (
			mock.patch.object(monitor_rows, "docstatus_of", return_value=states),
			mock.patch.object(monitor_rows, "review_items", return_value={}),
		):
			monitor_rows.decorate(rows, connection)
		return rows

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.connection = make_connection("9800000000000311")

	# ------------------------------------------------------------ one word for one state

	def test_sync_status_says_only_the_sync(self):
		"""Sync Status says the sync and Transaction Status says the document (14 Dec 2026, as on
		TaxJar): a cancel that went through is "Synced", a cancel in ERPNext only is "Not synced", a
		refused void is "Failed to cancel", and a draft is "Submit to Sync"."""
		both, voided, failed = self.decorate(
			[
				row(document_name="A"),
				row(name="B", document_name="B", reason="Voided in QuickBooks."),
				row(name="C", document_name="C", status="Failed", pending_operation="cancel", reason="Refused"),
			],
			docstatus=2,
		)
		self.assertEqual((both.label, both.theme, both.doc_status), ("Synced", "green", "Cancelled"))
		self.assertEqual((voided.label, voided.theme), ("Synced", "green"))
		self.assertEqual((failed.label, failed.theme), ("Failed to cancel", "red"))
		self.assertTrue(failed.can_retry)
		(one_way,) = self.decorate([row(document_name="D")], docstatus=2, mode="One-way Sync")
		self.assertEqual((one_way.label, one_way.theme), ("Not synced", "orange"))
		# A cancel that reached QuickBooks keeps its reason, so it is Synced in One-way Sync too.
		(pushed,) = self.decorate([row(document_name="F", reason="Voided in QuickBooks.")], docstatus=2, mode="One-way Sync")
		self.assertEqual(pushed.label, "Synced")
		(never_sent,) = self.decorate([row(document_name="G", status="Excluded")], docstatus=2)
		self.assertEqual(never_sent.label, "Excluded")
		(draft,) = self.decorate([row(document_name="E", status="Queued")], docstatus=0)
		self.assertEqual((draft.label, draft.doc_status, draft.can_retry), ("Submit to Sync", "Draft", False))

	def test_a_row_keeps_its_date_whatever_its_status(self):
		"""The form's renderer clears the time of a row that is not synced; the page keeps it for
		the Date column."""
		synced_at = now_datetime()
		(failed,) = self.decorate([row(status="Failed", last_synced=synced_at)])
		self.assertEqual(failed.last_synced, synced_at)

	def test_a_queued_row_with_no_job_says_not_sent_and_can_be_retried(self):
		"""A status never lies: a queued push that waits longer than a sync takes is "Not sent" in
		orange, with the reason and the fix. A fresh queued row stays "Queued" and says it waits."""
		old = add_to_date(now_datetime(), minutes=-(monitor_rows.STALE_MINUTES + 5))
		stale, fresh = self.decorate(
			[
				row(status="Queued", pending_operation="create", modified=old),
				row(name="B", status="Queued", pending_operation="create"),
			]
		)
		self.assertEqual((stale.label, stale.theme), ("Not sent", "orange"))
		self.assertIn("Retry", stale.text)
		self.assertTrue(stale.can_retry)
		self.assertEqual(fresh.label, "Queued")
		self.assertEqual(fresh.text, "Waiting to sync with QuickBooks.")
		self.assertFalse(fresh.can_retry)

	def test_a_reason_never_starts_with_an_exception_class_name(self):
		"""The user reads one sentence, not "QuickBooksAPIError: ..."."""
		(failed,) = self.decorate([row(status="Failed", reason="QuickBooksAPIError: The account is gone.")])
		self.assertEqual(failed.reason, "The account is gone.")
		self.assertEqual(monitor_rows.clean_reason("ValueError: x"), "x")
		self.assertIsNone(monitor_rows.clean_reason(None))

	def test_the_tabs_cover_every_status_exactly_once(self):
		"""The status tabs partition the rows: each stored status is in one tab, and All is the sum."""
		options = frappe.get_meta("QuickBooks Record Map").get_field("status").options.split("\n")
		placed = [status for statuses in monitor.TABS.values() for status in statuses]
		self.assertEqual(sorted(placed), sorted(options))
		self.assertEqual(sorted(monitor.STATUSES), sorted(options))

	def test_the_tab_labels_are_the_same_in_the_page_and_the_export(self):
		"""The export file is named after the tab, with the label the page shows."""
		js = page_js()
		block = js[js.index("const QBS_SYNC_TABS") : js.index("];", js.index("const QBS_SYNC_TABS"))]
		labels = dict(re.findall(r'key: "(\w+)", label: __\("([^"]+)"\)', block))
		self.assertEqual(labels, monitor_rows.TAB_LABELS)
		self.assertEqual(
			monitor_rows.export_name("QMS Co", "in_review"), "QuickBooks Sync - QMS Co - In Review.xlsx"
		)

	def test_the_page_listens_to_the_event_that_the_retry_job_sends(self):
		"""The page is live: a retry job ends with an event, and the page reads its rows again."""
		js = page_js()
		self.assertIn(f'const QBS_SYNC_PAGE_EVENT = "{monitor_rows.UPDATE_EVENT}"', js)
		self.assertIn("frappe.realtime.on(QBS_SYNC_PAGE_EVENT, this.on_update)", js)
		self.assertIn("frappe.realtime.off(QBS_SYNC_PAGE_EVENT, this.on_update)", js)
		self.assertIn("setTimeout(() => this.refresh(true), 500)", js)

	# ------------------------------------------------------------ selection and retry

	def test_selection_is_offered_only_where_rows_can_be_retried(self):
		"""Ticks show only on the tabs where Retry acts, for a user who can retry."""
		js = page_js()
		self.assertIn("checkboxColumn: this.can_retry_here()", js)
		self.assertNotIn("checkboxColumn: true", js)

	def test_the_retry_button_is_blocked_not_hidden_and_says_why(self):
		"""Retry stays visible with no selection: the desk tooltip names the reason on hover, focus,
		and press. No toast after a press of a button that looks ready."""
		js, button = page_js(), component("action_button")
		self.assertIn("this.retry_button.toggle_disabled(!!reason)", js)
		self.assertIn('"aria-disabled": "true"', button)
		self.assertIn("this.tooltip?.show();", button)
		self.assertIn('__("Select the failed records to retry.")', js)
		self.assertIn('__("Only a failed record can be tried again.")', js)
		self.assertNotIn("Select a failed record first.", js)

	def test_a_bulk_retry_is_confirmed_with_the_count_it_acts_on(self):
		"""Retry sends records to QuickBooks: the confirm states the real count, in the singular for 1."""
		js = page_js()
		self.assertIn("frappe.confirm(question", js)
		self.assertIn('__("Retry 1 record with QuickBooks?")', js)
		self.assertIn('__("Retry {0} records with QuickBooks?", [names.length])', js)
		self.assertIn('__("{0} selected", [checked.length])', js)

	def test_a_queued_retry_toast_is_blue_not_green(self):
		"""The retry is queued, not done: the toast is the info (blue) toast."""
		js = page_js()
		toast = js[js.index("send_retry(names) {") : js.index("resume() {")]
		self.assertIn('type: "info"', toast)
		self.assertNotIn('type: "success"', toast)

	# ------------------------------------------------------------ table, pager, head

	def test_the_pager_is_page_x_of_y_with_two_arrows(self):
		"""One width at 3 pages and at 300: no numbered page buttons."""
		js, pager = page_js(), component("paginator")
		self.assertIn("this.paginator.render({ page: this.page_no, total_pages", js)
		self.assertIn('__("Page {0} of {1}", [state.page, total_pages])', pager)
		self.assertNotIn("page_numbers", js + pager)

	def test_the_table_does_not_scroll_inside_itself(self):
		"""The desk gives each DataTable a fixed height; the table manager sets it to the rows."""
		self.assertIn("const height = `${rows * cell_height + scrollbar + 2}px`;", component("data_table_manager"))
		self.assertIn("overflow-y: hidden;", bundle_css())
		self.assertIn("quickbooks_integration.DataTableManager", page_js())

	def test_library_chrome_that_repeats_the_page_is_off(self):
		"""No "N rows selected" toast of the library, and no native title bubble on the cells."""
		js, table = page_js(), component("data_table_manager")
		self.assertIn("checkedRowStatus: false", table)
		self.assertIn('removeAttr("title")', table)
		self.assertNotIn(" title=", js)
		self.assertNotIn('attr("title"', js)

	def test_the_check_time_is_in_the_sync_status_header(self):
		"""No menu, no refresh button, and no check time, as on TaxJar (14 Dec 2026): the page reads its
		data again by itself. "Check again" would promise a check of QuickBooks."""
		js = page_js()
		self.assertNotIn("add_menu_item", js)
		self.assertNotIn('icon: "refresh-cw"', js)
		self.assertNotIn("checked_text", js)
		self.assertNotIn('__("Check again")', js)

	def test_a_relative_time_falls_back_to_the_date(self):
		"""prettyDate gives "" for a time ahead of the browser clock: the page shows the date then."""
		js = page_js()
		self.assertIn("frappe.datetime.prettyDate(datetime) || frappe.datetime.str_to_user(datetime)", js)
		self.assertNotIn("frappe.datetime.prettyDate(summary.last_poll)", js)

	def test_the_info_icon_follows_the_sync_status(self):
		"""The (i) icon follows the Sync Status, as on TaxJar (14 Dec 2026): Failed, Excluded, and the
		other words that do not say why get it; Synced, Queued, and Submit to Sync never do, and their
		badge alone opens the hover card. A row with no detail gets no card at all."""
		js = page_js()
		self.assertIn("if (!row.show_info) return frappe.ui.badge.html(", js)
		synced, excluded = self.decorate(
			[row(document_name="A", reason="Deleted in QuickBooks."), row(name="B", document_name="B", status="Excluded", reason="Not supported.")]
		)
		self.assertFalse(synced.show_info)
		self.assertTrue(excluded.show_info)
		self.assertIn('selector: ".qbs-status-trigger"', js)
		self.assertIn("if (!this.has_card(row)) return frappe.ui.badge.html(", js)

	def test_a_later_read_keeps_the_old_rows_on_the_screen(self):
		"""Only the first read shows skeletons; a tab click dims the old content and swaps it."""
		js = page_js()
		self.assertIn('this.$body.addClass("is-loading")', js)
		self.assertIn(".qbs-sync.is-loading", source(f"{PAGE}.css"))

	def test_an_empty_tab_keeps_its_table_and_says_so(self):
		"""As on the TaxJar page: an empty tab keeps the header and the search row, so a search that
		finds nothing can be changed in place."""
		self.assertIn('noDataMessage: __("No records found")', page_js())

	def test_the_export_says_why_it_waits_before_the_press(self):
		"""The export limit comes with the data; a blocked Export names the reason."""
		js, button = page_js(), component("export_button")
		self.assertIn("this.export_button.set_state(data)", js)
		self.assertIn("this.limit = state?.export_limit || 0;", button)
		self.assertIn('__("There is nothing here to export.")', button)

	def test_a_reader_learns_who_can_resume_a_paused_sync(self):
		"""Resume is hidden for a user who cannot change the connection; the alert says who can."""
		self.assertIn('opts.description = __("A QuickBooks Manager can resume it.")', page_js())

	def test_each_icon_of_the_page_is_in_the_lucide_sprite(self):
		"""An unknown icon name renders as an empty box."""
		sprite_path = os.path.join(frappe.get_app_path("frappe"), "public", "icons", "lucide", "icons.svg")
		with open(sprite_path) as fh:
			sprite = fh.read()
		js = page_js()
		names = set(re.findall(r'icon: "([\w-]+)"', js)) | set(re.findall(r'icon\("([\w-]+)"', js))
		self.assertTrue(names)
		for name in names:
			self.assertIn(f'id="icon-{name}"', sprite, name)

	# ------------------------------------------------------------ books check (was the reconciliation report)

	def test_the_books_check_uses_desk_components_and_one_list_of_its_own(self):
		"""The verdict is a desk alert with the counts in its footer; the tabs are desk tab buttons;
		only the grouped list is the page's own (owner decision of 4 Dec 2026)."""
		js = source(BOOKS_JS)
		self.assertIn('frappe.ui.alert({ title, description, theme: data.match ? "green" : "yellow", footer: stats })', js)
		self.assertIn("frappe.ui\n\t\t\t.tab_buttons({", js)
		self.assertNotIn("indicator-pill", js)

	def test_the_books_check_header_follows_the_design_of_18_dec(self):
		"""Owner design of 18 Dec 2026: "Check again" is the one solid button, in the header row with
		"Last checked" and the earlier checks; the "As of" menu opens on today; the Difference column
		has the filter in place of the "Only differences" switch."""
		js = source(BOOKS_JS)
		self.assertNotIn("set_primary_action", js)
		self.assertIn('label: __("Check again"), icon: "refresh-cw", variant: "solid"', js)
		self.assertIn('__("Last checked {0}"', js)
		self.assertIn('tooltip: __("Earlier checks")', js)
		self.assertIn('this.view = "today";', js)
		self.assertIn('__("As of today · {0}"', js)
		self.assertIn('icon: "funnel"', js)
		self.assertNotIn("Only differences", js)
		self.assertNotIn("Checked {0}", js)

	def test_the_old_report_is_gone_and_its_links_open_the_page(self):
		"""The sidebar and the workspace open the Books check page; the report files are gone."""
		self.assertFalse(os.path.exists(os.path.join(frappe.get_app_path("quickbooks_integration"), "quickbooks_integration", "report", "quickbooks_reconciliation")))
		for relative in ("quickbooks_integration/sidebar/quickbooks/quickbooks.json", "quickbooks_integration/workspace/quickbooks/quickbooks.json"):
			text = source(relative)
			self.assertNotIn("QuickBooks Reconciliation", text, relative)
			self.assertIn('"quickbooks-books-check"', text, relative)

	# ------------------------------------------------------------ layout rules (polish Y)

	def test_each_status_count_keeps_its_color_in_the_badge_ink(self):
		"""Each status keeps its color, also at zero, as on the TaxJar page (owner decision of
		14 Dec 2026), in an ink that reads at 4.5:1."""
		js = page_js()
		self.assertIn("indicator: QBS_SYNC_INDICATORS[key] || null", js)
		self.assertIn("color: var(--ink-amber-8);", bundle_css())

	def test_the_table_columns_share_the_page_width_as_on_taxjar(self):
		"""The Activity table uses the fluid layout of the TaxJar table (14 Dec 2026): its eight
		columns share the width of the page. The manager keeps `fit` for the other pages."""
		table = component("data_table_manager")
		self.assertNotIn("fit: true,", page_js())
		self.assertIn('if (this.fit) this.options = { ...this.options, layout: "fixed" };', table)
		self.assertIn("this.data.map((row) => (column._html", table)
		self.assertIn("new ResizeObserver(fit)", table)

	def test_each_column_has_a_search_box_that_the_server_searches(self):
		"""A search box that does nothing does not show: each searchable column is searched on the
		server, and the search filters the table and the export, not the cards."""
		self.assertIn('searchable: ["last_synced", "transaction_date", "origin", "type", "party", "amount", "doc_status", "status"]', page_js())
		# Party and Transaction Status come from the documents; the server searches them too.
		from quickbooks_integration.engine import monitor

		filters, _or = monitor.search_of('{"party": "zz-no-such-party", "doc_status": "cancel"}')
		self.assertEqual([f[0] for f in filters], ["document_name", "document_name"])
		self.assertEqual(filters[0][2], [""])
		self.assertIn("visibility: hidden;", bundle_css())

	def test_the_phone_layout_scrolls_the_tabs_not_the_page(self):
		css = source(f"{PAGE}.css")
		self.assertIn(".qbs-sync .qbs-filters .frappe-control { width: 100%; }", css)
		# The summary strip scrolls inside itself, not the page.
		self.assertIn("overflow-x: auto;", bundle_css())

	def test_the_page_spacing_is_on_the_4px_grid(self):
		css = source(f"{PAGE}.css")
		self.assertNotRegex(css, r"\b15px\b")
		self.assertNotIn("margin-bottom: -8px", css)

	def test_the_retry_job_names_the_count_in_the_singular_for_one(self):
		"""A retry that cannot take the lock tells the user, with words that work for 1."""
		with (
			mock.patch.object(monitor, "wait_for_lock", return_value=None),
			mock.patch.object(frappe, "publish_realtime") as publish,
		):
			monitor.retry(self.connection.name, ["QMS-ONE"])
		payload = publish.call_args.args[1]
		self.assertEqual(publish.call_args.args[0], monitor_rows.UPDATE_EVENT)
		self.assertEqual(payload["connection"], self.connection.name)
		self.assertIn("A retry of 1 record did not run", payload["message"])
