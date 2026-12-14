"""UX rules of QuickBooks Setup (the UX audit of 24 Nov 2026). Each test is named as its rule."""

import re

import frappe
from frappe.tests.classes.context_managers import set_user

from quickbooks_integration.quickbooks_integration.page.quickbooks_setup import quickbooks_setup as page
from quickbooks_integration.setup import finish, wizard
from quickbooks_integration.setup.readiness import collision_item, stock_tolerance
from quickbooks_integration.setup.step_list import step_list
from quickbooks_integration.tests.test_phase11_setup import FORBIDDEN, SETUP_JS, js_source, ui_strings
from quickbooks_integration.tests.utils import READER_USER, ReplayTestCase, ensure_user, make_connection

SHELL, CONNECT, HISTORY, TAXES, MIGRATE, SUMMARY, COMPONENTS = SETUP_JS
STEP_FILES = (CONNECT, HISTORY, TAXES, MIGRATE)
SPRITE = "public/icons/lucide/icons.svg"
SETUP_CSS = "quickbooks_integration/page/quickbooks_setup/quickbooks_setup.css"
# The server modules whose messages reach the setup page.
SETUP_MODULES = (
	"setup/wizard.py",
	"setup/company.py",
	"setup/readiness.py",
	"setup/connection_test.py",
	"setup/profile.py",
	"setup/step_errors.py",
	"setup/failures.py",
	"setup/books_result.py",
	"setup/final_move.py",
)


def all_setup_js() -> str:
	return "".join(js_source(relative) for relative in SETUP_JS)


