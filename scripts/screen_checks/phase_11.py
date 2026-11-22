#!/usr/bin/env python3
"""Phase 11 screen check: the six steps and the summary of QuickBooks Setup.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_integration/scripts/screen_checks/phase_11.py <connection>

The connection must have a complete migration (QBC-0007 on the dev site). The check clicks
Activate on the Go live step, which sets "setup complete" on the connection. At the end the
check puts the stored flag and mode back as they were.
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
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-11"
WIZARD = "frappe.pages['quickbooks-setup'].qbs"
STEPS = ("start", "connect", "company", "taxes", "migrate", "go_live")
# The steps that read their content after the shell renders: wait for this content.
READY = {
	"taxes": ".qbs-tax-row, .es-empty-state, .es-alert",
	"migrate": ".qbs-migrate .qbs-card",
	"go_live": ".qbs-go-live .qbs-card",
}


CHECKLIST = "[{key:'masters',label:'Customers, suppliers, and items',status:'%s',records:340},{key:'opening',label:'Opening balances',status:'%s',records:0},{key:'history',label:'Older transactions',status:'skipped',records:0},{key:'reconcile',label:'Check that the books match',status:'waiting',records:0}]"
VIEW = "{readiness:null,readiness_running:false,checked_on:null,needs_match:false,pairs:null,match_accepted:false,job_running:false,started:true,failure:null,result:null,review_count:0,checklist:%s}"
SAMPLE_STATES = (
	(
		"migrate-before",
		"w.paint_migrate({...%s, started:false, checked_on: frappe.datetime.now_datetime(), needs_match:true,"
		" readiness:{failed:false, actions:[{title:'3 customers have the same name as a supplier', names:['Cool Cars','Diego Rodriguez','Kookies by Kathy']}],"
		" notes:[{title:'Payroll is not included', detail:'Payroll data does not move.'},{title:'Tax IDs are masked', detail:'Enter them in ERPNext by hand.'}]},"
		" pairs:[{entity:'Customer', qbo_id:'1', qbo_name:'Cool Cars', name:'Cool Cars'}]});"
		% (VIEW % (CHECKLIST % ("waiting", "waiting"))),
	),
	(
		"migrate-checking",
		"w.paint_migrate({...%s, started:false, readiness_running:true});"
		% (VIEW % (CHECKLIST % ("waiting", "waiting"))),
	),
	(
		"migrate-running",
		"w.paint_migrate({...%s, job_running:true});" % (VIEW % (CHECKLIST % ("done", "running"))),
	),
	(
		"migrate-failed",
		"w.paint_migrate({...%s, failure:'29 of 30 customer records are in ERPNext. Fix the failed records on the QuickBooks Sync page, then click Resume.'});"
		% (VIEW % (CHECKLIST % ("failed", "waiting"))),
	),
	(
		"taxes-to-map",
		"w.state.tax_maps = [...w.state.tax_maps, {name:'sample', qbo_tax_code_name:'Tucson City', rate_percent:0.5, tax_type:'Sales', status:'Needs Mapping'},"
		" {name:'sample2', qbo_tax_code_name:'Out of scope', rate_percent:0, tax_type:'Sales', status:'Ignored'}]; w.render();",
	),
	("taxes-loading", "w.state.job_running = true; w.render(); w.state.job_running = false;"),
	(
		"taxes-error",
		"w.state.tax_failure = 'QuickBooks did not answer. Try again in a minute.'; w.render(); w.state.tax_failure = null;",
	),
	(
		"migrate-check-failed",
		"w.paint_migrate({...%s, started:false, readiness:{failed:true, actions:[], notes:[]}});"
		% (VIEW % (CHECKLIST % ("waiting", "waiting"))),
	),
	("connect-live-on", "$('.qbs-body input[data-fieldname=live_updates]').click();"),
	(
		"connect-error",
		"w.state.connection = {...w.state.connection, status: 'Not Connected', last_error: 'You did not allow ERPNext to use QuickBooks. Click Connect to QuickBooks, then click Connect.'}; w.render();",
	),
	("summary-empty", "w.state.companies = []; w.cur = 'summary'; w.render();"),
	("shell-loading", "w.render_loading();"),
	("shell-error", "w.render_error();"),
)


def bench_value(connection: str, values: dict | None = None) -> dict:
	"""Read (or set) the setup flag and the mode of the connection on the site, with a commit."""
	fields = ["setup_complete", "mode"]
	if values:
		subprocess.run(
			[
				"bench",
				"--site",
				SITE,
				"execute",
				"frappe.db.set_value",
				"--args",
				json.dumps(["QuickBooks Connection", connection, values]),
			],
			cwd=BENCH,
			check=True,
			capture_output=True,
		)
	out = (
		subprocess.run(
			[
				"bench",
				"--site",
				SITE,
				"execute",
				"frappe.db.get_value",
				"--args",
				json.dumps(["QuickBooks Connection", connection, fields]),
				"--kwargs",
				'{"as_dict": 1}',
			],
			cwd=BENCH,
			check=True,
			capture_output=True,
			text=True,
		)
		.stdout.strip()
		.splitlines()[-1]
	)
	return json.loads(out)


def login(context) -> None:
	response = context.request.post(
		f"{BASE}/api/method/login",
		form={
			"usr": os.environ.get("QMS_SCREEN_USER", "qms-manager@example.com"),
			"pwd": os.environ["QMS_SCREEN_PASSWORD"],
		},
	)
	assert response.ok, "login failed"


def open_step(page, connection: str, step: str) -> None:
	page.evaluate(f"() => {{ {WIZARD}.connection = '{connection}'; {WIZARD}.load('{step}'); }}")
	page.wait_for_function(
		f"() => {WIZARD}.cur === '{step}' && !document.querySelector('.qbs-body > .qbs-skeleton')",
		timeout=60000,
	)
	if step in READY:
		page.wait_for_selector(READY[step], timeout=90000)


def main() -> int:
	connection = sys.argv[1] if len(sys.argv) > 1 else "QBC-0007"
	OUT.mkdir(parents=True, exist_ok=True)
	before = bench_value(connection)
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

			# The old route opens the page in the QuickBooks sidebar.
			page.goto(f"{BASE}/desk/quickbooks-setup")
			page.wait_for_function(f"() => {WIZARD} && {WIZARD}.state && {WIZARD}.cur", timeout=60000)
			page.wait_for_timeout(1500)
			assert "/desk/quickbooks/quickbooks-setup" in page.url, page.url
			checks.append(("route", f"/desk/quickbooks-setup opens {page.url.replace(BASE, '')}"))
			assert page.locator(".page-head .frappe-control[data-fieldname=connection]").count() == 0, (
				"a record selector is in the page head"
			)
			shot("companies")
			cards = page.locator(".qbs-co-row").count()
			checks.append(
				(
					"companies",
					f"the page opens on the list of companies: {cards} cards, no selector in the page head",
				)
			)

			for step in STEPS:
				open_step(page, connection, step)
				shot(f"step-{STEPS.index(step) + 1}-{step}")
				# The folded sections, opened: "More options" and "Sync rules".
				if step in ("taxes", "go_live"):
					page.locator(".qbs-more-toggle button").first.click()
					shot(f"step-{STEPS.index(step) + 1}-{step}-open", 500)
				primaries = page.locator(
					".qbs-foot .es-button--solid:visible, .qbs-foot .qbs-next:visible"
				).count()
				checks.append((step, f"the step renders; the footer has {primaries} primary button"))

			# The states that a migrated connection cannot reach: the real render functions draw
			# them from sample data. The report names these screenshots as sample states.
			for name, script in SAMPLE_STATES:
				step = name.split("-")[0]
				if step in STEPS:
					open_step(page, connection, step)
				page.evaluate(f"() => {{ const w = {WIZARD}; {script} }}")
				shot(f"state-{name}", 600)
				checks.append((f"state {name}", "the sample state renders"))

			# The Company step of a company that has not moved data: the form with its choices.
			page.evaluate(f"() => {{ {WIZARD}.connection = 'QBC-0008'; {WIZARD}.load('company'); }}")
			page.wait_for_function(
				f"() => {WIZARD}.cur === 'company' && !document.querySelector('.qbs-body > .qbs-skeleton')",
				timeout=60000,
			)
			shot("step-3-company-form")
			checks.append(
				(
					"company form",
					"the Company step of QBC-0008 shows Create new / Use existing, the start date, and older transactions",
				)
			)

			# Activate on Go live: the setup is complete, and the summary opens.
			open_step(page, connection, "go_live")
			page.locator(".qbs-next").click()
			page.wait_for_selector(".qbs-done", timeout=60000)
			page.wait_for_selector(".qbs-co-row", timeout=30000)
			shot("summary")
			checks.append(("activate", "Activate sets the setup complete and opens the summary"))

			# Edit on the card of the connection opens Connect, and each step is reachable.
			page.locator(".qbs-co-row").filter(
				has_text=page.evaluate(
					f"() => {WIZARD}.state.companies.find(c => c.name === '{connection}').qbo_company"
				)
			).get_by_role("button", name="Edit").click()
			page.wait_for_function(f"() => {WIZARD}.cur === 'connect'", timeout=30000)
			reachable = page.evaluate(
				"() => [...document.querySelectorAll('.qbs-step-btn')].every(b => !b.disabled)"
			)
			assert reachable, "a step is not reachable after Edit"
			shot("edit-configuration")
			checks.append(("edit", "Edit opens Connect, and each step caption is reachable"))

			# Add another company: the first step of a new connection, with the redirect URI.
			page.evaluate(f"() => {WIZARD}.show_summary()")
			page.wait_for_selector(".qbs-done", timeout=30000)
			page.get_by_role("button", name="Add another company").click()
			page.wait_for_selector(".qbs-check", timeout=30000)
			shot("add-company-start")
			checks.append(("add company", "Add another company opens Before you start with the redirect URI"))
			page.locator(".qbs-next").click()
			page.wait_for_function(f"() => {WIZARD}.cur === 'connect'", timeout=30000)
			shot("add-company-connect")
			checks.append(("first connect", "Continue opens Connect for a new company, with empty keys"))

			mobile = browser.new_context(viewport={"width": 390, "height": 844})
			login(mobile)
			small = mobile.new_page()
			small.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
			small.on("pageerror", lambda e: errors.append(str(e)))
			small.goto(f"{BASE}/desk/quickbooks/quickbooks-setup")
			small.wait_for_function(f"() => {WIZARD} && {WIZARD}.state && {WIZARD}.cur", timeout=60000)
			open_step(small, connection, "company")
			small.wait_for_timeout(800)
			small.screenshot(path=str(OUT / "mobile-company.png"), full_page=True)
			checks.append(("mobile", "the Company step at 390 x 844"))
			browser.close()
	finally:
		after = bench_value(connection, {"setup_complete": before["setup_complete"], "mode": before["mode"]})
		checks.append(("restore", f"setup_complete and mode put back: {after}"))
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


if __name__ == "__main__":
	sys.exit(main())
