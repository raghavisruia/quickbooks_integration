#!/usr/bin/env python3
"""Phase 12 screen check: the QuickBooks row on documents and the QuickBooks Sync page.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_integration/scripts/screen_checks/phase_12.py <connection>

The connection must have synced Sales Invoices (QBC-0007 on the dev site). For the failed row, the
check sets one Excluded row to Failed for a moment. For the draft row, it sets the mode to Two-way
Sync and makes a draft copy of an invoice. At the end it puts each value back and deletes the draft.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
SITE = os.environ.get("QMS_SCREEN_SITE", "quickbooks.localhost")
BENCH = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-12"
SEED = "quickbooks_integration.tests.screen_seed"
TABS = ("all", "failed", "in_review", "queued", "synced", "excluded")


def bench(method: str, *args, **kwargs) -> str:
	command = ["bench", "--site", SITE, "execute", method, "--args", json.dumps(list(args))]
	if kwargs:
		command += ["--kwargs", json.dumps(kwargs)]
	out = subprocess.run(command, cwd=BENCH, check=True, capture_output=True, text=True).stdout.strip()
	return out.splitlines()[-1] if out else ""


def parse(out: str):
	"""bench execute prints JSON for a list or a dict, and a plain string as it is."""
	try:
		return json.loads(out) if out else None
	except ValueError:
		return out


def value(doctype: str, filters, field):
	return parse(bench("frappe.db.get_value", doctype, filters, field))


def login(context) -> None:
	response = context.request.post(
		f"{BASE}/api/method/login",
		form={
			"usr": os.environ.get("QMS_SCREEN_USER", "qms-manager@example.com"),
			"pwd": os.environ["QMS_SCREEN_PASSWORD"],
		},
	)
	assert response.ok, "login failed"


def main() -> int:
	connection = sys.argv[1] if len(sys.argv) > 1 else "QBC-0007"
	OUT.mkdir(parents=True, exist_ok=True)
	errors, checks, restore = [], [], []
	rows = parse(
		bench(
			"frappe.get_all",
			"QuickBooks Record Map",
			filters={"connection": connection, "status": "Synced", "document_type": "Sales Invoice"},
			fields=["name", "document_name"],
			order_by="last_synced desc",
			limit=2,
		)
	)
	synced, other = [r["name"] for r in rows], [r["document_name"] for r in rows]
	synced, failed = (synced[0], other[0]), (synced[1], other[1])
	mode = value("QuickBooks Connection", connection, "mode")
	draft = None
	try:
		with sync_playwright() as p:
			browser = p.chromium.launch()
			context = browser.new_context(viewport={"width": 1400, "height": 900})
			login(context)
			page = context.new_page()
			page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
			page.on("pageerror", lambda e: errors.append(str(e)))

			def shot(name, wait=800):
				page.wait_for_timeout(wait)
				page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)

			def open_form(name):
				page.goto(f"{BASE}/desk/sales-invoice/{name}")
				page.wait_for_selector(".qbs-sync-row-section .es-badge", timeout=60000)
				return page.locator(".qbs-sync-row-section .es-badge").inner_text().strip()

			# P12-S01: a synced invoice, and the hover card.
			label = open_form(synced[1])
			assert label == "Synced", label
			placed = page.evaluate(
				"() => !!document.querySelector('.form-sidebar .sidebar-meta-details + .qbs-sync-row-section')"
			)
			assert placed, "the row is not after .sidebar-meta-details"
			shot("row-synced")
			page.locator(".qbs-sync-row-section .es-badge").hover()
			page.wait_for_selector(".qbs-sync-card", timeout=10000)
			shot("row-synced-hover", 400)
			checks.append(
				("synced row", "the row after the meta details shows Synced; the hover card says when")
			)

			# P12-S03 and P12-S05: a failed row repaints without a reload, with its reason and Retry.
			old = parse(
				bench(
					f"{SEED}.set_row",
					failed[0],
					json.dumps(
						{"status": "Failed", "reason": "QuickBooks refused the customer: the name is in use."}
					),
				)
			)
			restore.append((failed[0], old))
			page.goto(f"{BASE}/desk/sales-invoice/{failed[1]}")
			page.wait_for_function(
				"() => document.querySelector('.qbs-sync-row-section .es-badge')?.innerText.trim() === 'Failed'",
				timeout=60000,
			)
			page.locator(".qbs-sync-row-section .es-badge").hover()
			page.wait_for_selector(".qbs-sync-card", timeout=10000)
			shot("row-failed-hover", 400)
			assert page.get_by_role("button", name="QuickBooks").count() >= 1, "no QuickBooks toolbar group"
			bench(f"{SEED}.set_row", failed[0], json.dumps(old))
			restore.pop()
			page.wait_for_function(
				"() => document.querySelector('.qbs-sync-row-section .es-badge')?.innerText.trim() === 'Synced'",
				timeout=30000,
			)
			checks.append(
				(
					"failed row",
					"Failed shows its reason; the realtime event repaints the row to Synced without a reload",
				)
			)

			# The other states of the row, one at a time, put back after each one.
			for status, label in (("Queued", "Queued"), ("In Review", "In review"), ("Excluded", "Excluded")):
				old = parse(
					bench(
						f"{SEED}.set_row",
						failed[0],
						json.dumps({"status": status, "reason": f"Sample reason: {label}."}),
					)
				)
				page.goto(f"{BASE}/desk/sales-invoice/{failed[1]}")
				page.wait_for_function(
					f"() => document.querySelector('.qbs-sync-row-section .es-badge')?.innerText.trim() === '{label}'",
					timeout=60000,
				)
				shot(f"row-{status.lower().replace(' ', '-')}", 400)
				bench(f"{SEED}.set_row", failed[0], json.dumps(old))
			checks.append(("row states", "Queued, In review, and Excluded show their labels"))

			# P12-S02: a draft in Two-way Sync shows "Submit to sync".
			bench("frappe.db.set_value", "QuickBooks Connection", connection, "mode", "Two-way Sync")
			draft = parse(bench(f"{SEED}.make_draft", synced[1]))
			label = open_form(draft)
			assert label == "Submit to sync", label
			shot("row-draft")
			checks.append(("draft row", "a draft in Two-way Sync shows Submit to sync"))
			bench("frappe.db.set_value", "QuickBooks Connection", connection, "mode", "Migrate")
			page.goto(f"{BASE}/desk/sales-invoice/{synced[1]}")
			page.wait_for_selector(".form-sidebar .sidebar-meta-details", timeout=60000)
			page.wait_for_timeout(2500)
			assert page.locator(".qbs-sync-row-section").count() == 0, "a row shows in Migrate mode"
			checks.append(("migrate mode", "no row shows in Migrate mode"))
			bench("frappe.db.set_value", "QuickBooks Connection", connection, "mode", mode)

			# The sync page, each tab, the hover card of a status, and the empty state.
			page.goto(f"{BASE}/desk/quickbooks-sync-monitor")
			page.wait_for_selector(".qbs-sync-cards .es-stat-card", timeout=60000)
			page.wait_for_selector(
				".qbs-sync-table .qbs-sync-status, .qbs-sync-table .qbs-sync-empty", timeout=60000
			)
			shot("sync-page")
			for tab in TABS:
				page.evaluate(f"() => frappe.pages['quickbooks-sync-monitor'].qbs_sync.select_tab('{tab}')")
				page.wait_for_selector(
					".qbs-sync-table .qbs-sync-status, .qbs-sync-table .qbs-sync-empty", timeout=60000
				)
				shot(f"sync-tab-{tab}")
			checks.append(("tabs", "each tab renders"))
			page.evaluate("() => frappe.pages['quickbooks-sync-monitor'].qbs_sync.select_tab('all')")
			page.wait_for_selector(".qbs-sync-table .qbs-sync-status", timeout=60000)
			page.locator(".qbs-sync-status").first.hover()
			page.wait_for_selector(".qbs-sync-card", timeout=10000)
			shot("sync-status-hover", 400)
			page.locator(".qbs-sync-card-synced").first.click()
			page.wait_for_function(
				"() => frappe.pages['quickbooks-sync-monitor'].qbs_sync.tab === 'synced'", timeout=30000
			)
			checks.append(("card click", "a click on the Synced card opens its tab"))
			page.evaluate(
				"() => { const s = frappe.pages['quickbooks-sync-monitor'].qbs_sync; s.filters.direction.set_value('to_qb'); s.filters.from_date.set_value('2001-01-01'); s.filters.to_date.set_value('2001-01-02'); }"
			)
			page.wait_for_selector(".qbs-sync-table .qbs-sync-empty", timeout=60000)
			shot("sync-empty")
			checks.append(("empty", "no row matches: the empty state shows"))

			# A failed row on the sync page: its reason, and Retry selected on the Failed tab.
			old = parse(
				bench(
					f"{SEED}.set_row",
					failed[0],
					json.dumps(
						{"status": "Failed", "reason": "QuickBooks refused the customer: the name is in use."}
					),
				)
			)
			restore.append((failed[0], old))
			page.goto(f"{BASE}/desk/quickbooks-sync-monitor")
			page.wait_for_selector(".qbs-sync-cards .es-stat-card", timeout=60000)
			page.evaluate("() => frappe.pages['quickbooks-sync-monitor'].qbs_sync.select_tab('failed')")
			page.wait_for_selector(".qbs-sync-table .qbs-sync-status", timeout=60000)
			page.locator(
				".qbs-sync-table .dt-row-0 .dt-cell__content--col-0 input[type=checkbox]"
			).first.check()
			page.locator(".qbs-sync-status").first.hover()
			page.wait_for_selector(".qbs-sync-card", timeout=10000)
			assert page.get_by_role("button", name="Retry selected").count() == 1, "no Retry selected"
			shot("sync-failed-row", 400)
			bench(f"{SEED}.set_row", failed[0], json.dumps(old))
			restore.pop()
			checks.append(("failed on the page", "a failed row shows its reason, and Retry selected shows"))

			# Sample states that the site cannot reach now: the real render functions draw them.
			sync = "frappe.pages['quickbooks-sync-monitor'].qbs_sync"
			page.evaluate(f"() => {sync}.render_loading()")
			shot("sync-loading", 300)
			page.evaluate(
				f"() => {sync}.render_alerts([{{key: 'paused', theme: 'yellow', title: 'Sync is paused.'}}, {{key: 'budget', theme: 'yellow', title: 'You used 95% of this month\\'s QuickBooks limit. ERPNext now checks QuickBooks less often.'}}])"
			)
			shot("sync-alerts-sample", 300)
			page.evaluate(f"() => {sync}.render_error()")
			shot("sync-error", 300)
			checks.append(
				("sample states", "loading, the paused and budget alerts, and the error state render")
			)

			mobile = browser.new_context(viewport={"width": 390, "height": 844})
			login(mobile)
			small = mobile.new_page()
			small.on("pageerror", lambda e: errors.append(str(e)))
			small.goto(f"{BASE}/desk/quickbooks-sync-monitor")
			small.wait_for_selector(".qbs-sync-cards .es-stat-card", timeout=60000)
			small.wait_for_timeout(1000)
			small.wait_for_selector(".qbs-sync-table .qbs-sync-status", timeout=60000)
			small.screenshot(path=str(OUT / "mobile-sync-page.png"), full_page=True)
			checks.append(("mobile", "the sync page at 390 x 844"))
			browser.close()
	finally:
		for name, old in restore:
			bench(f"{SEED}.set_row", name, json.dumps(old))
		bench("frappe.db.set_value", "QuickBooks Connection", connection, "mode", mode)
		if draft:
			bench(f"{SEED}.drop_draft", draft)
		checks.append(
			("restore", f"mode {value('QuickBooks Connection', connection, 'mode')}; draft removed")
		)
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
