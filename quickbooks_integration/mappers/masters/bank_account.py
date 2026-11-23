"""A company Bank Account for each QBO bank and credit card account (SPEC 6.1, D8).

ERPNext bank reconciliation and the Banking app work on Bank Account records, not on ledger
accounts. QBO has no bank name, so each account gets a Bank with its own QBO name, which the
user can rename to the real bank.
"""

import frappe

from quickbooks_integration.engine.mapper import mark_inbound

CARD_TYPE = "Credit Card"


def ensure_bank_account(ctx, record: dict, account: str) -> str | None:
	"""The Bank Account of a ledger account of type Bank. A second run changes nothing."""
	is_group, account_type, account_name, disabled = frappe.db.get_value(
		"Account", account, ["is_group", "account_type", "name", "disabled"]
	)
	if is_group or account_type != "Bank":
		return None
	# ERPNext allows one Bank Account for each ledger account.
	existing = frappe.db.get_value("Bank Account", {"account": account})
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Bank Account",
			# The ledger name is unique, so two companies with a "Checking" account do not collide.
			"account_name": account_name,
			"bank": ensure_bank(record["Name"]),
			"account": account,
			"company": ctx.company,
			"is_company_account": 1,
			"is_credit_card": 1 if record.get("AccountType") == CARD_TYPE else 0,
			"disabled": disabled,
		}
	)
	mark_inbound(doc)
	doc.insert()
	return doc.name


def ensure_bank(name: str) -> str:
	if not frappe.db.exists("Bank", name):
		doc = frappe.get_doc({"doctype": "Bank", "bank_name": name})
		mark_inbound(doc)
		doc.insert()
	return name
