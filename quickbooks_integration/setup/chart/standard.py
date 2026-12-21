"""The standard accounts that ERPNext made with a new company and that nothing uses (design of 20 Dec
2026, OI-19)."""

import frappe

# Account types that ERPNext needs even with no entries (Round Off, Stock Adjustment, ...).
KEEP_TYPES = (
	"Round Off",
	"Round Off for Opening",
	"Stock Adjustment",
	"Temporary",
	"Stock Received But Not Billed",
	"Asset Received But Not Billed",
	"Expenses Included In Valuation",
	"Expenses Included In Asset Valuation",
	"Capital Work in Progress",
	"Depreciation",
	"Accumulated Depreciation",
	"Receivable",
	"Payable",
	"Stock",
	"Cost of Goods Sold",
)


def unused_standard(connection, records: list[dict]) -> list[str]:
	"""Ledger accounts of a new company that ERPNext made, that nothing uses, and that no QuickBooks
	account takes over by its name. A company that the user chose (an existing company) is left as it is."""
	if connection.get("company_path") == "Existing Company":
		return []
	company = frappe.get_doc("Company", connection.company)
	defaults = {v for k, v in company.as_dict().items() if k.startswith("default_") or k.endswith("_account")}
	mapped = set(
		frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": connection.name, "qbo_entity": "Account"},
			pluck="document_name",
		)
	)
	qbo_names = {(r.get("Name") or "").lower() for r in records}
	used = set(
		frappe.get_all(
			"GL Entry",
			filters={"company": connection.company, "is_cancelled": 0},
			pluck="account",
			distinct=True,
		)
	)
	out = []
	for acc in frappe.get_all(
		"Account",
		filters={"company": connection.company, "is_group": 0, "disabled": 0},
		fields=["name", "account_name", "account_type"],
		order_by="lft asc",
	):
		if acc.name in mapped or acc.name in defaults or acc.name in used or acc.account_type in KEEP_TYPES:
			continue
		if (acc.account_name or "").lower() in qbo_names:
			continue
		out.append(acc.name)
	return out
