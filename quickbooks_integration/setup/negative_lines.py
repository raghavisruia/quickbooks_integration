"""Negative lines on invoices and bills, found before the move (open item OI-10).

QuickBooks lets a line take away from the total: a price cut, a credit, a discount on a bill.
ERPNext refuses a negative rate on an item row. The rule of the pattern "negative_amounts" makes
each such line a Deduct row on the account of the line. The readiness check counts these lines in
the sample of documents (setup/rate_precision.py reads it) and keeps a few as examples.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.setup.bad_debt import line_is_bad_debt

KEY = "negative_lines"
# The pattern of the Exceptions page (mappers/transactions/base.py NEGATIVE_PATTERN).
NEGATIVE_PATTERN = "negative_amounts"
# The documents whose negative lines become Deduct rows. A return keeps its lines.
ENTITIES = ("Invoice", "SalesReceipt", "Bill")
SALES = ("Invoice", "SalesReceipt")
DETAILS = ("SalesItemLineDetail", "ItemBasedExpenseLineDetail", "AccountBasedExpenseLineDetail")
EXAMPLES = 5


def lines_of(record: dict):
	"""The lines of a document, the lines of a bundle too."""
	lines = list(record.get("Line") or [])
	while lines:
		line = lines.pop(0)
		group = line.get("GroupLineDetail")
		if group:
			lines.extend(group.get("Line") or [])
		else:
			yield line


def line_account(line: dict, detail: dict, items: dict, sales: bool) -> str:
	"""The QuickBooks account of a line: its own, else the income or expense account of its item."""
	ref = detail.get("AccountRef") or detail.get("ItemAccountRef")
	if ref:
		return ref.get("name") or ""
	item = items.get((detail.get("ItemRef") or {}).get("value")) or {}
	ref = item.get("IncomeAccountRef" if sales else "ExpenseAccountRef") or {}
	return ref.get("name") or ""


def scan(documents: list[dict], items: list[dict], bad_ids: dict | None = None) -> dict:
	"""Pure: the negative lines of the sample, the stock lines that stay for review, and examples."""
	by_id = {i.get("Id"): i for i in items}
	found, stock = [], 0
	for record in documents:
		entity = record.get("_entity")
		if entity not in ENTITIES:
			continue
		for line in lines_of(record):
			kind = line.get("DetailType")
			amount = flt(line.get("Amount"), 2)
			if kind not in DETAILS or amount >= 0:
				continue
			if bad_ids and entity == "Invoice" and line_is_bad_debt(line, bad_ids):
				# A Bad Debt line has its own rule (setup/bad_debt.py).
				continue
			detail = line.get(kind) or {}
			item = by_id.get((detail.get("ItemRef") or {}).get("value")) or {}
			if item.get("TrackQtyOnHand") and (flt(detail.get("Qty")) < 0 or entity == "Bill"):
				stock += 1
				continue
			number = record.get("DocNumber") or record.get("Id")
			found.append(
				{
					"text": line.get("Description") or item.get("Name") or _("Line"),
					"amount": amount,
					"doc": f"{_(entity_label(entity))} {number}",
					"account": line_account(line, detail, by_id, entity in SALES),
				}
			)
	return {"count": len(found), "stock": stock, "examples": found[:EXAMPLES]}


def entity_label(entity: str) -> str:
	return {"Invoice": "Invoice", "SalesReceipt": "Sales Receipt", "Bill": "Bill"}[entity]


def readiness_item(found: dict | None) -> dict | None:
	"""The item of the report, or None when the sample has no negative line."""
	if not found or not (found["count"] or found["stock"]):
		return None
	return {
		"key": KEY,
		"severity": "action",
		"title": _("Negative lines on invoices and bills"),
		"detail": "",
		"count": found["count"],
		"stock": found["stock"],
		"examples": found["examples"],
		"names": [],
	}
