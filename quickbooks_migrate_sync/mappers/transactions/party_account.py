"""The A/R or A/P account of a sales or purchase document (phase 10 review).

QBO posts an invoice or a bill to its ARAccountRef or APAccountRef. A realm with more than one A/R
account, or a customer in a second currency, has more than one. The document takes the mapped
account of the QBO reference, else the account of its currency, else the company default.
"""

import frappe


def party_account(ctx, record: dict, doctype: str, currency: str) -> dict:
	from quickbooks_migrate_sync.mappers.masters.account import ledger_for

	field, ref_key, account_type = (
		("credit_to", "APAccountRef", "Payable")
		if doctype == "Purchase Invoice"
		else ("debit_to", "ARAccountRef", "Receivable")
	)
	mapped = ctx.lookup("Account", record.get(ref_key))
	if mapped:
		return {field: ledger_for(mapped)}
	if currency == ctx.currency:
		return {}
	account = frappe.db.get_value(
		"Account",
		{"company": ctx.company, "account_type": account_type, "account_currency": currency, "is_group": 0},
	)
	return {field: account} if account else {}
