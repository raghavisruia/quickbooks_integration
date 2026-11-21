#!/usr/bin/env python3
"""Phase 2 screen check: the setup wizard, the workspace, and the connection form.

The check runs in a browser against the dev site. It saves one screenshot for each
screen, fails on a console error, and asserts the screen defects (a) to (e) that the
owner found in the first phase 2 run.

Usage (from the bench folder):
  QMS_SCREEN_USER=qms-manager@example.com QMS_SCREEN_PASSWORD=... \
  ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_2.py <connection>

The connection must be connected to a sandbox. The password comes from the
environment, so no secret is in the repository.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-2"
WIZARD = "frappe.pages['quickbooks-setup'].qbs"


class ScreenCheck:
	def __init__(self, page, connection: str):
		self.page = page
		self.connection = connection
		self.errors: list[str] = []
		self.results: list[tuple[str, str]] = []
		page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
		page.on("pageerror", lambda e: self.errors.append(str(e)))

	def shot(self, name: str, wait: int = 1200) -> None:
		self.page.wait_for_timeout(wait)
		self.page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)

	def click(self, label: str) -> None:
		self.page.get_by_role("button", name=label, exact=True).first.click()

	def passed(self, check: str, detail: str) -> None:
		self.results.append((check, detail))

	def open_step(self, step: str, selector: str) -> None:
		self.page.evaluate(
			f"() => {{ {WIZARD}.connection = '{self.connection}'; return {WIZARD}.load('{step}'); }}"
		)
		self.page.wait_for_selector(selector, timeout=60000)

	# ------------------------------------------------------------ screens

	def workspace_and_states(self) -> None:
		self.page.goto(f"{BASE}/desk/quickbooks")
		self.page.wait_for_selector(".page-head", timeout=30000)
		self.shot("00-workspace", 2000)
		self.page.goto(f"{BASE}/desk/quickbooks-setup")
		self.page.wait_for_selector(".qbs-wizard .qbs-body", timeout=30000)
		self.page.wait_for_timeout(1500)
		self.page.evaluate(f"() => {WIZARD}.render_empty()")
		self.shot("01-wizard-empty-state", 500)
		self.page.evaluate(f"() => {WIZARD}.render_loading()")
		self.shot("02-wizard-loading-state", 100)

	def connect(self) -> None:
		self.open_step("connect", ".qbs-card")
		self.shot("03-connect")
		self.click("Test connection")
		self.page.wait_for_selector(".qbs-result .es-alert", timeout=60000)
		self.shot("04-connect-tested")

	def company(self) -> None:
		"""(a) "Existing company" shows only for the path "Existing Company"."""
		self.open_step("company", ".qbs-card")
		self.page.evaluate(
			f"() => {WIZARD}.call('read_profile', {{connection: '{self.connection}'}}).then(() => {WIZARD}.load('company'))"
		)
		self.page.wait_for_selector(".qbs-kv", timeout=60000)
		existing = self.page.locator(".qbs-card div.frappe-control[data-fieldname='company']")
		new_name = self.page.locator(".qbs-card div.frappe-control[data-fieldname='company_name']")
		expect(existing).to_be_hidden()
		self.page.locator(".es-tab-buttons button", has_text="Existing company").click()
		expect(existing).to_be_visible()
		expect(new_name).to_be_hidden()
		self.shot("05b-company-existing-path", 300)
		self.page.locator(".es-tab-buttons button", has_text="New company").click()
		expect(existing).to_be_hidden()
		expect(new_name).to_be_visible()
		self.passed("(a) company path", "Existing company is hidden for the path New Company")
		self.shot("05-company-profile")
		self.click("Save & continue")
		self.page.wait_for_selector("[data-fieldname='cutover_date']", timeout=120000)

	def stepper_labels(self) -> None:
		"""(c) The stepper shows the full label "Dates and Mode"."""
		label = self.page.locator(".qbs-step-btn", has_text="Dates and Mode")
		expect(label).to_have_text("Dates and Mode")
		clipped = label.evaluate(
			"(el) => el.scrollWidth > el.clientWidth || el.scrollHeight > el.clientHeight"
		)
		assert not clipped, "the stepper label 'Dates and Mode' is clipped"
		self.passed("(c) stepper label", "the label 'Dates and Mode' shows in full")
		self.shot("06-dates")

	def dates(self) -> None:
		cutover = self.page.locator("[data-fieldname='cutover_date'] input")
		if not cutover.input_value():
			fmt = self.page.evaluate("() => frappe.boot.sysdefaults.date_format || 'dd-mm-yyyy'")
			cutover.fill(fmt.replace("yyyy", "2025").replace("mm", "12").replace("dd", "31"))
			self.page.keyboard.press("Escape")
			self.page.locator(".qbs-title").click()
			self.page.wait_for_timeout(500)
		self.click("Save & continue")
		self.page.wait_for_selector(".qbs-readiness", timeout=60000)
		self.shot("07-readiness-empty")

	def readiness(self) -> None:
		"""(b) The stock value tolerance item never has an error icon."""
		run = f"{WIZARD}.call('run_readiness', {{connection: '{self.connection}'}})"
		self.page.evaluate(f"() => {run}.then(() => {WIZARD}.poll_readiness())")
		self.page.wait_for_selector(".qbs-readiness .es-alert", timeout=120000)
		items = self.page.evaluate(f"() => {WIZARD}.state.readiness")
		item = next(i for i in items if i["key"] == "stock_tolerance")
		want = "warning" if item["count"] > 0 else "info"
		assert item["severity"] == want, f"stock tolerance severity {item['severity']}, want {want}"
		alert = self.page.locator(".qbs-readiness .es-alert", has_text="Stock value tolerance")
		theme = alert.evaluate("(el) => el.className")
		assert "red" not in theme, f"the stock tolerance alert is red: {theme}"
		self.passed("(b) stock tolerance", f"count {item['count']}, icon {want}, not red")
		self.shot("08-readiness")
		self.click("Save & continue")
		self.page.wait_for_selector(".qbs-taxes", timeout=60000)

	def mapping(self) -> None:
		"""(e) The temporary opening account has a default from the company and a help text."""
		self.page.evaluate(
			f"() => {{ {WIZARD}.state.connection.temporary_opening_account = null; {WIZARD}.render(); }}"
		)
		default = self.page.evaluate(f"() => {WIZARD}.state.default_temporary_opening_account")
		assert default, "the company has no Temporary account"
		field = self.page.locator(".qbs-card div.frappe-control[data-fieldname='temporary_opening_account']")
		expect(field.locator("input")).to_have_value(default)
		expect(field.locator(".help-box")).to_contain_text("opening entries")
		self.passed("(e) temporary opening account", f"default {default}, with help text")
		self.shot("09-mapping")
		if not self.page.locator(".qbs-tax-row").count():
			self.click("Load tax codes from QuickBooks")
			self.page.wait_for_selector(".qbs-tax-row", timeout=120000)
		self.shot("10-mapping-taxes")
		self.page.evaluate(f"() => {{ {WIZARD}.cur = 'migrate'; {WIZARD}.render(); }}")
		self.shot("11-locked-step", 1500)

	def connection_form(self) -> None:
		"""(d) A new connection form shows a status badge with a real status, never "null"."""
		self.page.goto(f"{BASE}/desk/quickbooks-connection/new")
		self.page.wait_for_selector("[data-fieldname='client_id'] input", timeout=30000)
		self.page.wait_for_timeout(1000)
		self.page.fill("[data-fieldname='client_id'] input", "QMS-TEST-screen-check")
		self.page.fill("[data-fieldname='client_secret'] input", "QMS-TEST-not-a-secret")
		self.page.keyboard.press("Control+s")
		self.page.wait_for_url("**/QBC-*", timeout=30000)
		self.page.wait_for_timeout(1500)
		title = self.page.locator(".page-head .title-area").inner_text()
		name = self.page.evaluate("() => cur_frm.doc.name")
		self.shot("12b-connection-form-new", 300)
		self.page.evaluate(
			f"() => frappe.xcall('frappe.client.delete', {{doctype: 'QuickBooks Connection', name: '{name}'}})"
		)
		assert "null" not in title.lower(), f"the form title has a null badge: {title!r}"
		assert "Not Connected" in title, f"the form title has no status: {title!r}"
		self.passed("(d) connection form title", "the badge after the first save is 'Not Connected'")
		self.page.goto(f"{BASE}/desk/quickbooks-connection/{self.connection}")
		self.page.wait_for_selector("[data-fieldname='client_id'] input", timeout=30000)
		self.page.wait_for_timeout(1500)
		self.page.get_by_role("button", name="QuickBooks", exact=True).click()
		self.shot("12-connection-form-menu", 500)
		self.page.goto(f"{BASE}/desk/quickbooks-tax-map")
		self.page.wait_for_selector(".frappe-list", timeout=30000)
		self.shot("13-tax-map-list")


def main() -> int:
	connection = sys.argv[1] if len(sys.argv) > 1 else "QBC-0007"
	user = os.environ.get("QMS_SCREEN_USER", "qms-manager@example.com")
	password = os.environ["QMS_SCREEN_PASSWORD"]
	OUT.mkdir(parents=True, exist_ok=True)
	with sync_playwright() as p:
		browser = p.chromium.launch()
		context = browser.new_context(viewport={"width": 1400, "height": 900})
		login = context.request.post(f"{BASE}/api/method/login", form={"usr": user, "pwd": password})
		assert login.ok, "login failed"
		check = ScreenCheck(context.new_page(), connection)
		check.workspace_and_states()
		check.connect()
		check.company()
		check.stepper_labels()
		check.dates()
		check.readiness()
		check.mapping()
		check.connection_form()
		browser.close()
	errors = [e for e in check.errors if "favicon" not in e and "ERR_ABORTED" not in e]
	print(json.dumps({"checks": check.results, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
