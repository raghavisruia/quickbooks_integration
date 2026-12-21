"""The payable account of a tax agency, read from the QuickBooks ledger (OI-18, 20 Dec 2026).

QuickBooks names the payable account of an agency "<agency> Payable" when it makes the agency. A
later rename of the agency keeps the old account name, so the match by name fails. QuickBooks still
posts the tax of the agency to that account. So for an agency with no match by name, ERPNext reads
the ledger of each payable account that no agency claims by name, takes a few sales documents from
it, and reads the tax lines of those documents: a rate of the agency on a document of that account
names the account. The rule reads no account name and no client data; it reads what QuickBooks
posted. With no answer, the tax step asks the user (never a separate account for the rate).
"""

import frappe
from frappe.utils import add_years, nowdate

from quickbooks_integration.api.query import query_where

PAYABLE_SUB_TYPES = ("GlobalTaxPayable", "SalesTaxPayable")
# The sales documents of the ledger that carry tax lines, as the report names them and as the API
# names their entity.
SALES_TYPES = {"Invoice": "Invoice", "Sales Receipt": "SalesReceipt", "Credit Memo": "CreditMemo"}
# A few documents of each account are enough: each one names every rate on it.
DOCUMENTS_PER_ACCOUNT = 5
MAX_ACCOUNTS = 12


def payable_accounts(data: dict) -> list[dict]:
	return [a for a in data.get("Account", []) if a.get("AccountSubType") in PAYABLE_SUB_TYPES]


def named_accounts(data: dict) -> dict:
	"""Agency id to the id of its payable account named "<agency> Payable"."""
	by_name = {a.get("Name"): a["Id"] for a in payable_accounts(data)}
	return {
		agency["Id"]: by_name[f"{agency.get('DisplayName')} Payable"]
		for agency in data.get("TaxAgency", [])
		if f"{agency.get('DisplayName')} Payable" in by_name
	}


def unmatched_rates(data: dict) -> set:
	named = named_accounts(data)
	return {
		rate["Id"]
		for rate in data.get("TaxRate", [])
		if (rate.get("AgencyRef") or {}).get("value") not in named
	}


def ledger_rate_accounts(client, data: dict) -> dict:
	"""QuickBooks rate id to the id of the payable account that its tax posts to, for the rates whose
	agency has no account by name. Empty when nothing needs the ledger."""
	accounts = payable_accounts(data)
	open_rates = unmatched_rates(data)
	if len(accounts) < 2 or not open_rates:
		return {}
	claimed = set(named_accounts(data).values())
	found = {}
	try:
		for account in [a for a in accounts if a["Id"] not in claimed][:MAX_ACCOUNTS]:
			for rate_id in rates_on_documents(client, documents_of(client, account["Id"])):
				if rate_id in open_rates:
					found.setdefault(rate_id, account["Id"])
	except Exception:
		# The lookup is a help: without it the user picks the account on the tax step.
		frappe.log_error(title="QuickBooks: tax agency accounts from the ledger")
		return found
	return found


def documents_of(client, account_id: str) -> dict:
	"""Entity to the ids of a few sales documents that posted to the account in the last two years."""
	report = client.report(
		"GeneralLedger",
		{
			"account": account_id,
			"start_date": add_years(nowdate(), -2),
			"end_date": nowdate(),
			"columns": "txn_type",
		},
	)
	docs: dict[str, list[str]] = {}

	def walk(rows):
		for row in rows or []:
			for col in row.get("ColData") or []:
				entity = SALES_TYPES.get(col.get("value"))
				if entity and col.get("id") and len(docs.setdefault(entity, [])) < DOCUMENTS_PER_ACCOUNT:
					docs[entity].append(col["id"])
			walk((row.get("Rows") or {}).get("Row"))

	walk((report.get("Rows") or {}).get("Row"))
	return docs


def rates_on_documents(client, docs: dict) -> set:
	rates = set()
	for entity, ids in docs.items():
		ids = [str(i) for i in ids if str(i).isdigit()]
		if not ids:
			continue
		where = "Id in ({})".format(", ".join(f"'{i}'" for i in ids))
		for doc in query_where(client, entity, where):
			for line in (doc.get("TxnTaxDetail") or {}).get("TaxLine") or []:
				ref = (line.get("TaxLineDetail") or {}).get("TaxRateRef") or {}
				if ref.get("value"):
					rates.add(ref["value"])
	return rates
