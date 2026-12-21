"""QBO Account to ERPNext Account (SPEC 6.1, P3-S01).

The root type comes from Classification, the account type from AccountSubType and AccountType.
A QBO account with sub-accounts becomes a group account. An inactive account becomes disabled.

Where a top-level account goes: the applied review of the chart of accounts (setup/chart, design of
20 Dec 2026) places it by its QuickBooks type and detail type, and can leave it out, move its entries to
another account, or give it a number. Without an applied review, it goes under the company root
group of its root type, as before.
"""

import frappe
from frappe import _

from quickbooks_integration.engine.mapper import (
	EXCLUDED,
	Outcome,
	active,
	mark_inbound,
	ref_value,
	unheld,
	upsert,
)
from quickbooks_integration.mappers.masters.bank_account import ensure_bank_account

ROOT_TYPES = {
	"Asset": "Asset",
	"Liability": "Liability",
	"Equity": "Equity",
	"Revenue": "Income",
	"Expense": "Expense",
}
ACCOUNT_TYPES = {
	"Bank": "Bank",
	# ERPNext has no card type. Its bank tools (Bank Account, the Banking app) accept only "Bank",
	# and a Bank Account with "Is Credit Card" posts Credit Card Entries.
	"Credit Card": "Bank",
	"Accounts Receivable": "Receivable",
	"Accounts Payable": "Payable",
	"Fixed Asset": "Fixed Asset",
	"Cost of Goods Sold": "Cost of Goods Sold",
	"Equity": "Equity",
}
SUB_TYPES = {
	"Inventory": "Stock",
	"UndepositedFunds": "Cash",
	"CashOnHand": "Cash",
	"SalesTaxPayable": "Tax",
	"GlobalTaxPayable": "Tax",
	"GlobalTaxSuspense": "Tax",
	"AccumulatedDepreciation": "Accumulated Depreciation",
	# No "Depreciation" type: ERPNext allows a row on such an account only in a Depreciation
	# Entry, so the opening entry and a QBO journal could not post (CA, phase 8).
	"RetainedEarnings": "Equity",
}
# QBO makes this account when a company starts to receive stock on item receipts. An item receipt
# credits it and the bill debits it, as ERPNext does on Stock Received But Not Billed.
ITEM_RECEIPT_ACCOUNT = "Inventory Offset"
NOT_BILLED = "Stock Received But Not Billed"
# The company defaults that phase 4 and 5 post to, from the mapped QBO accounts (path 1).
COMPANY_DEFAULTS = {
	"Receivable": "default_receivable_account",
	"Payable": "default_payable_account",
	# The Stock Reconciliation posts to the company stock account (phase 4, check R2).
	"Stock": "default_inventory_account",
	NOT_BILLED: "stock_received_but_not_billed",
}


def sort_records(records: list[dict]) -> list[dict]:
	"""Parents first: an account needs its parent group before it."""
	return sorted(
		records, key=lambda r: (int(r.get("SubAccount") is True), len(r.get("FullyQualifiedName") or ""))
	)


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	from quickbooks_integration.setup.chart import apply as chart

	if chart.is_left_out(ctx, record):
		return Outcome(EXCLUDED, reason=chart.not_made_reason())
	has_children = any(ref_value(r.get("ParentRef")) == record["Id"] for r in records)
	values = {
		"account_name": record["Name"],
		"company": ctx.company,
		"parent_account": parent_account(ctx, record),
		"root_type": ROOT_TYPES.get(record.get("Classification")),
		"is_group": 1 if has_children else 0,
		"account_currency": ref_value(record.get("CurrencyRef")) or ctx.currency,
		"disabled": 0 if active(record) else 1,
	}
	if has_children:
		values["account_type"] = ""
	elif kind := account_type(record):
		values["account_type"] = kind
	# QBO leaves AcctNum out when it has none. A number that a user set in ERPNext stays (F37).
	# The review of the chart can give a number (a duplicate, or an account with none).
	# An account whose entries move to another account (one number on two accounts) comes in with no
	# number: ERPNext holds each number once. The apply job moves its entries (setup/chart/apply.py).
	number = chart.number_for(ctx, record) or (
		None if chart.merged_into(ctx, record) else record.get("AcctNum")
	)
	if number:
		values["account_number"] = number
	if frappe.get_meta("Account").has_field("qbo_account_type"):
		from quickbooks_integration.setup.chart.rules import type_text

		values["qbo_account_type"] = type_text(record)
	name = ctx.lookup("Account", record["Id"])
	if name:
		# Keep the name that the first run gave.
		values["account_name"] = frappe.db.get_value("Account", name, "account_name")
	else:
		name = existing_account(ctx, record, values["is_group"])
		if not name:
			values["account_name"] = free_name(ctx, record)
	outcome = upsert("Account", name, values)
	ensure_bank_account(ctx, record, outcome.name)
	note_item_receipts(ctx, record, outcome.name)
	return outcome


