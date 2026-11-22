#!/usr/bin/env python3
"""Phase 9 screen check: the Final Move step of QuickBooks Setup and the Review page summary.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_9.py <connection>

The connection must be in a sync mode, with the "extras" step run on it
(tests/extras_live.py), so it has disabled Auto Repeat records.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-9"
WIZARD = "frappe.pages['quickbooks-setup'].qbs"
METHOD = "quickbooks_migrate_sync.quickbooks_migrate_sync.page.quickbooks_setup.quickbooks_setup"


def disabled_count(page, connection: str) -> int:
	state = page.evaluate(f"() => frappe.xcall('{METHOD}.get_final_state', {{connection: '{connection}'}})")
	return sum(1 for r in state["auto_repeats"] if r["disabled"])


def main() -> int:
	connection = sys.argv[1] if len(sys.argv) > 1 else "QBC-0007"
	OUT.mkdir(parents=True, exist_ok=True)
	errors, checks = [], []
	with sync_playwright() as p:
		browser = p.chromium.launch()
		context = browser.new_context(viewport={"width": 1400, "height": 900})
		login = context.request.post(
			f"{BASE}/api/method/login",
			form={
				"usr": os.environ.get("QMS_SCREEN_USER", "qms-manager@example.com"),
				"pwd": os.environ["QMS_SCREEN_PASSWORD"],
			},
		)
		assert login.ok, "login failed"
		page = context.new_page()
		page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
		page.on("pageerror", lambda e: errors.append(str(e)))

		def shot(name, wait=1000):
			page.wait_for_timeout(wait)
			page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)

		page.goto(f"{BASE}/desk/quickbooks-setup")
		page.wait_for_function(
			f"() => {WIZARD} && {WIZARD}.state && {WIZARD}.state.connection", timeout=60000
		)
		page.evaluate(f"() => {{ {WIZARD}.connection = '{connection}'; {WIZARD}.load('final'); }}")
		page.wait_for_selector(".qbs-final .dt-row", timeout=60000)
		before = disabled_count(page, connection)
		assert before >= 1, "no disabled Auto Repeat to enable"
		shot("final-move-list")
		checks.append(("final list", f"the Final Move step lists {before} disabled Auto Repeat records"))

		state = page.evaluate(
			f"() => frappe.xcall('{METHOD}.get_final_state', {{connection: '{connection}'}})"
		)
		index = next(i for i, r in enumerate(state["auto_repeats"]) if r["disabled"])
		page.locator(f".qbs-final .dt-row-{index} .dt-cell__content--col-0 input[type=checkbox]").check()
		page.locator(".qbs-next").click()
		# In a sync mode the step asks for a confirmation first (round 1 of phase 9).
		page.get_by_role("button", name="Yes").click()
		for _ in range(30):
			if disabled_count(page, connection) == before - 1:
				break
			page.wait_for_timeout(1000)
		assert disabled_count(page, connection) == before - 1, "the selected Auto Repeat is not enabled"
		page.wait_for_selector(".qbs-final .dt-row", timeout=30000)
		shot("final-move-enabled", 1500)
		checks.append(("final enable", "Enable selected enabled the one selected Auto Repeat"))

		page.goto(f"{BASE}/desk/quickbooks-review?connection={connection}")
		page.wait_for_selector(".qbs-review-tabs", timeout=60000)
		page.wait_for_timeout(2000)
		shot("review-summary")
		fields = page.locator(".qbs-review-field-list li").count()
		checks.append(("review", f"the Review page shows {fields} custom fields that are not synced"))
		browser.close()
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
