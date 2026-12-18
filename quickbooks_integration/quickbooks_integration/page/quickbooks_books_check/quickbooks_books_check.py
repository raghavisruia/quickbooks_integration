"""Whitelisted methods of the Books check page (design of 4 Dec 2026). It replaces the QuickBooks
Reconciliation report.

The page shows one stored run of the books check (reconcile/run.py). A run has six checks: R1 the
record counts, R2 the account balances, R3 the customer and supplier balances, R4 the stock, R5 the
opening account at zero, and R6 a second run that makes no documents. With older transactions, R2
to R4 run again as of today. The page has one tab for each group of checks, in plain words; the
stored run keeps its codes.

Reading needs read on the connection. "Check again" needs write: it queues the check as a job.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, getdate

from quickbooks_integration.engine.monitor_types import type_label

# The tabs of the page and the checks of each tab, in order.
TABS = (
	("records", "Masters & Transactions", ("R1",)),
	("balances", "Ledger Balances", ("R2",)),
	("stock", "Stock Balances", ("R4",)),
	("parties", "Receivables & Payables", ("R3",)),
	("other", "Other checks", ("R5", "R6")),
)
# The groups of the record counts, in the words of a bookkeeper. Another entity is a transaction.
SETUP_ENTITIES = (
	"Account",
	"CompanyCurrency",
	"Term",
	"Class",
	"Department",
	"CustomerType",
	"PaymentMethod",
	"TaxRate",
	"TaxCode",
	"TaxAgency",
)
PEOPLE_ENTITIES = ("Customer", "Vendor", "Employee", "Item")
ROOT_GROUPS = {
	"Asset": "Assets",
	"Liability": "Liabilities",
	"Equity": "Equity",
	"Income": "Income",
	"Expense": "Expenses",
}
RUNS = 20


def _read(connection: str):
	doc = frappe.get_doc("QuickBooks Connection", connection)
	doc.check_permission("read")
	return doc


@frappe.whitelist(methods=["GET", "POST"])
def get_books_check(connection: str | None = None, run: str | None = None) -> dict:
	"""The connections, the stored runs of one, and the tabs of the run that is open."""
	from quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor.quickbooks_sync_monitor import (
		resolve,
	)

	connections = frappe.get_list(
		"QuickBooks Connection", fields=["name", "qbo_company_name", "company"], order_by="creation asc"
	)
	connection = resolve(connection, None)
	if not connection:
		frappe.has_permission("QuickBooks Connection", "read", throw=True)
		return {"connection": None, "connections": []}
	doc = _read(connection)
	runs = run_list(connection)
	selected = next((r for r in runs if r["name"] == run), runs[0] if runs else None)
	base = {
		"connection": connection,
		"connections": connections,
		"runs": runs,
		"can_write": bool(doc.has_permission("write")),
		"migration_complete": bool(doc.migration_complete),
		"currency": frappe.get_cached_value("Company", doc.company, "default_currency")
		if doc.company
		else None,
	}
	if not selected:
		return {**base, "run": None}
	outcome = json.loads(frappe.db.get_value("QuickBooks Sync Run", selected["name"], "detail") or "{}")
	# The two days a balance is compared on, for the "As of" menu (owner design of 18 Dec 2026).
	dates = {
		"opening": str(doc.opening_date) if doc.opening_date else None,
		"today": str(getdate(selected["checked_on"])),
	}
	return {
		**base,
		"run": selected,
		"latest": selected is runs[0],
		"dates": dates,
		**view_of(connection, outcome),
	}


def run_list(connection: str) -> list[dict]:
	"""The newest stored runs, each with its time and its result."""
	rows = frappe.get_all(
		"QuickBooks Sync Run",
		filters={"connection": connection, "step": "reconcile", "status": "Completed"},
		fields=["name", "creation", "detail"],
		order_by="creation desc",
		limit=RUNS,
	)
	return [
		{
			"name": r.name,
			"checked_on": r.creation,
			"match": (json.loads(r.detail or "{}").get("result") or "").upper() == "PASS",
			"differs": differs_of(json.loads(r.detail or "{}")),
		}
		for r in rows
	]


def differs_of(outcome: dict) -> int:
	"""The rows that differ in one run, for the list of earlier checks."""
	return sum(1 for c in outcome.get("checks") or [] for r in c.get("rows") or [] if not r.get("ok"))


def view_of(connection: str, outcome: dict) -> dict:
	"""The tabs of one run: each with its groups of rows, as of the opening date and, where the run
	has it, as of today. The verdict counts every row that differs."""
	checks = {c["check"]: c for c in outcome.get("checks", [])}
	tabs = []
	for key, label, codes in TABS:
		views = {"opening": groups_of(connection, key, [checks[c] for c in codes if c in checks])}
		today = [checks[f"{c} today"] for c in codes if f"{c} today" in checks]
		if today:
			views["today"] = groups_of(connection, key, today)
		rows = [r for view in views.values() for g in view for r in g["rows"]]
		tabs.append(
			{
				"key": key,
				"label": _(label),
				"views": views,
				"total": len(rows),
				"differs": sum(1 for r in rows if not r["ok"]),
			}
		)
	tabs = [t for t in tabs if t["total"]]
	by_key = {t["key"]: t for t in tabs}
	return {
		"match": (outcome.get("result") or "").upper() == "PASS",
		"differs": sum(t["differs"] for t in tabs),
		"tabs": tabs,
		"stats": [
			{
				"label": _(label),
				"ok": by_key[key]["total"] - by_key[key]["differs"],
				"total": by_key[key]["total"],
			}
			for key, label in (("records", "Masters & Transactions"), ("balances", "Ledger Balances"))
			if key in by_key
		],
	}


def groups_of(connection: str, tab: str, checks: list[dict]) -> list[dict]:
	"""The rows of the checks of one tab, in their groups."""
	groups: dict[str, list] = {}
	for check in checks:
		for r in check.get("rows", []):
			group, row = row_of(connection, tab, check["check"], r)
			groups.setdefault(group, []).append(row)
	return [{"name": name, "rows": rows} for name, rows in groups.items()]


def row_of(connection: str, tab: str, code: str, r: dict) -> tuple[str, dict]:
	"""One row: its group, its name, the two values, the difference that is not explained, and a
	note with its action where the row differs or has an amount in review."""
	if tab == "records":
		entity = r.get("entity")
		group = (
			_("Setup")
			if entity in SETUP_ENTITIES
			else _("People & items")
			if entity in PEOPLE_ENTITIES
			else _("Transactions")
		)
		missing = r.get("missing") or []
		row = {
			"name": type_label(entity),
			"qbo": r.get("qbo") or 0,
			"erpnext": r.get("erpnext") or 0,
			"difference": (r.get("erpnext") or 0) - (r.get("qbo") or 0),
			"ok": bool(r.get("ok")),
			"empty": not r.get("qbo") and not r.get("erpnext"),
			"integer": True,
		}
		if not row["ok"]:
			count = (r.get("qbo") or 0) - (r.get("erpnext") or 0)
			row["note"] = (
				_("1 QuickBooks record is not in ERPNext. Open the review page to see why.")
				if count == 1
				else _("{0} QuickBooks records are not in ERPNext. Open the review page to see why.").format(
					count
				)
			)
			row["action"] = "review"
			row["missing"] = missing
		return group, row

	in_review = flt(r.get("in_review"))
	row = {
		"name": r.get("label") or "",
		"qbo": flt(r.get("qbo"), 2),
		"erpnext": flt(r.get("erpnext"), 2),
		# The difference that the review does not explain, as ERPNext less QuickBooks.
		"difference": -flt(r.get("difference"), 2),
		"in_review": in_review,
		"ok": bool(r.get("ok")),
		"integer": code.startswith("R6"),
	}
	if in_review:
		row["note"] = _("{0} of this amount is in review. Fixing the review items should clear it.").format(
			frappe.format(in_review, {"fieldtype": "Float", "precision": 2})
		)
		row["action"] = "review"
	elif not row["ok"]:
		row["note"] = _(
			"This value differs and nothing in review explains it. Check the account in both systems."
		)
	elif r.get("earlier_profit"):
		# QuickBooks closes each year into retained earnings; ERPNext does it with a Period Closing Voucher.
		row["note"] = _(
			"The ERPNext value includes {0} of profit from earlier fiscal years, which ERPNext keeps in the income and expense accounts until you close those years."
		).format(frappe.format(-flt(r["earlier_profit"]), {"fieldtype": "Float", "precision": 2}))
	if tab == "balances":
		root = frappe.get_cached_value("Account", r.get("account"), "root_type") if r.get("account") else None
		return _(ROOT_GROUPS.get(root, "Other accounts")), row
	if tab == "parties":
		return (_("Suppliers") if r.get("party_type") == "Supplier" else _("Customers")), row
	if tab == "stock":
		return _("Items"), row
	return (_("Opening account") if code.startswith("R5") else _("Second run")), row


@frappe.whitelist(methods=["POST"])
def check_again(connection: str) -> dict:
	"""Run the books check again, as a job. The page reads the runs again when it ends."""
	from quickbooks_integration.migrate.opening_jobs import queue_reconciliation

	doc = frappe.get_doc("QuickBooks Connection", connection)
	doc.check_permission("write")
	return queue_reconciliation(doc)
