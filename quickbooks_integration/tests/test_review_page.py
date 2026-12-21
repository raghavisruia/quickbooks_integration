"""UX rules of the QuickBooks Review page and the Review Item form, on the recorded history.

The recorded invoice QMS-H19 (a negative quantity line) is in review after the history import.
Other items are made with send_to_review; their docstrings say how.
"""

import json
import re
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.engine import conflict, review_actions, review_retry
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.quickbooks_integration.page.quickbooks_review import quickbooks_review as page
from quickbooks_integration.tests.test_history import HistoryTestCase
from quickbooks_integration.tests.utils import READER_USER, ensure_user

APP = Path(__file__).resolve().parents[1]
PAGE_DIR = APP / "quickbooks_integration/page/quickbooks_review"
ITEM_DIR = APP / "quickbooks_integration/doctype/quickbooks_review_item"
SPRITE = APP.parents[1] / "frappe/frappe/public/icons/lucide/icons.svg"


def page_js() -> str:
	"""The page script and the files it includes (dialogs, the pattern screen, the guide)."""
	files = ("quickbooks_review.js", "quickbooks_review_dialogs.js", "quickbooks_review_pattern.js", "quickbooks_review_guide.js")
	return "".join((PAGE_DIR / name).read_text() for name in files)


class TestReviewPage(HistoryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("qms_review_page")
		self.addCleanup(frappe.db.rollback, save_point="qms_review_page")

	def negative_invoice(self):
		qbo_id = next(
			r["Id"] for r in self.data["history"]["records"]["Invoice"] if r.get("DocNumber") == "QMS-H19"
		)
		return frappe.get_doc(
			"QuickBooks Review Item", {"connection": self.connection.name, "qbo_id": qbo_id, "status": "Open"}
		)

	def made(self, entity, qbo_id, detail, category="Unsupported Structure"):
		name = send_to_review(self.connection.name, entity, qbo_id, "Made by the test", 25, detail, category)
		return frappe.get_doc("QuickBooks Review Item", name)

	def page_row(self, name):
		rows = page.get_review(self.connection.name, item=name)["rows"]
		return rows[0]

	def test_the_row_offers_only_the_actions_the_server_accepts(self):
		"""Each action that a row does not show is refused by act() with a message, so no press on the
		page can only fail. The items: a history invoice, an opening invoice (no Try again, no Link),
		opening stock (no Post as Journal Entry), and a held edit (no Link, no Post)."""
		account = self.row("Account", "84").document_name
		party = self.row("Customer", "6").document_name
		opening = {"party_type": "Customer", "party": party, "account": account, "amount": 25, "opening": 1}
		cases = {
			self.negative_invoice().name: None,
			self.made("Invoice", "QMS-OPEN-PAGE", opening).name: [
				review_actions.POST_JOURNAL,
				review_actions.IGNORE,
			],
			self.made("Item", "QMS-STOCK-PAGE", {"qbo_item": "1", "account": account, "amount": 5}).name: [
				review_actions.LINK,
				review_actions.IGNORE,
			],
			self.made(
				"Invoice", "QMS-EDIT-PAGE", {"scope": "history", "sync_token": "3"}, "Edit Held"
			).name: [
				review_actions.TRY_AGAIN,
				review_actions.IGNORE,
			],
		}
		entry = self.submitted_journal()
		for name, expected in cases.items():
			offered = self.page_row(name)["actions"]
			if expected:
				self.assertEqual(offered, expected, name)
			for action in set(review_actions.ACTIONS) - set(offered):
				with self.assertRaises(frappe.ValidationError, msg=(name, action)):
					review_actions.act(name, action, doctype="Journal Entry", docname=entry.name, reason="x")

	def submitted_journal(self):
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": "2026-11-18",
				"accounts": [
					{"account": self.row("Account", "15").document_name, "debit_in_account_currency": 5},
					{"account": self.row("Account", "35").document_name, "credit_in_account_currency": 5},
				],
			}
		).insert()
		entry.submit()
		return entry

	def test_opening_stock_links_to_a_stock_reconciliation(self):
		"""Post as Journal Entry tells the user to enter opening stock in a Stock Reconciliation and
		link it, so Link accepts that type first, and the dialog lists only what Link accepts."""
		item = self.made("Item", "QMS-STOCK-LINK", {"qbo_item": "1", "amount": 5})
		self.assertEqual(self.page_row(item.name)["link_doctypes"], ["Stock Reconciliation", "Journal Entry"])
		self.assertEqual(
			self.page_row(self.negative_invoice().name)["link_doctypes"],
			["Sales Invoice", "Journal Entry", "Payment Entry"],
		)

	def test_a_reader_sees_the_rows_and_no_action(self):
		"""Hide a control only for missing permission: an Accounts Manager gets each row with no
		action, and the page says who runs them."""
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			data = page.get_review(self.connection.name)
		self.assertFalse(data["can_act"])
		self.assertTrue(data["rows"])
		self.assertTrue(all(r["actions"] == [] for r in data["rows"]))
		self.assertIn('__("You can read the exceptions. A QuickBooks Manager runs the actions.")', page_js())
		# A reader gets no Resolve and no row menu (design of 20 Dec 2026).
		self.assertIn("on_resolve: data.can_act ? () => this.open_guide(row) : null,", page_js())
		self.assertIn("menu: data.can_act ?", page_js())

	def test_the_raw_detail_stays_on_the_server(self):
		"""The page gets plain words and links, not the JSON detail of the item."""
		row = self.page_row(self.negative_invoice().name)
		self.assertNotIn("detail", row)
		self.assertEqual(row["type_label"], "Invoice")
		self.assertIn("txnId=", row["qbo_url"])
		self.assertEqual(
			row["currency"], frappe.get_cached_value("Company", self.connection.company, "default_currency")
		)

	def test_a_page_past_the_end_shows_the_last_page(self):
		"""An action that closes the last rows of a page never leaves an empty table under a page
		number: the server serves the last page."""
		data = page.get_review(self.connection.name, start=5000)
		self.assertEqual(data["start"], (data["total"] - 1) // page.PAGE_LENGTH * page.PAGE_LENGTH)
		self.assertTrue(data["rows"])

	def test_the_tab_counts_add_up_to_all(self):
		counts = page.get_review(self.connection.name)["counts"]
		self.assertEqual(counts["All"], sum(counts[c] for c in page.CATEGORIES))

	def test_a_link_to_one_item_shows_that_item_and_falls_back_when_it_closed(self):
		"""The Review Item form opens the page on its one item. A closed item opens the full page."""
		item = self.negative_invoice()
		data = page.get_review(self.connection.name, item=item.name)
		self.assertEqual(([r["name"] for r in data["rows"]], data["item"]), ([item.name], item.name))
		self.assertEqual(data["category"], item.category)
		item.db_set("status", "Ignored")
		data = page.get_review(self.connection.name, item=item.name)
		self.assertEqual((data["item"], data["category"]), (None, "All"))
		js = (ITEM_DIR / "quickbooks_review_item.js").read_text()
		self.assertIn(
			'frappe.set_route("quickbooks-review", { connection: frm.doc.connection, item: frm.doc.name })',
			js,
		)

	def test_a_bulk_action_refuses_a_row_it_does_not_fit(self):
		"""The page sends only the rows that take the action; a stale one is refused before any row
		changes."""
		account = self.row("Account", "84").document_name
		opening = self.made("Invoice", "QMS-OPEN-BULK", {"account": account, "amount": 25, "opening": 1})
		good = self.negative_invoice()
		with self.assertRaises(frappe.ValidationError):
			review_actions.act_many([good.name, opening.name], review_actions.TRY_AGAIN)

	def test_a_bulk_job_reports_its_counts_to_the_page(self):
		"""The page shows the end of a bulk job without a refresh: closed, queued, open, failed, and
		the first failure."""
		results = [
			{"item": "A", "status": "Resolved"},
			{"item": "B", "status": "Open", "result": "Queued"},
			{"item": "C", "status": "Open", "result": "In Review"},
			{"item": "D", "error": "QuickBooks refused it."},
		]
		self.assertEqual(
			review_retry.outcome(review_actions.TRY_AGAIN, results),
			{
				"action": review_actions.TRY_AGAIN,
				"closed": 1,
				"queued": 1,
				"open": 1,
				"failed": 1,
				"error": "QuickBooks refused it.",
			},
		)
		item = self.negative_invoice()
		self.assertEqual(
			review_retry.run_many([item.name], review_actions.IGNORE, "bulk")[0]["status"], "Ignored"
		)
		self.assertIn("frappe.realtime.on(QBS_REVIEW_BULK_DONE", page_js())
		self.assertIn(f'const QBS_REVIEW_BULK_DONE = "{review_retry.BULK_DONE}"', page_js())

	def test_a_single_action_reports_what_happened(self):
		"""act() reads back the item, so the toast can say the record is still in review and why."""
		item = self.negative_invoice()
		result = review_actions.act(item.name, review_actions.IGNORE, reason="By hand")
		self.assertEqual((result["status"], result["summary"]), ("Ignored", item.summary))

	def test_a_held_conflict_says_what_to_do(self):
		"""An open Conflict item names the fix, not the rule that held it."""
		row = self.row("Invoice", "146")
		doc = frappe.get_doc(row.document_type, row.document_name)
		name = conflict.record(self.connection, row, doc, {"SyncToken": "9"}, conflict.HOLD, conflict.HELD)
		summary = frappe.db.get_value("QuickBooks Review Item", name, "summary")
		self.assertTrue(summary.endswith("so keep one of the two versions."), summary)
		self.assertNotIn(conflict.HOLD, summary)

	def test_the_title_of_an_item_is_its_record(self):
		"""The form head and the list show the record ("Invoice #163"); the summary says the cause."""
		item = self.made("Invoice", "QMS-TITLE", {})
		self.assertEqual(item.title, "Invoice #QMS-TITLE")
		self.assertEqual(frappe.get_meta("QuickBooks Review Item").title_field, "title")

	def test_an_item_with_no_connection_is_refused(self):
		"""The fields the sync sets are read-only with no required star; the server still checks them."""
		item = frappe.get_doc(
			{"doctype": "QuickBooks Review Item", "direction": "Inbound", "category": "Conflict"}
		)
		self.assertRaises(frappe.ValidationError, item.insert, ignore_permissions=True)


class TestReviewPageSource(IntegrationTestCase):
	"""Rules on the page and form sources."""

	def test_no_native_title_tooltip(self):
		self.assertNotRegex(page_js(), r"\btitle=")
		self.assertNotIn('.attr("title"', page_js())

	def test_a_toast_uses_the_type_of_the_component(self):
		"""frappe.ui.toast takes `type`; a `theme` is dropped, so the color would not say the result."""
		for call in re.findall(r"frappe\.ui\.toast\(\{[^}]*\}", page_js()):
			self.assertNotIn("theme:", call)

	def test_each_icon_is_in_the_sprite(self):
		sprite = SPRITE.read_text()
		for name in [*re.findall(r'icon: "([a-z0-9-]+)"', page_js()), "refresh-cw"]:
			self.assertIn(f'id="icon-{name}"', sprite, name)

	def test_each_row_has_the_fix_of_its_cause_and_no_tick(self):
		"""Design of 20 Dec 2026: each record row has one Resolve, which opens the guide; the guide
		offers the fix of the cause (the Taxes step for a tax code). The rows have no ticks."""
		js = page_js()
		self.assertNotIn("add_inner_button", js)
		self.assertNotIn("checkboxColumn: true", js)
		self.assertIn("on_resolve: data.can_act ? () => this.open_guide(row) : null", js)
		self.assertIn('...(row.category === "Tax Not Mapped" ? ["map_taxes"] : [])', js)
		self.assertIn('frappe.set_route("quickbooks-setup", { connection: this.connection.get_value(), step: "taxes" })', js)

	def test_a_category_is_plain_text_not_a_colored_badge(self):
		"""Color is for a status. A category is a kind of item."""
		self.assertNotIn("frappe.ui.badge", page_js())

	def test_the_card_layout_styles_are_gone(self):
		css = (PAGE_DIR / "quickbooks_review.css").read_text()
		for selector in (".qbs-review-row", ".qbs-review-head", ".qbs-review-actions "):
			self.assertNotIn(selector, css)

	def test_the_page_says_where_a_field_map_goes(self):
		""""Map Fields" opens the Custom fields screen of the setup, not the raw Field Map form."""
		note = page_js().split("	render_fields_note(fields) {")[1].split("\n	}")[0]
		self.assertIn('label: __("Map Fields")', note)
		self.assertIn('step: "fields"', note)
		self.assertNotIn('frappe.new_doc("QuickBooks Field Map"', page_js())

	def test_nobody_edits_a_review_item_by_hand(self):
		"""The actions change an item with its record map row; a hand edit of the form would change
		one and not the other. The raw detail is folded away."""
		meta = json.loads((ITEM_DIR / "quickbooks_review_item.json").read_text())
		data = [f for f in meta["fields"] if f["fieldtype"] not in ("Section Break", "Column Break")]
		self.assertTrue(
			all(f.get("read_only") for f in data), [f["fieldname"] for f in data if not f.get("read_only")]
		)
		section = next(f for f in meta["fields"] if f["fieldname"] == "ri_detail_section")
		self.assertEqual(section.get("collapsible"), 1)

	def test_the_list_colors_only_the_open_items(self):
		js = (ITEM_DIR / "quickbooks_review_item_list.js").read_text()
		self.assertIn('Open: "orange", Resolved: "green", Ignored: "gray"', js)

	def test_one_action_button_and_a_menu_for_the_rest(self):
		"""A row shows Resolve as its one button and every action in a "⋯" menu (record_rows.js)."""
		js = page_js()
		parts = (APP / "public/js/components/record_rows.js").read_text()
		self.assertIn("menu: data.can_act ? row.actions.map((action) =>", js)
		self.assertIn('label: __("Resolve"), variant: "subtle"', parts)
		self.assertIn('icon: "ellipsis"', parts)
		self.assertIn("frappe.ui\n			.dropdown(", parts)

	def test_a_row_wraps_its_detail_and_a_phone_stacks_the_actions(self):
		"""The reason takes the free width and wraps, so the row is never wider than the page; on a
		phone the type and the amount go, and the reason wraps under the record."""
		css = (APP / "public/scss/_design_parts.scss").read_text()
		desktop, phone = css.split("@media (max-width: 768px) {")
		self.assertIn("grid-template-columns: 92px 120px 220px 96px minmax(0, 1fr) 168px;", desktop)
		self.assertIn(".qbd-er { grid-template-columns: minmax(0, 1fr) auto; padding-left: 16px; }", phone)

	def test_the_list_and_the_page_use_the_same_category_words(self):
		from quickbooks_integration.engine.patterns_view import CATEGORIES

		pattern = r'"?([A-Za-z ]+?)"?: __\("([^"]+)"\)'
		page_map = {category: str(label) for category, label, _why in CATEGORIES}
		list_js = (ITEM_DIR / "quickbooks_review_item_list.js").read_text()
		list_map = dict(
			re.findall(pattern, list_js.split("const QBS_REVIEW_ITEM_CATEGORIES = {")[1].split("};")[0])
		)
		self.assertEqual(page_map, list_map)
		self.assertIn("formatters: {", list_js)

	def test_only_the_sync_makes_a_review_item(self):
		"""No "Add" button on the list and no Save on the form: every field is set by the sync."""
		meta = json.loads((ITEM_DIR / "quickbooks_review_item.json").read_text())
		self.assertEqual(meta.get("in_create"), 1)
		self.assertIn("frm.disable_save();", (ITEM_DIR / "quickbooks_review_item.js").read_text())

	def test_a_read_only_field_has_no_required_star(self):
		meta = json.loads((ITEM_DIR / "quickbooks_review_item.json").read_text())
		self.assertEqual([f["fieldname"] for f in meta["fields"] if f.get("reqd") and f.get("read_only")], [])
