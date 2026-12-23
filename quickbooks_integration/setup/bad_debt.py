"""Bad Debt lines on invoices (Step 5.9 of the plan, open item OI-10).

QuickBooks writes an unpaid part of an invoice off with a line on the invoice: an item or an account
line that posts to an account of the subtype BadDebts. ERPNext keeps a write-off as its own
document. With the rule of the pattern "bad_debt_lines", the invoice comes in at its sale amount,
and a Journal Entry against the invoice, on the invoice date, posts the line. The other fix makes
the line a Deduct row on the Bad Debt account, as OI-10 does for other negative lines.

A line is Bad Debt by its account only, never by the name of its item or its text. The readiness
check reads the accounts and keeps the ids of the Bad Debt accounts and of the items that post to
them in its report, so the move and the later sync do not read QuickBooks again.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt

KEY = "bad_debt_lines"
PATTERN = "bad_debt_lines"
SUB_TYPE = "BadDebts"
EXAMPLES = 5


# ------------------------------------------------------------ the check


def bad_ids(data: dict) -> dict:
	"""The Bad Debt accounts of QuickBooks, and the items whose income account is one of them."""
	accounts = {a["Id"] for a in data.get("Account", []) if a.get("AccountSubType") == SUB_TYPE}
	items = {
		i["Id"] for i in data.get("Item", []) if (i.get("IncomeAccountRef") or {}).get("value") in accounts
	}
	names = {
		a["Id"]: a.get("FullyQualifiedName") or a.get("Name") or ""
		for a in data.get("Account", [])
		if a["Id"] in accounts
	}
	return {"accounts": sorted(accounts), "items": sorted(items), "names": names}


def line_is_bad_debt(line: dict, ids: dict) -> bool:
	if line.get("DetailType") != "SalesItemLineDetail":
		return False
	detail = line.get("SalesItemLineDetail") or {}
	account = (detail.get("ItemAccountRef") or {}).get("value")
	if account:
		return account in ids.get("accounts", ())
	return (detail.get("ItemRef") or {}).get("value") in ids.get("items", ())


def scan(documents: list[dict], ids: dict) -> dict:
	"""Pure: the Bad Debt lines of the invoices in the sample, with a few examples."""
	found = []
	for record in documents:
		if record.get("_entity") != "Invoice":
			continue
		for line in record.get("Line") or []:
			if not line_is_bad_debt(line, ids):
				continue
			detail = line.get("SalesItemLineDetail") or {}
			account = (detail.get("ItemAccountRef") or {}).get("value")
			found.append(
				{
					"text": line.get("Description") or (detail.get("ItemRef") or {}).get("name") or _("Line"),
					"amount": flt(line.get("Amount"), 2),
					"doc": _("Invoice {0}").format(record.get("DocNumber") or record.get("Id")),
					"account": ids.get("names", {}).get(account)
					or next(iter(ids.get("names", {}).values()), ""),
				}
			)
	return {"count": len(found), "examples": found[:EXAMPLES]}


def readiness_item(data: dict, sample: list[dict] | None) -> dict | None:
	"""The item of the report: the ids that the mapper needs, and the lines of the sample. None when
	QuickBooks has no Bad Debt account."""
	ids = bad_ids(data)
	if not ids["accounts"]:
		return None
	found = scan(sample or [], ids)
	return {
		"key": KEY,
		"severity": "action",
		"title": _("Bad Debt lines on invoices"),
		"detail": "",
		"count": found["count"],
		"examples": found["examples"],
		"accounts": ids["accounts"],
		"items": ids["items"],
		"names": [],
	}


# ------------------------------------------------------------ the move


def ids_of(ctx) -> dict:
	"""The Bad Debt ids from the readiness report of the connection, read once for each run."""
	if "bad_debt_ids" not in ctx._cache:
		report = json.loads(ctx.connection.get("readiness_report") or "[]")
		found = next((i for i in report if i.get("key") == KEY), None) or {}
		ctx._cache["bad_debt_ids"] = {
			"accounts": found.get("accounts") or [],
			"items": found.get("items") or [],
		}
	return ctx._cache["bad_debt_ids"]


def rule_of(connection_name: str) -> str | None:
	if not frappe.db.table_exists("QuickBooks Pattern Rule"):
		return None
	return frappe.db.get_value(
		"QuickBooks Pattern Rule", {"connection": connection_name, "pattern": PATTERN}, "fix"
	)


def journal_entry(ctx, invoice, lines: list[dict]):
	"""The Journal Entry of the Bad Debt lines of one invoice, against it, on the invoice date. A
	negative line (the customer paid less) debits Bad Debts and credits the receivable; a positive
	line does the reverse. It is inbound: the app never sends it to QuickBooks."""
	from quickbooks_integration.engine.mapper import mark_inbound

	total = flt(sum(flt(line["amount"]) for line in lines), 2)
	receivable = {
		"account": invoice.debit_to,
		"party_type": "Customer",
		"party": invoice.customer,
		"reference_type": "Sales Invoice",
		"reference_name": invoice.name,
		"cost_center": lines[0]["cost_center"],
	}
	rows = []
	for line in lines:
		amount = flt(line["amount"], 2)
		rows.append(
			{
				"account": line["account"],
				"cost_center": line["cost_center"],
				"debit_in_account_currency": -amount if amount < 0 else 0,
				"credit_in_account_currency": amount if amount > 0 else 0,
			}
		)
	rows.append(
		{
			**receivable,
			"credit_in_account_currency": -total if total < 0 else 0,
			"debit_in_account_currency": total if total > 0 else 0,
		}
	)
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Journal Entry",
			"company": invoice.company,
			"posting_date": invoice.posting_date,
			"user_remark": _("QuickBooks Bad Debt line of invoice {0}").format(invoice.name),
			"accounts": rows,
		}
	)
	mark_inbound(je)
	je.insert()
	je.submit()
	return je
