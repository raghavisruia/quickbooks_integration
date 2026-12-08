"""Phase 9 on the recorded US data: budgets, recurring templates, and attachments (P9-S01 to P9-S04).

The class runs the masters, the opening, and the history of tests/test_history.py, then the last
migration step "extras" on the recorded `extras` fixture (tests/seed_extras.py made its budget and
its attachments; the two recurring bills are in the sandbox from the start).
"""

import frappe
from frappe.utils import flt
from freezegun import freeze_time

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.api.transport import set_transport
from quickbooks_integration.migrate.extras import read_extras
from quickbooks_integration.migrate.opening import run_step
from quickbooks_integration.tests.replay import ReplayTransport, load_fixture
from quickbooks_integration.tests.seed_extras import BUDGET_ACCOUNTS, FILES
from quickbooks_integration.tests.test_history import FIXTURES, HistoryTestCase

EXTRAS = (*FIXTURES, ("US", "extras"))
TODAY = "2026-11-20"


def recorded_attachables() -> list[dict]:
	for interaction in load_fixture("US", "extras")["interactions"]:
		body = interaction["response"].get("body") or {}
		if isinstance(body, dict) and "Attachable" in (body.get("QueryResponse") or {}):
			return body["QueryResponse"]["Attachable"]
	return []


