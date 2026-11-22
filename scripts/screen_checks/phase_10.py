#!/usr/bin/env python3
"""Phase 10 screen check: the QuickBooks workspace links to the Sync Monitor, the Review page, and
the Reconciliation report, and each one opens.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_10.py <connection>
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-10"
LINKS = (
	("Sync Monitor", ".qbs-monitor-table", "sync-monitor"),
	("Review", ".qbs-review-tabs", "review"),
	("Reconciliation", ".report-wrapper, .dt-scrollable, .frappe-control", "reconciliation"),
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
		for label, selector, name in LINKS:
			page.goto(f"{BASE}/desk/quickbooks")
			link = page.get_by_role("link", name=label, exact=True).first
			link.wait_for(timeout=60000)
			if name == "sync-monitor":
				page.screenshot(path=str(OUT / "workspace.png"), full_page=True)
			link.click()
			page.wait_for_selector(selector, timeout=60000)
			page.wait_for_timeout(1500)
			page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
			checks.append((label, f"the workspace link opens {label}"))
		browser.close()
	print(json.dumps({"connection": connection, "checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
