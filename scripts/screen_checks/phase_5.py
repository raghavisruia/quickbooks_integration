#!/usr/bin/env python3
"""Phase 5 screen check: the history import in the Migrate step, the checks as of today, the
imported documents, and the review item of an unsupported structure.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_5.py <connection>

The connection must have its masters migrated, a history start date of 2026-11-01, and a cutover
date of 2026-11-21. The jobs run for real against the sandbox, so a worker must run.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-5"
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

		page.goto(f"{BASE}/desk/quickbooks-setup?connection={connection}")
		page.wait_for_selector(".qbs-wizard .qbs-card", timeout=60000)
		page.evaluate(f"() => {WIZARD}.load('migrate')")
		page.wait_for_selector(".qbs-migrate-row", timeout=60000)
		before = count_runs(page, connection, "reconcile")
		page.get_by_role("button", name="Migrate opening balances").click()
		wait_for_new(page, connection, "reconcile", before)
		page.evaluate(f"() => {WIZARD}.refresh_migrate()")
		page.wait_for_function(
			"() => /History import/.test(document.querySelector('.qbs-migrate').innerText)", timeout=60000
		)
		checks.append(("history", "the history step ran after the opening steps"))
		shot("01-migrate-history-import", 2000)

		page.evaluate(f"() => {WIZARD}.load('reconcile')")
		page.wait_for_selector(".qbs-migrate-row", timeout=60000)
		page.wait_for_timeout(2000)
		text = page.locator(".qbs-migrate").inner_text()
		assert "R2 today" in text and "R3 today" in text, "the checks as of today are not on the page"
		assert "Every check passed" in text, "the reconciliation did not pass"
		checks.append(("reconcile", "R1 to R6 and R2 to R4 today PASS"))
		shot("02-reconcile-today")

		page.goto(
			f"{BASE}/desk/query-report/QuickBooks Reconciliation?connection={connection}&check=R3 today"
		)
		page.wait_for_selector(".dt-row, .datatable", timeout=60000)
		shot("03-report-parties-today", 2500)

		page.goto(
			f"{BASE}/desk/sales-invoice?qbo_connection={connection}&posting_date=%5B%22%3E%22%2C%222026-10-31%22%5D"
		)
		page.wait_for_selector(".list-row-container, .frappe-list", timeout=60000)
		shot("04-imported-sales-invoices", 2500)

		# The submitted invoice of QBO number QMS-H01 (a cancelled dev run can hold the plain name).
		name = page.evaluate(
			"() => frappe.xcall('frappe.client.get_value', {doctype: 'Sales Invoice', fieldname: 'name',"
			f" filters: {{qbo_connection: '{connection}', qbo_doc_number: 'QMS-H01', is_return: 0, docstatus: 1}}}})"
			".then((r) => r.name)"
		)
		page.goto(f"{BASE}/desk/sales-invoice/{name}")
		page.wait_for_selector(".form-layout", timeout=60000)
		shot("05-invoice-with-tax-and-stock", 2500)

		page.goto(f"{BASE}/desk/quickbooks-review-item?connection={connection}&status=Open")
		page.wait_for_function("() => /negative quantity/.test(document.body.innerText)", timeout=60000)
		checks.append(("review", "the invoice with a negative quantity line is in review"))
		shot("06-review-items", 2500)
		browser.close()
	errors = [e for e in errors if "favicon" not in e and "ERR_ABORTED" not in e]
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