class TestExtras(HistoryTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		set_transport(ReplayTransport.from_fixtures(*EXTRAS))
		cls.connection.db_set({"attachments_enabled": 1, "attachment_size_limit_mb": 1})
		cls.connection.reload()
		cls.data["extras"] = read_extras(QuickBooksClient(cls.connection), cls.connection)
		# A fixed day in the recorded fiscal year: the drafts and the Auto Repeat dates use today.
		with freeze_time(TODAY):
			cls.extras_run = run_step(cls.connection, cls.data, "extras")[0]

	def setUp(self):
		super().setUp()
		self.transport = ReplayTransport.from_fixtures(*EXTRAS)
		set_transport(self.transport)

	def budgets(self) -> list:
		names = frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": self.connection.name, "qbo_entity": "Budget", "status": "Synced"},
			pluck="document_name",
		)
		return [frappe.get_doc("Budget", name) for name in names]

	def test_p9_s01_a_budget_has_the_qbo_amount_of_each_month(self):
		"""P9-S01 (D28): the QBO budget gives one submitted Budget for each account. Each of its 12
		month rows has the QBO amount of that month, and an expense over it warns only."""
		from quickbooks_integration.mappers.masters.account import ledger_for

		budgets = {doc.account: doc for doc in self.budgets()}
		self.assertEqual(len(budgets), len(BUDGET_ACCOUNTS))
		for qbo_account, amount in BUDGET_ACCOUNTS.items():
			account = self.row("Account", qbo_account).document_name
			doc = budgets[ledger_for(account)]
			self.assertEqual(
				(doc.docstatus, doc.distribution_frequency, doc.distribute_equally), (1, "Monthly", 0)
			)
			months = [(str(r.start_date), flt(r.amount)) for r in doc.budget_distribution]
			self.assertEqual(months, [(f"2026-{m:02d}-01", amount * m) for m in range(1, 13)])
			self.assertAlmostEqual(flt(doc.budget_amount), amount * 78, places=2)
			self.assertEqual(doc.action_if_annual_budget_exceeded, "Warn")
		# An expense over the budget posts, with a warning only (design choice 2).
		frappe.db.savepoint("qms_budget")
		self.addCleanup(frappe.db.rollback, save_point="qms_budget")
		advertising = budgets[ledger_for(self.row("Account", "7").document_name)]
		cash = frappe.db.get_value(
			"Account",
			{"company": self.connection.company, "account_type": ("in", ("Cash", "Bank")), "is_group": 0},
		)
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.connection.company,
				"posting_date": TODAY,
				"accounts": [
					{
						"account": advertising.account,
						"debit_in_account_currency": 99999,
						"cost_center": advertising.cost_center,
					},
					{
						"account": cash,
						"credit_in_account_currency": 99999,
						"cost_center": advertising.cost_center,
					},
				],
			}
		)
		entry.insert(ignore_permissions=True)
		entry.submit()
		self.assertEqual(entry.docstatus, 1)
		# A second run makes no second Budget.
		run_step(self.connection, self.data, "extras")
		self.assertEqual(len(self.budgets()), len(BUDGET_ACCOUNTS))

	def test_p9_s02_a_recurring_template_is_a_draft_with_a_disabled_auto_repeat(self):
		"""P9-S02 (D29): each recurring bill becomes a draft Purchase Invoice with an Auto Repeat
		that is disabled. No submitted document comes from a template."""
		recurring = self.data["extras"]["recurring"]
		self.assertEqual(len(recurring), 2)
		for wrapper in recurring:
			bill = wrapper["Bill"]
			row = self.row("RecurringTransaction", f"Bill-{bill['Id']}")
			self.assertEqual((row.status, row.document_type), ("Synced", "Auto Repeat"), row.reason)
			repeat = frappe.get_doc("Auto Repeat", row.document_name)
			self.assertEqual((repeat.disabled, repeat.status, repeat.frequency), (1, "Disabled", "Monthly"))
			self.assertIsNone(repeat.next_schedule_date)
			draft = frappe.get_doc(repeat.reference_doctype, repeat.reference_document)
			self.assertEqual((draft.doctype, draft.docstatus), ("Purchase Invoice", 0))
			self.assertAlmostEqual(flt(draft.grand_total), flt(bill["TotalAmt"]), places=2)
			# The draft is a template: no QBO keys and no sync status.
			self.assertEqual((draft.qbo_id, draft.qbo_sync_status), (None, None))
			# The recorded schedule runs on day 1 (DayOfMonth), with the next date 2026-11-09. The
			# first document is the first day 1 after it (2026-12-01); Frappe counts the draft as
			# period 0, so the start is one month before (rounds 2 to 4 of phase 9).
			schedule = bill["RecurringInfo"]["ScheduleInfo"]
			self.assertEqual((schedule["DayOfMonth"], schedule["NextDate"]), (1, "2026-11-09"))
			self.assertEqual((str(repeat.start_date), repeat.repeat_on_day), ("2026-11-01", 1))
		# A second run makes no second draft.
		count = frappe.db.count("Auto Repeat", {"reference_doctype": "Purchase Invoice"})
		run_step(self.connection, self.data, "extras")
		self.assertEqual(frappe.db.count("Auto Repeat", {"reference_doctype": "Purchase Invoice"}), count)

	def test_p9_s03_the_final_move_lists_and_enables_the_selected_auto_repeat(self):
		"""P9-S03: the Final Move step lists the disabled Auto Repeat records, and enables only the
		selected one. Its first document comes on the first QBO day of the month on or after the
		QBO next date (rounds 2 to 4 of phase 9)."""
		from quickbooks_integration.setup.final_move import enable, final_state

		frappe.db.savepoint("qms_final")
		self.addCleanup(frappe.db.rollback, save_point="qms_final")
		# A day before the QBO next date of the recorded templates (2026-11-09).
		self.enterContext(freeze_time("2026-11-05"))
		rows = final_state(self.connection)["auto_repeats"]
		self.assertEqual([r.disabled for r in rows], [1, 1])
		state = enable(self.connection, [rows[0].name])
		self.assertEqual(state["enabled"], 1)
		after = {r.name: r for r in state["auto_repeats"]}
		self.assertEqual((after[rows[0].name].disabled, after[rows[1].name].disabled), (0, 1))
		enabled = frappe.get_doc("Auto Repeat", rows[0].name)
		self.assertEqual(str(enabled.next_schedule_date), "2026-12-01")
		with self.assertRaises(frappe.ValidationError):
			enable(self.connection, ["QMS-NOT-OURS"])

	def test_p11_s14_finish_shows_the_recurring_documents_and_enables_the_selected(self):
		"""P11-S14: the end of Move data lists the recurring documents only when templates exist, and
		"Finish" enables the selected ones and marks the setup complete."""
		from quickbooks_integration.setup.finish import finish_setup as save_go_live
		from quickbooks_integration.setup.finish import finish_state as go_live_state

		frappe.db.savepoint("qms_go_live")
		self.addCleanup(frappe.db.rollback, save_point="qms_go_live")
		self.enterContext(freeze_time("2026-11-05"))
		self.connection.db_set({"migration_complete": 1, "reconciled": 1})
		connection = frappe.get_doc("QuickBooks Connection", self.connection.name)
		rows = go_live_state(connection)["auto_repeats"]
		self.assertEqual(len(rows), 2)
		# A draft with no title shows its party name, not its document name (UX round 1).
		first = rows[0]
		frappe.db.set_value(first.reference_doctype, first.reference_document, "title", "")
		party = frappe.db.get_value(first.reference_doctype, first.reference_document, "supplier_name")
		self.assertTrue(party)
		shown = next(r for r in go_live_state(connection)["auto_repeats"] if r.name == first.name)
		self.assertEqual(shown.title, party)
		result = save_go_live(connection, [rows[0].name])
		self.assertEqual(result["enabled"], 1)
		self.assertEqual(frappe.db.get_value("Auto Repeat", rows[0].name, "disabled"), 0)
		self.assertEqual(frappe.db.get_value("Auto Repeat", rows[1].name, "disabled"), 1)
		self.assertEqual(frappe.db.get_value("QuickBooks Connection", connection.name, "setup_complete"), 1)
		self.assertEqual(len(go_live_state(connection)["auto_repeats"]), 1)

	def test_p9_s04_an_attachment_comes_in_as_a_file_and_a_large_one_is_skipped(self):
		"""P9-S04 (D30): each QBO attachment of the history invoice QMS-H01 becomes a private File on
		its Sales Invoice with the same bytes. The file of 1.2 MB is over the limit of 1 MB, so its
		row is Excluded with the reason."""
		invoice = self.row("Invoice", "145")
		files = {
			f.file_name: f
			for f in frappe.get_all(
				"File",
				filters={"attached_to_doctype": "Sales Invoice", "attached_to_name": invoice.document_name},
				fields=["name", "file_name", "is_private"],
			)
		}
		for name, _kind, content in FILES[:2]:
			self.assertIn(name, files)
			stored = frappe.get_doc("File", files[name].name).get_content()
			# A text file comes back as text.
			self.assertEqual(stored if isinstance(stored, bytes) else stored.encode(), content)
			self.assertEqual(files[name].is_private, 1)
		self.assertNotIn(FILES[2][0], files)
		large = next(r for r in recorded_attachables() if r["FileName"] == FILES[2][0])
		row = self.row("Attachable", large["Id"])
		self.assertEqual(row.status, "Excluded")
		self.assertIn("limit of the connection is 1 MB", row.reason)
		# A second run makes no second File.
		run_step(self.connection, self.data, "extras")
		self.assertEqual(
			frappe.db.count(
				"File", {"attached_to_doctype": "Sales Invoice", "attached_to_name": invoice.document_name}
			),
			len(files),
		)