def free_name(ctx, record: dict) -> str:
	"""The QBO name, else the full QBO name, else the full name with a mark. The chart may hold the name."""
	full_name = (record.get("FullyQualifiedName") or record["Name"]).replace(":", " - ")
	for candidate in (record["Name"], full_name, _("{0} (QuickBooks)").format(full_name)):
		if not frappe.db.exists("Account", {"company": ctx.company, "account_name": candidate}):
			return candidate
	return _("{0} (QuickBooks {1})").format(full_name, record["Id"])


def is_item_receipt_account(record: dict) -> bool:
	return record.get("Name") == ITEM_RECEIPT_ACCOUNT and record.get("Classification") == "Liability"


def note_item_receipts(ctx, record: dict, account: str) -> None:
	"""The switch to item receipts is permanent, and the API does not show it. The account does. After
	setup too, a new company (path 1) posts a bill of stock on this account."""
	if not is_item_receipt_account(record) or ctx.connection.get("stock_on_item_receipt"):
		return
	ctx.connection.db_set("stock_on_item_receipt", 1)
	if ctx.company and ctx.connection.company_path != "Existing Company":
		frappe.db.set_value("Company", ctx.company, COMPANY_DEFAULTS[NOT_BILLED], account)


def account_type(record: dict) -> str:
	if is_item_receipt_account(record):
		return NOT_BILLED
	return SUB_TYPES.get(record.get("AccountSubType")) or ACCOUNT_TYPES.get(record.get("AccountType"), "")


def parent_account(ctx, record: dict) -> str:
	from quickbooks_integration.setup.chart.apply import group_for

	group = group_for(ctx, record)
	if group:
		return group
	if record.get("SubAccount"):
		return ctx.require("Account", record.get("ParentRef"))
	return root_group(ctx, ROOT_TYPES.get(record.get("Classification")))


def root_group(ctx, root_type: str | None) -> str:
	"""The top group of a root type in the company chart."""
	name = frappe.db.get_value(
		"Account",
		{"company": ctx.company, "root_type": root_type, "is_group": 1, "parent_account": ("is", "not set")},
	)
	if not name:
		frappe.throw(
			_("Company {0} has no {1} root account, so create its chart of accounts first.").format(
				ctx.company, root_type
			),
			title=_("Chart Missing"),
		)
	return name


def existing_account(ctx, record: dict, is_group: int) -> str | None:
	"""Path 1: a chart account with the same name and kind that no other QBO record holds."""
	if not ctx.match_by_name:
		return None
	name = frappe.db.get_value(
		"Account",
		{
			"company": ctx.company,
			"account_name": record["Name"],
			"is_group": is_group,
			"root_type": ROOT_TYPES.get(record.get("Classification")),
		},
	)
	return unheld(ctx, "Account", name)


def after_entity(ctx, records: list[dict]) -> None:
	"""Path 1: point the company defaults at the mapped QBO receivable and payable accounts."""
	if not ctx.match_by_name or not ctx.company:
		return
	from quickbooks_integration.setup.chart.apply import default_for

	updates = {}
	# The review of the chart can name the default receivable and payable accounts.
	for kind, field in (
		("Accounts Receivable", "default_receivable_account"),
		("Accounts Payable", "default_payable_account"),
	):
		chosen = ctx.lookup("Account", default_for(ctx, kind)) if default_for(ctx, kind) else None
		if chosen:
			updates[field] = chosen
	for record in records:
		field = COMPANY_DEFAULTS.get(account_type(record))
		name = ctx.lookup("Account", record["Id"])
		if field and name and field not in updates and not frappe.db.get_value("Account", name, "is_group"):
			updates[field] = name
	if updates:
		frappe.db.set_value("Company", ctx.company, updates)


def ledger_for(account: str, create: bool = True) -> str | None:
	"""The ledger account that holds a QBO account's own balance.

	A QBO parent account can hold a balance of its own. In ERPNext it is a group, which takes
	no posting, so its own balance goes to one ledger child: "<name> (QuickBooks own)".
	"""
	is_group, account_name, company, root_type, currency = frappe.db.get_value(
		"Account", account, ["is_group", "account_name", "company", "root_type", "account_currency"]
	)
	if not is_group:
		return account
	own_name = _("{0} (QuickBooks own)").format(account_name)
	name = frappe.db.get_value(
		"Account", {"company": company, "parent_account": account, "account_name": own_name}
	)
	if name or not create:
		return name
	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": own_name,
			"company": company,
			"parent_account": account,
			"root_type": root_type,
			"account_currency": currency,
		}
	)
	mark_inbound(doc)
	doc.insert()
	return doc.name


def own_group(account: str) -> str | None:
	"""The group whose own balance this ledger holds, when it is a "<name> (QuickBooks own)" child.
	In QBO that balance is on the parent account itself, so a reference to the ledger goes there."""
	parent, account_name = frappe.db.get_value("Account", account, ["parent_account", "account_name"]) or (
		None,
		None,
	)
	if not parent:
		return None
	parent_name = frappe.db.get_value("Account", parent, "account_name")
	return parent if account_name == _("{0} (QuickBooks own)").format(parent_name) else None
