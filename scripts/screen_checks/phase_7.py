#!/usr/bin/env python3
"""Phase 7 screen check: two-way sync on the connection form, the submit and the cancel of a Sales
Invoice with the push to the sandbox, the form badge, and the outbound rows of the Sync Monitor.

Usage (from the bench folder):
  QMS_SCREEN_PASSWORD=... ./env/bin/python apps/quickbooks_migrate_sync/scripts/screen_checks/phase_7.py <connection>

The push runs for real against the US sandbox, so a worker must run. The invoice has the number of
its ERPNext name and the marker "QMS-TEST-SCREEN" in its remarks; the cancel voids it in QuickBooks.
At the end the connection goes back to its earlier mode, so no later change goes to QuickBooks.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QMS_SCREEN_BASE", "http://quickbooks.localhost:8012")
OUT = Path(__file__).resolve().parents[2] / "docs" / "phase-reports" / "screens" / "phase-7"


def call(page, method: str, args: dict):
	return page.evaluate(f"() => frappe.xcall('{method}', {json.dumps(args)})")


def mapped(page, connection: str, entity: str, qbo_id: str) -> str:
	return call(
		page,
		"frappe.client.get_value",
		{
			"doctype": "QuickBooks Record Map",
			"fieldname": "document_name",
			"filters": {"connection": connection, "qbo_entity": entity, "qbo_id": qbo_id},
		},
	)["document_name"]


def wait_status(page, doctype: str, name: str, wanted: str) -> str:
	status = None
	for _ in range(90):
		status = call(
			page,
			"frappe.client.get_value",
			{"doctype": doctype, "fieldname": "qbo_sync_status", "filters": {"name": name}},
		)["qbo_sync_status"]
		if status == wanted:
			return status
		page.wait_for_timeout(2000)
	raise AssertionError(f"{doctype} {name} stayed {status}, not {wanted}")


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
		earlier = page.evaluate("() => cur_frm.doc.mode")
		try:
			page.evaluate("() => cur_frm.set_value('mode', 'Two-way Sync').then(() => cur_frm.save())")
			page.wait_for_function(
				"() => cur_frm.doc.two_way_enabled_on && !cur_frm.is_dirty()", timeout=30000
			)
			shot("01-connection-two-way", 1500)
			checks.append(("mode", "the connection saves Two-way Sync and shows the time it was enabled"))
			run_invoice(page, connection, shot, checks)
		except Exception:
			# The screen at the failure, outside the report folder.
			page.screenshot(
				path=os.environ.get("QMS_SCREEN_FAILURE", "/tmp/qms-phase-7-failure.png"), full_page=True
			)
			raise
		finally:
			# Each cleanup step runs, also when an earlier one fails: the mode first.
			for step in (restore_mode, remove_drafts):
				try:
					step(page, connection, earlier)
				except Exception as e:
					errors.append(f"cleanup {step.__name__}: {e}")
		browser.close()
	errors = [e for e in errors if "favicon" not in e and "ERR_ABORTED" not in e]
	print(json.dumps({"checks": checks, "console_errors": errors}, indent=1))
	return 1 if errors else 0


def restore_mode(page, connection: str, earlier: str) -> None:
	"""The connection goes back to its earlier mode, so no later change goes to QuickBooks."""
	page.goto(f"{BASE}/desk/quickbooks-connection/{connection}")
	page.wait_for_selector(".form-layout", timeout=60000)
	page.evaluate(f"() => cur_frm.set_value('mode', '{earlier}').then(() => cur_frm.save())")
	page.wait_for_function(f"() => cur_frm.doc.mode === '{earlier}' && !cur_frm.is_dirty()", timeout=30000)


def remove_drafts(page, connection: str, earlier: str) -> None:
	"""A test draft that did not reach the submit is removed."""
	drafts = call(
		page,
		"frappe.client.get_list",
		{
			"doctype": "Sales Invoice",
			"filters": {"remarks": "QMS-TEST-SCREEN", "docstatus": 0},
			"fields": ["name"],
		},
	)
	for draft in drafts:
		call(page, "frappe.client.delete", {"doctype": "Sales Invoice", "name": draft["name"]})


def run_invoice(page, connection: str, shot, checks) -> None:
	company = call(
		page,
		"frappe.client.get_value",
		{"doctype": "QuickBooks Connection", "fieldname": "company", "filters": {"name": connection}},
	)["company"]
	template = call(
		page,
		"frappe.client.get_value",
		{
			"doctype": "QuickBooks Tax Map",
			"fieldname": "sales_template",
			"filters": {"connection": connection, "qbo_tax_code_id": "2"},
		},
	)["sales_template"]
	draft = call(
		page,
		"frappe.client.insert",
		{
			"doc": {
				"doctype": "Sales Invoice",
				"company": company,
				"customer": mapped(page, connection, "Customer", "3"),
				"remarks": "QMS-TEST-SCREEN",
				"currency": "USD",
				"conversion_rate": 1,
				"selling_price_list": "Standard Selling",
				"price_list_currency": "USD",
				"plc_conversion_rate": 1,
				"taxes_and_charges": template,
				"items": [{"item_code": mapped(page, connection, "Item", "2"), "qty": 2, "rate": 50}],
			}
		},
	)
	name = draft["name"]
	page.goto(f"{BASE}/desk/sales-invoice/{name}")
	page.wait_for_selector(".form-layout", timeout=60000)
	page.evaluate("() => { cur_frm.savesubmit(); }")
	page.get_by_role("button", name="Yes").click(timeout=20000)
	page.wait_for_function("() => cur_frm.doc.docstatus === 1", timeout=60000)
	wait_status(page, "Sales Invoice", name, "Synced")
	page.reload()
	page.wait_for_selector(".qbs-sync-badge", timeout=60000)
	page.hover(".qbs-sync-badge .indicator-pill, .qbs-sync-badge > *")
	shot("02-invoice-synced-badge", 1500)
	checks.append(("submit", "the submitted invoice went to QuickBooks and the badge shows Synced"))

	page.goto(f"{BASE}/desk/quickbooks-sync-monitor?connection={connection}")
	page.wait_for_selector(".qbs-monitor-table .dt-row", timeout=60000)
	page.evaluate(
		"() => frappe.pages['quickbooks-sync-monitor'].qbs_monitor.fields.origin.set_value('ERPNext')"
	)
	page.wait_for_selector(".qbs-monitor-table .dt-row", timeout=60000)
	shot("03-sync-monitor-outbound", 2500)
	checks.append(("monitor", "the Sync Monitor lists the outbound row with its status"))

	page.goto(f"{BASE}/desk/sales-invoice/{name}")
	page.wait_for_selector(".form-layout", timeout=60000)
	page.evaluate("() => { cur_frm.savecancel(); }")
	page.get_by_role("button", name="Yes").click(timeout=20000)
	page.wait_for_function("() => cur_frm.doc.docstatus === 2", timeout=60000)
	wait_status(page, "Sales Invoice", name, "Excluded")
	page.reload()
	page.wait_for_selector(".qbs-sync-badge", timeout=60000)
	page.hover(".qbs-sync-badge .indicator-pill, .qbs-sync-badge > *")
	shot("04-invoice-cancelled-void", 1500)
	checks.append(
		("cancel", "the cancel voided the QuickBooks invoice; the badge shows Excluded with the reason")
	)

	page.goto(f"{BASE}/desk/quickbooks-review?connection={connection}")
	page.wait_for_selector(".qbs-review-tabs", timeout=60000)
	shot("05-review-page", 2500)
	checks.append(("review", "the Review page loads with its changed action column"))


if __name__ == "__main__":
	sys.exit(main())
