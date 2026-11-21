#!/usr/bin/env python3
"""Phase 3 screen check: the tax mapping step and the Migrate step with live progress.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_3.py <connection>

The connection must be connected to a sandbox and complete up to the Readiness step.
The masters job runs for real against the sandbox, so a worker must run.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-3"
WIZARD = "frappe.pages['quickbooks-setup'].qbs"


def main() -> int:
	connection = sys.argv[1] if len(sys.argv) > 1 else "QBC-0007"
	user = os.environ.get("QMS_SCREEN_USER", "qms-manager@example.com")
	OUT.mkdir(parents=True, exist_ok=True)
	errors, checks = [], []
	with sync_playwright() as p:
		browser = p.chromium.launch()
		context = browser.new_context(viewport={"width": 1400, "height": 900})
		login = context.request.post(
			f"{BASE}/api/method/login", form={"usr": user, "pwd": os.environ["QMS_SCREEN_PASSWORD"]}
		)
		assert login.ok, "login failed"
		page = context.new_page()
		page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
		page.on("pageerror", lambda e: errors.append(str(e)))

		def shot(name, wait=1000):
			page.wait_for_timeout(wait)
			page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)

		page.goto(f"{BASE}/desk/quickbooks-setup?connection={connection}")
		page.wait_for_selector(".qbs-wizard .qbs-card", timeout=60000)
		page.evaluate(f"() => {WIZARD}.load('mapping')")
		page.wait_for_selector(".qbs-taxes", timeout=60000)
		with page.expect_response(lambda r: "load_tax_codes" in r.url, timeout=180000):
			page.get_by_role("button", name="Reload tax codes").or_(
				page.get_by_role("button", name="Load tax codes from QuickBooks")
			).first.click()
		# The load runs as a job. The page polls until it ends, and gates "Save & continue" meanwhile.
		page.wait_for_function(f"() => !{WIZARD}.tax_loading", timeout=300000, polling=1000)
		page.wait_for_function(
			"() => { const b = [...document.querySelectorAll('.qbs-tax-row .es-badge')];"
			" return b.length && b.every(x => x.innerText.trim() === 'Mapped'); }",
			timeout=120000,
		)
		badges = page.locator(".qbs-tax-row .es-badge").all_inner_texts()
		assert badges and all(b.strip() == "Mapped" for b in badges), f"tax codes not mapped: {badges}"
		checks.append(("tax mapping", f"{len(badges)} US tax codes mapped with templates"))
		shot("01-mapping-tax-codes-mapped")

		page.get_by_role("button", name="Save & continue").click()
		page.wait_for_selector(".qbs-migrate", timeout=60000)
		expect(page.locator(".qbs-title")).to_have_text("Migrate the QuickBooks data")
		shot("02-migrate-before-run", 2000)

		count_r1 = (
			"() => frappe.xcall('frappe.client.get_count', {doctype: 'QuickBooks Sync Run',"
			f" filters: {{connection: '{connection}', step: 'R1'}}}})"
		)
		# The Mapping save must end first: the page ignores a second press while it is busy.
		page.wait_for_function(f"() => !{WIZARD}.busy", timeout=60000)
		before = page.evaluate(count_r1)
		# The handler of the footer button. A toast can cover the button in the bottom corner.
		# The footer button's handler: the page ignores a press while it is busy, so it waited above.
		page.evaluate(f"() => {WIZARD}.on_next()")
		page.wait_for_timeout(3000)
		# The defect: a late tax code answer pulled the page back to Mapping after the start.
		assert page.evaluate(f"() => {WIZARD}.cur") == "migrate", "the page left the Migrate step"
		page.wait_for_selector(".qbs-migrate-row", timeout=120000)
		running = page.locator(".qbs-migrate .es-alert", has_text="The masters migration is running")
		try:
			running.wait_for(timeout=15000)
			checks.append(("job running", "the step shows the running alert while the job runs"))
		except Exception:
			checks.append(("job running", "the job ended before the first poll"))
		shot("03-migrate-running", 500)
		# Wait for a new check R1, which the job stores at its end, then for the page to show it.
		for _ in range(300):
			if page.evaluate(count_r1) > before:
				break
			page.wait_for_timeout(2000)
		else:
			raise AssertionError("the masters job did not end")
		page.evaluate(f"() => {WIZARD}.refresh_migrate()")
		page.wait_for_function(
			"() => { const rows = document.querySelectorAll('.qbs-migrate-row'); if (!rows.length) return false;"
			" return [...rows].every(r => /Completed/.test(r.innerText)) && /PASS|FAIL/.test(document.querySelector('.qbs-migrate').innerText); }",
			timeout=600000,
			polling=2000,
		)
		text = page.locator(".qbs-migrate").inner_text()
		assert "PASS" in text, "check R1 did not pass"
		checks.append(("masters", "every entity Completed, check R1 PASS"))
		shot("04-migrate-done-r1-pass")

		page.goto(f"{BASE}/desk/quickbooks-record-map?connection={connection}")
		page.wait_for_selector(".frappe-list", timeout=30000)
		shot("05-record-map-list", 2000)
		browser.close()
	errors = [e for e in errors if "favicon" not in e and "ERR_ABORTED" not in e]
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
