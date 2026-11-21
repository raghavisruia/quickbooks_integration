"""The amounts of a QBO transaction in review (SPEC 10: "QBO balance - amounts in review").

A transaction in review has no ERPNext document, so each account that QBO posted it to is short
in ERPNext by the same amount. This module gives the debit amount for each account, and the
party amount, from the QBO record. It reads only mapped references and never raises: an account
that is not migrated is left out, and R2 shows it as a difference.
"""

import frappe
from frappe.utils import flt

from quickbooks_migrate_sync.engine.mapper import ref_value
from quickbooks_migrate_sync.mappers.transactions.base import ReviewNeeded, ledger_lookup
from quickbooks_migrate_sync.mappers.transactions.tax import review_tax

SALES = {"Invoice": 1, "CreditMemo": -1}
PURCHASES = {"Bill": -1, "VendorCredit": 1}
RECEIPTS = {"SalesReceipt": 1, "RefundReceipt": -1}


def review_detail(ctx, entity: str, record: dict) -> dict:
	items = []
	try:
		accounts, party = postings(ctx, entity, record, items)
	except Exception:
		# The review item still opens. Its amounts are not subtracted, so R2 shows them.
		frappe.clear_last_message()
		frappe.log_error(title=f"QuickBooks review amounts of {entity} {record.get('Id')}")
		return {}
	detail = {"accounts": {a: flt(v, 2) for a, v in accounts.items() if a and flt(v, 2)}}
	if items:
		detail["items"] = items
	if party:
		detail.update(party)
	return detail


def postings(ctx, entity: str, record: dict, items: list) -> tuple[dict, dict | None]:
	total = flt(record.get("TotalAmt"))
	accounts = {}

	def add(account, amount):
		if account:
			accounts[account] = accounts.get(account, 0) + flt(amount)

	if entity in SALES or entity in RECEIPTS:
		sign = SALES.get(entity) or RECEIPTS[entity]
		for line in record.get("Line") or []:
			detail = line.get("SalesItemLineDetail")
			if detail:
				add(ledger_lookup(ctx, detail.get("ItemAccountRef")), -sign * flt(line.get("Amount")))
				stock_line(ctx, detail, -sign, add, items)
			discount = line.get("DiscountLineDetail")
			if discount:
				# QBO posts a discount line as a debit to its discount account.
				add(ledger_lookup(ctx, discount.get("DiscountAccountRef")), sign * flt(line.get("Amount")))
		for account, amount in review_tax(ctx, record, "Sales"):
			add(account, -sign * amount)
		if entity in RECEIPTS:
			add(deposit_account(ctx, record), sign * total)
			return accounts, None
		return accounts, party_amount(ctx, "Customer", record.get("CustomerRef"), sign * total, add)
	if entity in PURCHASES:
		sign = PURCHASES[entity]
		for line in record.get("Line") or []:
			add(line_account(ctx, line), -sign * flt(line.get("Amount")))
			purchase_stock_line(ctx, line, -sign, items)
		for account, amount in review_tax(ctx, record, "Purchase"):
			add(account, -sign * amount)
		return accounts, party_amount(ctx, "Supplier", record.get("VendorRef"), sign * total, add)
	if entity == "Payment":
		add(deposit_account(ctx, record), total)
		return accounts, party_amount(ctx, "Customer", record.get("CustomerRef"), -total, add)
	if entity == "BillPayment":
		detail = record.get("CheckPayment") or record.get("CreditCardPayment") or {}
		add(ledger_lookup(ctx, detail.get("BankAccountRef") or detail.get("CCAccountRef")), -total)
		return accounts, party_amount(ctx, "Supplier", record.get("VendorRef"), total, add)
	if entity == "JournalEntry":
		for line in record.get("Line") or []:
			detail = line.get("JournalEntryLineDetail") or {}
			sign = 1 if detail.get("PostingType") == "Debit" else -1
			add(ledger_lookup(ctx, detail.get("AccountRef")), sign * flt(line.get("Amount")))
		return accounts, None
	if entity == "Purchase":
		sign = -1 if record.get("Credit") else 1
		add(ledger_lookup(ctx, record.get("AccountRef")), -sign * total)
		for line in record.get("Line") or []:
			add(line_account(ctx, line), sign * flt(line.get("Amount")))
			purchase_stock_line(ctx, line, sign, items)
		return accounts, None
	if entity == "Deposit":
		add(ledger_lookup(ctx, record.get("DepositToAccountRef")), total)
		for line in record.get("Line") or []:
			detail = line.get("DepositLineDetail") or {}
			account = (
				undeposited(ctx) if line.get("LinkedTxn") else ledger_lookup(ctx, detail.get("AccountRef"))
			)
			add(account, -flt(line.get("Amount")))
		cash_back = record.get("CashBack") or {}
		add(ledger_lookup(ctx, cash_back.get("AccountRef")), flt(cash_back.get("Amount")))
		return accounts, None
	if entity in ("Transfer", "CreditCardPayment"):
		source, target = (
			("FromAccountRef", "ToAccountRef")
			if entity == "Transfer"
			else ("BankAccountRef", "CreditCardAccountRef")
		)
		add(ledger_lookup(ctx, record.get(source)), -flt(record.get("Amount")))
		add(ledger_lookup(ctx, record.get(target)), flt(record.get("Amount")))
	return accounts, None


