#!/usr/bin/env python3
"""Phase 6 screen check: Sync Now, the Sync Monitor, the Review page, and the form status badge.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_6.py <connection>

The connection must be in One-way Sync with its cursor before the changes of
tests/seed_changes.py. The poll runs for real against the sandbox, so a worker must run.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-6"
WIZARD = "frappe.pages['quickbooks-setup'].qbs"


def count_runs(page, connection: str, step: str) -> int:
	return page.evaluate(
		"() => frappe.xcall('frappe.client.get_count', {doctype: 'QuickBooks Sync Run',"
		f" filters: {{connection: '{connection}', step: '{step}', status: 'Completed'}}}})"
	)


def wait_for_new(page, connection: str, step: str, before: int) -> None:
	for _ in range(300):
		if count_runs(page, connection, step) > before:
			return
		page.wait_for_timeout(2000)
	raise AssertionError(f"no new {step} run")


def count_polls(page, connection: str) -> int:
	return page.evaluate(
		"() => frappe.xcall('frappe.client.get_count', {doctype: 'QuickBooks Sync Run',"
		f" filters: {{connection: '{connection}', run_type: 'CDC Poll', status: 'Completed'}}}})"
	)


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

		page.goto(f"{BASE}/desk/quickbooks-connection/{connection}")
		page.wait_for_selector(".form-layout", timeout=60000)
		before = count_polls(page, connection)
		page.evaluate("() => cur_frm.call('sync_now')")
		for _ in range(150):
			if count_polls(page, connection) > before:
				break
			page.wait_for_timeout(2000)
		assert count_polls(page, connection) > before, "the poll did not run"
		checks.append(("poll", "Sync Now queued a poll and the worker ran it"))

		page.goto(f"{BASE}/desk/quickbooks-sync-monitor?connection={connection}")
		page.wait_for_selector(".qbs-monitor-table .dt-row", timeout=60000)
		shot("01-sync-monitor", 2000)
		page.get_by_role("radio", name="In Review").click()
		page.wait_for_timeout(2000)
		shot("02-sync-monitor-in-review")
		checks.append(("monitor", "the Sync Monitor shows the counts, the tabs, and the rows"))

		page.goto(f"{BASE}/desk/quickbooks-review?connection={connection}")
		page.wait_for_selector(".qbs-review-table .dt-row", timeout=60000)
		shot("03-review-page", 2000)
		page.locator('.qbs-review-act[data-action="Link to an existing document"]').first.click()
		page.wait_for_selector(".modal-dialog", timeout=20000)
		shot("04-review-link-dialog")
		page.keyboard.press("Escape")
		checks.append(("review", "the Review page shows the items and their actions"))

		name = page.evaluate(
			"() => frappe.xcall('frappe.client.get_value', {doctype: 'Sales Invoice', fieldname: 'name',"
			f" filters: {{qbo_connection: '{connection}', qbo_doc_number: 'QMS-S01', docstatus: 1}}}})"
			".then((r) => r.name)"
		)
		page.goto(f"{BASE}/desk/sales-invoice/{name}")
		page.wait_for_selector(".qbs-sync-badge", timeout=60000)
		page.hover(".qbs-sync-badge .indicator-pill, .qbs-sync-badge > *")
		page.wait_for_timeout(1500)
		shot("05-form-status-badge")
		checks.append(("badge", "the synced invoice shows the QuickBooks badge and its hover card"))
		browser.close()
	errors = [e for e in errors if "favicon" not in e and "ERR_ABORTED" not in e]
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
