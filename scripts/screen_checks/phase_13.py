#!/usr/bin/env python3
"""Phase 13 screen check: the QuickBooks sidebar (W9), the workspace with and without the setup
alert, and each link of the sidebar.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_integration/scripts/screen_checks/phase_13.py <connection>

For the workspace with no alert, the check sets "setup complete" on the connection for a moment,
and puts the old value back at the end.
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
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-13"
GROUPS = ["Setup", "Sync", "Reports", "Other"]
# Each link of the sidebar, and the route that its screen has (round 2 of phase 13).
LINKS = [
	("QuickBooks Setup", ["quickbooks-setup"]),
	("QuickBooks Sync", ["quickbooks-sync-monitor"]),
	("Review", ["quickbooks-review"]),
	("Reconciliation", ["query-report", "QuickBooks Reconciliation"]),
	("QuickBooks API Logs", ["List", "QuickBooks API Log"]),
	("QuickBooks Settings", ["Form", "QuickBooks Settings"]),
	("Field Maps", ["List", "QuickBooks Field Map"]),
]


def bench(method: str, *args) -> str:
	out = subprocess.run(
		["bench", "--site", SITE, "execute", method, "--args", json.dumps(list(args))],
		cwd=BENCH,
		check=True,
		capture_output=True,
		text=True,
	).stdout.strip()
	return out.splitlines()[-1] if out else ""


def login(context) -> None:
	response = context.request.post(
		f"{BASE}/api/method/login",
		form={
			"usr": os.environ.get("QMS_SCREEN_USER", "qms-manager@example.com"),
			"pwd": os.environ["QMS_SCREEN_PASSWORD"],
		},
	)
	assert response.ok, "login failed"


def sidebar_state(page) -> dict:
	"""The labels of the sidebar in order, and which groups are open."""
	return page.evaluate(
		"""() => {
			const sidebar = frappe.app.sidebar;
			const labels = (sidebar.items || []).flatMap((item) => [item.item.label, ...((item.items || []).map((child) => child.item.label))]);
			const open = (sidebar.items || []).filter((item) => item.item.type === "Section Break" && !item.collapsed).map((item) => item.item.label);
			return { module: sidebar.current_module, labels, open };
		}"""
	)


def alert_visible(page) -> bool:
	"""The alert sits in the shadow root of its Custom HTML Block: search each shadow root."""
	return page.evaluate(
		"""() => {
			const roots = [document, ...[...document.querySelectorAll('*')].filter((el) => el.shadowRoot).map((el) => el.shadowRoot)];
			return roots.some((root) => [...root.querySelectorAll('[data-qbo-setup-alert]')].some((node) => node.style.display !== 'none' && node.getClientRects().length > 0));
		}"""
	)


def main() -> int:
	connection = sys.argv[1] if len(sys.argv) > 1 else "QBC-0007"
	OUT.mkdir(parents=True, exist_ok=True)
	before = bench("frappe.db.get_value", "QuickBooks Connection", connection, "setup_complete")
	errors, checks = [], []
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
				page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)

			# The workspace while no connection has a finished setup: the alert shows.
			# The site must have no finished setup for this part; the check does not change other rows.
			assert bench("frappe.db.exists", "QuickBooks Connection", {"setup_complete": 1}) in (
				"",
				"null",
				"None",
			), "a connection has a finished setup; the alert cannot show"
			page.goto(f"{BASE}/desk/quickbooks")
			page.wait_for_function(
				"() => frappe.app.sidebar && frappe.app.sidebar.current_module === 'QuickBooks'",
				timeout=60000,
			)
			page.wait_for_timeout(2500)
			state = sidebar_state(page)
			expected = [
				"Home",
				"Setup",
				"QuickBooks Setup",
				"Sync",
				"QuickBooks Sync",
				"Review",
				"Reports",
				"Reconciliation",
				"Other",
				"QuickBooks API Logs",
				"QuickBooks Settings",
				"Field Maps",
			]
			assert state["labels"] == expected, state["labels"]
			assert "Other" not in state["open"], state
			cards = page.evaluate(
				"""() => [...document.querySelectorAll('*')].filter((el) => el.shadowRoot).reduce((n, el) => n + el.shadowRoot.querySelectorAll('.qbo-card').length, 0)"""
			)
			assert cards == 3, f"the workspace has {cards} boxed cards, not 3"
			links = page.evaluate(
				"""() => [...document.querySelectorAll('*')].filter((el) => el.shadowRoot).reduce((n, el) => n + el.shadowRoot.querySelectorAll('a.qbo-link').length, 0)"""
			)
			# A QuickBooks Manager can read each linked doctype, so the script removes no link.
			assert links == 6, f"the cards have {links} links, not 6"
			alert_shown = alert_visible(page)
			assert alert_shown, "the setup alert does not show"
			shot("workspace-with-alert", 1000)
			checks.append(
				("sidebar", "the sidebar has the groups and links of W9, in order; Other is closed")
			)
			checks.append(("alert", f"the setup alert shows while no setup is complete: {alert_shown}"))

			# The real path: the user clicks "Other" open, opens the API logs and one log, then goes to the
			# sync page. The group closes again (round 1 of phase 13: no localStorage is cleared).
			page.locator(".sidebar-item-label", has_text="Other").first.click()
			page.locator("a.item-anchor", has_text="QuickBooks API Logs").first.click()
			page.wait_for_timeout(2500)
			assert "Other" in sidebar_state(page)["open"], "Other is not open on the API log page"
			shot("sidebar-other-open")
			log = page.evaluate(
				"() => frappe.db.get_list('QuickBooks API Log', {limit: 1}).then((r) => r[0] && r[0].name)"
			)
			assert log, "the site has no QuickBooks API log, so the check cannot visit one"
			if log:
				page.goto(f"{BASE}/desk/quickbooks/quickbooks-api-log/{log}")
				page.wait_for_timeout(2500)
				assert "Other" in sidebar_state(page)["open"], "Other is not open on one API log"
				# The same document with no shell name in the address.
				page.goto(f"{BASE}/desk/quickbooks-api-log/{log}")
				page.wait_for_timeout(2500)
				assert "Other" in sidebar_state(page)["open"], "Other is not open with no shell in the URL"
			page.locator("a.item-anchor", has_text="QuickBooks Sync").first.click()
			page.wait_for_selector(".qbs-sync", timeout=60000)
			page.wait_for_timeout(1500)
			assert "Other" not in sidebar_state(page)["open"], "Other stays open after the API log pages"
			shot("sidebar-other-closed-again")
			# A reload outside Other, after the click that opened it: Other is closed.
			page.goto(f"{BASE}/desk/quickbooks")
			page.wait_for_function(
				"() => frappe.app.sidebar && frappe.app.sidebar.current_module === 'QuickBooks'",
				timeout=60000,
			)
			page.wait_for_timeout(2500)
			assert "Other" not in sidebar_state(page)["open"], (
				"Other is open after a reload outside its pages"
			)
			checks.append(
				(
					"other",
					"after a click on Other, a log list, and one log (with and without the shell), Other closes on the sync page and after a reload",
				)
			)

			# A group that the user closes by a click: a visit by address opens it, and it closes again.
			page.locator(".sidebar-item-label", has_text="Other").first.click()
			page.wait_for_timeout(500)
			page.locator(".sidebar-item-label", has_text="Other").first.click()
			page.wait_for_timeout(500)
			assert "Other" not in sidebar_state(page)["open"], "Other is not closed after the closing click"
			page.goto(f"{BASE}/desk/quickbooks/quickbooks-api-log/{log}")
			page.wait_for_timeout(2500)
			page.locator("a.item-anchor", has_text="QuickBooks Sync").first.click()
			page.wait_for_selector(".qbs-sync", timeout=60000)
			page.wait_for_timeout(1500)
			assert "Other" not in sidebar_state(page)["open"], (
				"Other stays open after a closing click and a visit"
			)
			checks.append(
				("closed by a click", "a group closed by a click, then opened by an address, closes again")
			)

			# The collapsed rail opens each group to show its icons; a route change keeps them open there,
			# and the group closes again when the rail expands (round 4 of phase 13).
			page.evaluate("() => frappe.app.sidebar.close()")
			page.wait_for_timeout(800)
			rail = page.evaluate("() => frappe.app.sidebar.sidebar_expanded")
			in_rail = sidebar_state(page)["open"]
			# A route change inside the page, in the rail: the script leaves the groups as the desk set them.
			assert not rail, "the rail did not collapse"
			# Another route: the page is on the sync page already (round 5 of phase 13).
			page.evaluate("() => frappe.set_route('quickbooks-review')")
			page.wait_for_function("() => frappe.get_route()[0] === 'quickbooks-review'", timeout=60000)
			page.wait_for_timeout(1500)
			assert sidebar_state(page)["open"] == in_rail, (in_rail, sidebar_state(page)["open"])
			page.evaluate("() => frappe.app.sidebar.open()")
			page.wait_for_timeout(1500)
			assert "Other" not in sidebar_state(page)["open"], "Other is open after the rail expands"
			shot("sidebar-rail-expanded-again")
			checks.append(
				(
					"rail",
					f"a route change in the collapsed rail leaves the groups as the desk set them (collapsed: {not rail}); Other closes when it expands",
				)
			)

			# Each link of the sidebar opens its screen: the check waits for the route of the screen. It
			# starts from a fresh load, with the groups of the record.
			page.goto(f"{BASE}/desk/quickbooks")
			page.wait_for_function(
				"() => frappe.app.sidebar && frappe.app.sidebar.sidebar_expanded", timeout=60000
			)
			page.wait_for_timeout(1500)
			for label, route in LINKS:
				if label in ("QuickBooks API Logs", "QuickBooks Settings", "Field Maps"):
					page.evaluate(
						"() => { const s = frappe.app.sidebar.items.find((i) => i.item.label === 'Other'); if (s && s.collapsed) s.open(); }"
					)
				page.locator("a.item-anchor", has_text=label).first.click()
				page.wait_for_function(
					f"() => JSON.stringify(frappe.get_route().slice(0, {len(route)})) === JSON.stringify({json.dumps(route)})",
					timeout=60000,
				)
				shot(f"link-{label.lower().replace(' ', '-')}", 1500)
				if label == "Review":
					# The error, loading, and empty states of the Review page, drawn by its own code.
					review = "document.querySelector('#page-quickbooks-review').qbs_review"
					page.evaluate(f"() => {review}.show_error()")
					shot("review-error", 500)
					page.evaluate(
						f"() => {review}.$list.html(frappe.ui.skeleton({{width: '100%', height: '200px'}}))"
					)
					shot("review-loading", 300)
					page.evaluate(
						f"() => {review}.render_rows({{rows: [], counts: {{All: 0}}, total: 0, can_act: true}})"
					)
					shot("review-empty", 500)
			checks.append(("links", f"each of the {len(LINKS)} links opens its screen"))

			# The workspace once a connection has a finished setup: no alert.
			bench("frappe.db.set_value", "QuickBooks Connection", connection, "setup_complete", 1)
			page.goto(f"{BASE}/desk/quickbooks")
			page.wait_for_function(
				"() => frappe.app.sidebar && frappe.app.sidebar.current_module === 'QuickBooks'",
				timeout=60000,
			)
			page.wait_for_timeout(3000)
			assert not alert_visible(page), "the setup alert shows after a setup is complete"
			shot("workspace-without-alert", 500)
			checks.append(("no alert", "the workspace has no setup alert once a setup is complete"))
			browser.close()
	finally:
		# A missing connection prints nothing or "null": put back 0 then (round 1 of phase 13).
		old = int(before) if str(before).isdigit() else 0
		bench("frappe.db.set_value", "QuickBooks Connection", connection, "setup_complete", old)
		checks.append(("restore", f"setup_complete of {connection} put back to {before}"))
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