class TestSetupUXRules(ReplayTestCase):
	# ------------------------------------------------------------ buttons and gates

	def test_a_step_screen_has_one_solid_button_the_footer(self):
		"""The footer button is the only solid button on a step. An error state beside the footer
		uses an outline "Try again"."""
		self.assertEqual(
			js_source(SHELL).count('variant: "solid"'),
			2,
			"Continue, and the load error that hides the footer",
		)
		for relative in STEP_FILES:
			self.assertNotIn('variant: "solid"', js_source(relative), relative)

	def test_the_gate_reason_is_the_press_and_nothing_beside_the_button(self):
		"""A press of a gated button says why. No second copy of the reason sits next to it."""
		shell = js_source(SHELL)
		self.assertNotIn("qbs-gate-hint", shell)
		self.assertIn('frappe.ui.toast({ message: this.gate_message, type: "warning" })', shell)
		self.assertNotIn("frappe.show_alert({ message: this.gate_message", shell)

	def test_a_code_to_map_holds_the_button_and_the_gate_names_it(self):
		"""The Taxes step gates on the first code that is still "To map", and moves on with each fix."""
		source = js_source(TAXES)
		self.assertIn("gate_taxes(tax_controls)", source)
		self.assertIn('__("Select a template for {0}, or select Do not map.", [open.label])', source)

	def test_a_locked_caption_explains_itself_in_the_desk_tooltip(self):
		"""A locked step caption has a desk tooltip, never a native title."""
		source = all_setup_js()
		self.assertNotIn('attr("title"', source)
		self.assertNotIn("title: doc.name ?", source)
		self.assertIn(
			'frappe.ui.tooltip($li, { text: __("Complete the earlier steps first.") })', js_source(SHELL)
		)

	# ------------------------------------------------------------ words

	def test_a_step_save_shows_no_toast_the_next_step_is_the_confirmation(self):
		"""The step that opens after a save is the confirmation. A start or a resume shows the
		running checklist, and a search shows its own state on the card."""
		source = all_setup_js()
		for text in (
			"Connection saved",
			"Company saved",
			"Taxes saved",
			"The migration started.",
			"The migration continues from the part that stopped.",
			"The result shows here.",
		):
			self.assertNotIn(text, source)

	def test_no_copy_that_can_go_false(self):
		"""No duration, and no lede that counts the list under it."""
		self.assertNotIn("This takes a minute", all_setup_js())
		start = next(step for step in step_list() if step["key"] == "start")
		self.assertNotIn("four", start["description"])

	def test_a_load_error_says_what_to_do_not_something_went_wrong(self):
		self.assertNotIn("Something went wrong", all_setup_js())

	def test_setup_messages_use_none_of_the_forbidden_words(self):
		"""The copy table of SPEC 12.1 holds also for the server messages of the setup modules."""
		found = []
		for relative in SETUP_MODULES:
			for text in re.findall(r'_\(\s*"((?:[^"\\]|\\.)*)"', js_source(relative)):
				found += [(relative, text) for word in FORBIDDEN if re.search(word, text, re.IGNORECASE)]
		for text in ui_strings(all_setup_js()):
			found += [("js", text) for word in FORBIDDEN if re.search(word, text, re.IGNORECASE)]
		self.assertEqual(found, [])

	def test_a_readiness_detail_names_only_places_that_exist(self):
		"""A name collision names no "match step", and the tolerance names where it is set."""
		detail = collision_item("Acme", {"Customer", "Supplier"})["detail"]
		self.assertNotIn("match step", detail)
		self.assertIn(
			"More options", stock_tolerance({"Item": [{"Name": "A", "TrackQtyOnHand": True}]})["detail"]
		)

	# ------------------------------------------------------------ controls

	def test_a_saved_secret_shows_as_a_mask_not_a_sentence(self):
		"""The saved secret is a mask in the empty field. The password strength meter is off."""
		source = js_source(CONNECT)
		self.assertNotIn("The saved secret ends with", source)
		self.assertNotIn("The saved token ends with", source)
		self.assertIn("control.disable_password_checks();", source)
		self.assertIn('attr("autocomplete", "new-password")', source)

	def test_a_fixed_environment_says_why_and_names_the_way_to_production(self):
		"""After the first save the other environment card is disabled, and its tooltip says why
		and names the way out: Set up production."""
		source = js_source(CONNECT)
		self.assertIn("A saved company keeps its environment. To move to your real books, use Set up production on the Sign in screen.", source)
		self.assertIn("disabled_reason: fixed && doc.environment", source)
		self.assertIn('frappe.ui.tooltip($card, { text: option.disabled_reason });', js_source(COMPONENTS))

	def test_the_existing_company_picker_offers_only_companies_the_save_accepts(self):
		source = js_source(CONNECT)
		self.assertIn("default_currency: doc.home_currency", source)
		self.assertIn('filters.name = ["not in", others]', source)

	def test_the_empty_tax_list_has_one_way_out(self):
		"""With no tax codes, "Load again" is in the empty state only, not also in the card head."""
		self.assertIn("if (has_codes) $('<div class=\"qbs-step-tools\"></div>')", js_source(TAXES))

	def test_find_matching_records_shows_a_searching_state(self):
		source = js_source(MIGRATE)
		self.assertIn('__("ERPNext looks for matching records…")', source)
		self.assertIn('__("Wait until the search for matching records ends.")', source)

	def test_every_setup_icon_is_in_the_lucide_sprite(self):
		"""An unknown icon name renders as an empty box."""
		with open(frappe.get_app_path("frappe", SPRITE)) as fh:
			sprite = fh.read()
		source = all_setup_js()
		names = set(re.findall(r'icon(?:_right|_left)?: "([a-z0-9-]+)"', source))
		names |= set(re.findall(r'frappe\.utils\.icon\("([a-z0-9-]+)"', source))
		names |= set(re.findall(r'(?:done|running|waiting|failed|skipped): "([a-z0-9-]+)"', source))
		self.assertTrue(names)
		missing = sorted(name for name in names if f'id="icon-{name}"' not in sprite)
		self.assertEqual(missing, [])

	# ------------------------------------------------------------ position

	def test_a_reload_opens_the_same_step(self):
		"""The company and the step go into the URL with replaceState; the summary has no step."""
		shell = js_source(SHELL)
		self.assertIn("window.history.replaceState", shell)
		self.assertIn("connection: this.connection, step: this.cur", shell)
		self.assertIn("this.remember_position();", shell)

	def test_a_save_keeps_the_bar_and_the_footer_while_the_next_step_loads(self):
		self.assertIn(".then((next) => next && this.load(next, true))", js_source(SHELL))

	# ------------------------------------------------------------ summary and state

	def test_the_summary_says_reconnect_when_quickbooks_refused_the_access(self):
		"""A status never lies: a set-up company with a refused token is not "Connected"."""
		connection = make_connection("9800000000002401")
		self.assertEqual(finish.summary(connection)["status"], "Connected")
		connection.token_store().set_status("Reconnect Needed")
		self.assertEqual(finish.summary(connection)["status"], "Reconnect Needed")
		source = js_source(SUMMARY)
		# The card says so, offers "Reconnect", and opens by itself.
		self.assertIn('const lost = c.status !== "Connected";', source)
		self.assertIn('__("access expired")', source)
		self.assertIn('if (lost) $actions.append(frappe.ui.button({ label: __("Reconnect"), variant: "solid"', source)
		self.assertIn("const open = this.open_cards[c.name] ?? lost;", source)

	def test_a_live_card_lists_what_to_review_with_the_fix_of_each_row(self):
		"""Books that differ, failed records, and review items by cause: each row opens its fix."""
		connection = make_connection("9800000000002499")
		frappe.get_doc(
			{
				"doctype": "QuickBooks Review Item",
				"connection": connection.name,
				"category": "Tax Not Mapped",
				"status": "Open",
				"qbo_entity": "Invoice",
				"qbo_id": "9001",
			}
		).insert(ignore_permissions=True)
		card = {**finish.summary(connection), "books_match": False}
		issues = finish.issues_of(connection, card)
		self.assertEqual(issues[0], {"count": 1, "text": "The books do not match", "action": "check"})
		self.assertEqual(issues[1]["text"], "1 record uses a tax code with no mapping")
		self.assertEqual(issues[1]["action"], "map")
		self.assertEqual(finish.issue_text("Conflict", 3), "3 records changed on both sides")
		self.assertEqual(finish.issue_text(None, 2), "2 other records to review")
		labels = [s["label"] for s in finish.stats_of(connection)]
		self.assertEqual(labels, ["Invoices", "Bills", "Accounts mapped"])
		source = js_source(SUMMARY)
		self.assertIn('__("Nothing to review.")', source)

	def test_finish_stamps_the_date_the_company_went_live(self):
		self.assertIn('connection.db_set({"setup_complete": 1, "live_since": now_datetime()})', js_source(finish.__file__))

	def test_the_summary_card_has_no_heading_that_counts_its_rows(self):
		"""The list headings show no count (owner decision of 14 Dec 2026)."""
		source = js_source(SUMMARY)
		self.assertIn("list_section($parent, title) {", source)
		self.assertNotIn("qbs-list-count", source)

	def test_a_reader_gets_no_secret_hint(self):
		"""Only a user who can change the secrets gets their last four characters."""
		connection = make_connection("9800000000002402")
		self.assertTrue(wizard.setup_state(connection.name)["connection"]["secret_hints"]["client_secret"])
		ensure_user(READER_USER, ["Accounts Manager"])
		with set_user(READER_USER):
			self.assertEqual(page.get_setup_state(connection.name)["connection"]["secret_hints"], {})

	# ------------------------------------------------------------ visual polish (24 Nov 2026)

	def test_the_card_resets_the_control_margin_with_the_weight_of_the_core_rule(self):
		"""Core ".form-group.frappe-control:last-child" adds 8px under each control. The reset must
		match its weight, or switch rows, tax selects and setting inputs sit off centre."""
		css = js_source(SETUP_CSS)
		self.assertIn(".qbs-card-b .form-group.frappe-control:last-child { margin-bottom: 0; }", css)
		self.assertIn(".qbs-card-b label.switch-control { padding-top: 0; padding-bottom: 0; }", css)

	def test_the_page_uses_the_type_scale_and_the_4px_grid(self):
		"""Each space is a step of 4px. Only 2px may sit between a label and its own line."""
		css = js_source(SETUP_CSS)
		self.assertNotIn("12.5px", css)
		for value in re.findall(r"(?:margin|padding|gap)[a-z-]*:\s*([^;]+);", css):
			for part in re.findall(r"-?(\d+)px", value):
				self.assertTrue(int(part) % 4 == 0 or int(part) == 2, value)

	def test_a_name_and_the_value_to_copy_use_the_text_colour(self):
		css = js_source(SETUP_CSS)
		self.assertIn("color: var(--text-color); overflow-wrap: anywhere; word-break: normal;", css)
		self.assertNotIn("break-all", css)
		self.assertIn(".qbs-box-title { display: flex; align-items: center; gap: 8px; font-size: var(--text-base); font-weight: 500; color: var(--ink-gray-9, var(--text-color)); }", css)

	def test_a_phone_shows_one_step_line_and_full_width_rows(self):
		css = js_source(SETUP_CSS)
		# Only the caption of the open step shows under the bar.
		self.assertIn(".qbs-rail-captions li:not(:has(.active)) { display: none; }", css)
		self.assertIn(".qbs-live-head .qbs-box-text { flex-basis: 100%; order: 2; }", css)
		self.assertIn(".qbs-setting-input { width: 100%; max-width: none; }", css)

	def test_a_disclosure_turns_its_chevron_and_says_it_is_open(self):
		"""Both folded sections use the one helper of the shell, with aria-expanded."""
		self.assertIn('$toggle.attr("aria-expanded"', js_source(SHELL))
		self.assertIn('this.disclosure($parent, __("More options"))', js_source(TAXES))
		self.assertIn('this.disclosure($settings, __("More options"))', js_source(CONNECT))
		self.assertIn('[aria-expanded="true"] > svg { transform: rotate(180deg); }', js_source(SETUP_CSS))

	def test_a_status_badge_has_the_default_size_and_no_icon(self):
		for relative in SETUP_JS:
			source = js_source(relative)
			for call in re.findall(r"frappe\.ui\.badge\(\{[^}]*\}", source):
				self.assertNotIn('size: "lg"', call, relative)
				self.assertNotIn("icon:", call, relative)