def party_amount(ctx, party_type: str, ref, amount: float, add) -> dict:
	"""The party key and its account, as the opening review items keep them (R2, R3)."""
	from quickbooks_migrate_sync.migrate.opening_base import DEFAULT_PARTY_ACCOUNTS, unmapped_party_key

	entity = "Customer" if party_type == "Customer" else "Vendor"
	party = ctx.lookup(entity, ref)
	if (
		party
		and party_type == "Customer"
		and frappe.db.exists("Project", party)
		and not frappe.db.exists("Customer", party)
	):
		party = frappe.db.get_value("Project", party, "customer")
	if party:
		from erpnext.accounts.party import get_party_account

		account = get_party_account(party_type, party, ctx.company)
	else:
		account = frappe.get_cached_value("Company", ctx.company, DEFAULT_PARTY_ACCOUNTS[party_type])
	add(account, amount)
	return {
		"party_type": party_type,
		"party": party,
		"party_label": party or unmapped_party_key(entity, ref_value(ref)),
		"account": account,
		"amount": flt(amount, 2),
	}


def deposit_account(ctx, record: dict) -> str | None:
	"""SPEC 5.5: a payment or receipt with no deposit account goes to Undeposited Funds."""
	return (
		ledger_lookup(ctx, record.get("DepositToAccountRef"))
		if record.get("DepositToAccountRef")
		else undeposited(ctx)
	)


def stock_account(ctx) -> str | None:
	from quickbooks_migrate_sync.mappers.transactions.base import warehouse

	return frappe.db.get_value("Warehouse", warehouse(ctx), "account") or frappe.get_cached_value(
		"Company", ctx.company, "default_inventory_account"
	)


def stock_line(ctx, detail: dict, sign: int, add, items: list) -> None:
	"""A sold stock item moves its quantity and its value at the current valuation rate (the
	stock and cost of goods sold accounts). R4 subtracts the quantity, R2 the value."""
	item = ctx.lookup("Item", detail.get("ItemRef"))
	if not item or not frappe.get_cached_value("Item", item, "is_stock_item"):
		return
	qty = flt(detail.get("Qty")) or 1
	value = qty * flt(
		frappe.db.get_value("Bin", {"item_code": item}, "valuation_rate")
		or frappe.get_cached_value("Item", item, "valuation_rate")
	)
	add(stock_account(ctx), sign * value)
	add(
		frappe.db.get_value("Item Default", {"parent": item, "company": ctx.company}, "expense_account"),
		-sign * value,
	)
	items.append(
		{"qbo_item": ref_value(detail.get("ItemRef")), "qty": sign * qty, "amount": flt(sign * value, 2)}
	)


def purchase_stock_line(ctx, line: dict, sign: int, items: list) -> None:
	"""A bought stock item adds its quantity and amount (the line account is the stock account)."""
	detail = line.get("ItemBasedExpenseLineDetail")
	item = detail and ctx.lookup("Item", detail.get("ItemRef"))
	if item and frappe.get_cached_value("Item", item, "is_stock_item"):
		qty = flt(detail.get("Qty")) or 1
		items.append(
			{
				"qbo_item": ref_value(detail.get("ItemRef")),
				"qty": -sign * qty,
				"amount": flt(-sign * flt(line.get("Amount")), 2),
			}
		)


def line_account(ctx, line: dict) -> str | None:
	detail = line.get("AccountBasedExpenseLineDetail")
	if detail:
		return ledger_lookup(ctx, detail.get("AccountRef"))
	detail = line.get("ItemBasedExpenseLineDetail")
	if detail:
		item = ctx.lookup("Item", detail.get("ItemRef"))
		if item and frappe.get_cached_value("Item", item, "is_stock_item"):
			return stock_account(ctx)
		return item and frappe.db.get_value(
			"Item Default", {"parent": item, "company": ctx.company}, "expense_account"
		)
	return None


def undeposited(ctx) -> str | None:
	from quickbooks_migrate_sync.mappers.transactions.payments import undeposited_account

	try:
		return undeposited_account(ctx)
	except ReviewNeeded:
		frappe.clear_last_message()
		return None
