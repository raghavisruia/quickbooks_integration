"""Shared parts of the inbound transaction mappers (SPEC 6.2, 6.3, D19 to D21, D25, D26).

A transaction mapper builds one ERPNext document from one QBO record and submits it. A case
that ERPNext cannot represent raises ReviewNeeded: the engine rolls back the savepoint and opens
a review item, so no document posts automatically (D19).
"""

import frappe
from frappe import _, scrub
from frappe.utils import flt, getdate

from quickbooks_integration.engine.mapper import mark_inbound, ref_value

# The account helpers live in accounts.py; the mappers import them from here as well.
from quickbooks_integration.mappers.transactions.accounts import (
	ACCOUNT_LINE_ITEM,
	account_line_item,
	ledger_account,
	ledger_lookup,
)

UNSUPPORTED = "Unsupported Structure"
TAX_NOT_MAPPED = "Tax Not Mapped"
TOTAL_MISMATCH = "Total Mismatch"
SALES_DETAIL = "SalesItemLineDetail"
ITEM_EXPENSE = "ItemBasedExpenseLineDetail"
ACCOUNT_EXPENSE = "AccountBasedExpenseLineDetail"
# Lines that carry no amount of their own.
SKIPPED_DETAILS = ("SubTotalLineDetail", "DescriptionOnly")


class DocumentMissing(frappe.ValidationError):
	"""A document that the record needs is not posted yet. A later try can post the record."""


class ExcludedRecord(Exception):
	"""A QBO record that needs no ERPNext document. The record map row keeps the reason."""


class ReviewNeeded(Exception):
	"""A QBO record that the app does not post automatically (D19, D20, D21)."""

	def __init__(self, category: str, summary: str, erpnext_total=None, detail: dict | None = None):
		super().__init__(summary)
		self.category = category
		self.summary = summary
		self.erpnext_total = erpnext_total
		self.detail = detail or {}


def money(value) -> float:
	return flt(value, 2)


def currency_of(ctx, record: dict) -> tuple[str, float]:
	"""(currency, exchange rate to the company currency) of a QBO transaction."""
	currency = ref_value(record.get("CurrencyRef")) or ctx.currency
	return currency, (flt(record.get("ExchangeRate")) or 1) if currency != ctx.currency else 1


def customer_of(ctx, ref: dict | None) -> tuple[str, str | None]:
	"""(Customer, Project). A QBO project (or a sub-customer mapped as a project) is the Project
	of its parent customer (SPEC 6.1)."""
	name = ctx.require("Customer", ref)
	if frappe.db.exists("Project", name) and not frappe.db.exists("Customer", name):
		return frappe.db.get_value("Project", name, "customer"), name
	return name, None


def check_party_currency(ctx, party_type: str, party: str, currency: str) -> None:
	"""SPEC 6.3: a party whose ERPNext currency differs from the document currency goes to review."""
	party_currency = frappe.get_cached_value(party_type, party, "default_currency")
	if party_currency and party_currency != currency:
		raise ReviewNeeded(
			UNSUPPORTED,
			_("{0} {1} uses {2} in ERPNext and the QuickBooks document uses {3}, so post it by hand.").format(
				_(party_type), party, party_currency, currency
			),
		)


def dimensions(ctx, *sources: dict) -> dict:
	"""The ERPNext dimension fields of a QBO ClassRef and DepartmentRef (D26). The first source
	that has a reference wins, so a line class goes before the document class."""
	values = {}
	for entity, key in (("Class", "ClassRef"), ("Department", "DepartmentRef")):
		ref = next((source.get(key) for source in sources if source and source.get(key)), None)
		if not ref:
			continue
		row = frappe.db.get_value(
			"QuickBooks Record Map",
			{
				"connection": ctx.connection.name,
				"qbo_entity": entity,
				"qbo_id": ref_value(ref),
				"status": "Synced",
			},
			["document_type", "document_name"],
			as_dict=True,
		)
		if not row or not row.document_name:
			continue
		field = {"Cost Center": "cost_center", "Project": "project"}.get(row.document_type) or scrub(
			row.document_type
		)
		values[field] = row.document_name
	return values


def default_cost_center(ctx) -> str:
	return frappe.get_cached_value("Company", ctx.company, "cost_center")


def warehouse(ctx) -> str:
	from quickbooks_integration.migrate.opening_stock import warehouse as opening_warehouse

	return opening_warehouse(ctx)


def is_stock_item(item: str | None) -> bool:
	return bool(item and frappe.get_cached_value("Item", item, "is_stock_item"))


def stock_moves_in_qbo(items: list[dict], txn_date: str) -> bool:
	"""True when the document moves stock. QBO moves no stock for a line dated before its item's
	inventory start date, and does not show it in its stock reports, so ERPNext posts that document
	without stock movement too (18 December 2026). A document that mixes both kinds of lines goes
	to review, because ERPNext sets Update Stock for the whole document."""
	stock_rows = [row for row in items if is_stock_item(row.get("item_code"))]
	if not stock_rows:
		return False
	before = [
		row
		for row in stock_rows
		if (start := frappe.get_cached_value("Item", row["item_code"], "qbo_inventory_start_date"))
		and getdate(txn_date) < getdate(start)
	]
	if not before:
		return True
	if len(before) == len(stock_rows):
		return False
	raise ReviewNeeded(
		UNSUPPORTED,
		_(
			"Some stock lines are dated before their item's inventory start date in QuickBooks, and others are not, so post the document by hand."
		),
	)


def item_lines(
	ctx,
	record: dict,
	account_field: str,
	sign: int = 1,
	negative: list | None = None,
	bad_debt: list | None = None,
) -> list[dict]:
	"""Item rows from the QBO lines. A sales line keeps its income account, a purchase line its
	expense account. A negative quantity on a line goes to review (SPEC 6.3). With `negative`, a
	line with a negative amount goes into that list as a Deduct row (OI-10), not into the items. With
	`bad_debt`, a line on a Bad Debt account follows the rule of its pattern (setup/bad_debt.py)."""
	rows = []
	for line in record.get("Line") or []:
		detail_type = line.get("DetailType")
		if detail_type in SKIPPED_DETAILS:
			continue
		if detail_type == "GroupLineDetail":
			raise ReviewNeeded(
				UNSUPPORTED,
				_(
					"A bundle line has no matching Product Bundle in ERPNext, so make the Product Bundle, then try again."
				),
			)
		if bad_debt is not None and is_bad_debt_line(ctx, line):
			bad_debt_line(ctx, record, line, account_field, bad_debt, negative)
			continue
		if negative is not None and is_deduct_line(line):
			negative.append(negative_row(ctx, record, line, account_field))
			continue
		if detail_type in (SALES_DETAIL, ITEM_EXPENSE):
			rows.append(item_row(ctx, record, line, account_field, sign))
		elif detail_type == ACCOUNT_EXPENSE:
			if is_empty_account_line(line):
				continue
			rows.append(account_row(ctx, record, line, account_field, sign))
		elif detail_type == "DiscountLineDetail":
			continue
		else:
			raise ReviewNeeded(
				UNSUPPORTED,
				_("The document has a line of a kind that the app does not post, so post it by hand."),
			)
	if not rows and flt(record.get("TotalAmt")):
		# F56: QBO can return a document with only a subtotal and tax. ERPNext cannot post a
		# document with no item row, so it goes to review with its amounts.
		raise ReviewNeeded(
			UNSUPPORTED,
			_("The document has no product or account lines in QuickBooks, so post it by hand."),
		)
	return rows


# Negative lines (OI-10). The pattern "negative_amounts" of the Exceptions page finds this cause;
# its rule says what the mapper does with the line.
NEGATIVE_PATTERN = "negative_amounts"
NEGATIVE_CAUSE = "A line has a negative amount, which an ERPNext item row cannot hold, so choose a fix for negative lines."
NEGATIVE_QTY_CAUSE = "A line has a negative quantity, which an ERPNext invoice cannot hold, so post the document by hand."
NEGATIVE_STOCK_CAUSE = "A negative line of a stock item on a bill changes the stock value, so post the document by hand."


def negative_fix(ctx) -> str | None:
	"""The fix that the user chose for negative lines on this connection, or None."""
	if not frappe.db.table_exists("QuickBooks Pattern Rule"):
		return None
	return frappe.db.get_value(
		"QuickBooks Pattern Rule", {"connection": ctx.connection.name, "pattern": NEGATIVE_PATTERN}, "fix"
	)


def negative_row(ctx, record: dict, line: dict, account_field: str) -> dict:
	"""A negative QBO line as a row of the taxes table, on the account of the line, with its signed
	amount. The total and the ledger stay the same as in QuickBooks. A stock item that a Deduct row
	cannot move, and a line with no rule yet, go to review."""
	detail = line.get(line.get("DetailType") or "") or {}
	item = ctx.lookup("Item", detail.get("ItemRef")) if detail.get("ItemRef") else None
	if item and is_stock_item(item):
		if flt(detail.get("Qty")) < 0:
			raise ReviewNeeded(UNSUPPORTED, _(NEGATIVE_QTY_CAUSE))
		if account_field == "expense_account":
			raise ReviewNeeded(UNSUPPORTED, _(NEGATIVE_STOCK_CAUSE))
	if negative_fix(ctx) != "retry":
		raise ReviewNeeded(UNSUPPORTED, _(NEGATIVE_CAUSE))
	return line_tax_row(ctx, record, line, account_field, _(NEGATIVE_CAUSE))


def line_account(ctx, line: dict, account_field: str) -> tuple[str | None, str | None, dict]:
	"""The ERPNext account of a line (its own, else its item's), the item, and the line detail."""
	detail = line.get(line.get("DetailType") or "") or {}
	item = ctx.lookup("Item", detail.get("ItemRef")) if detail.get("ItemRef") else None
	ref = detail.get("ItemAccountRef") or detail.get("AccountRef")
	account = (ledger_lookup(ctx, ref) if ref else None) or item_account(ctx, item, account_field)
	return account, item, detail


def line_tax_row(ctx, record: dict, line: dict, account_field: str, cause: str) -> dict:
	"""A QBO line as an Actual row of the taxes table, on the account of the line, with its signed
	amount. With no account, the document goes to review with the cause."""
	account, item, detail = line_account(ctx, line, account_field)
	if not account:
		raise ReviewNeeded(UNSUPPORTED, cause)
	return {
		"charge_type": "Actual",
		"account_head": account,
		"description": line.get("Description") or item or account,
		"tax_amount": money(line.get("Amount")),
		"cost_center": dimensions(ctx, detail, record).get("cost_center") or default_cost_center(ctx),
	}


# Bad Debt lines (Step 5.9). The pattern "bad_debt_lines" of the Exceptions page finds this cause.
BAD_DEBT_CAUSE = "An invoice has a line on a Bad Debt account, so choose how ERPNext keeps the write-off."


def is_bad_debt_line(ctx, line: dict) -> bool:
	from quickbooks_integration.setup.bad_debt import ids_of, line_is_bad_debt

	return line_is_bad_debt(line, ids_of(ctx))


def bad_debt_line(ctx, record: dict, line: dict, account_field: str, bad_debt: list, negative: list | None) -> None:
	"""The rule of the pattern: "retry" puts the line in `bad_debt` for the Journal Entry, "deduct"
	puts it in the taxes table on the Bad Debt account. With no rule, the invoice goes to review."""
	from quickbooks_integration.setup.bad_debt import rule_of

	fix = rule_of(ctx.connection.name)
	if fix == "deduct" and negative is not None:
		negative.append(line_tax_row(ctx, record, line, account_field, _(BAD_DEBT_CAUSE)))
		return
	if fix != "retry":
		raise ReviewNeeded(UNSUPPORTED, _(BAD_DEBT_CAUSE))
	row = line_tax_row(ctx, record, line, account_field, _(BAD_DEBT_CAUSE))
	bad_debt.append({"amount": row["tax_amount"], "account": row["account_head"], "cost_center": row["cost_center"]})


def item_account(ctx, item: str | None, account_field: str) -> str | None:
	"""The income or expense account of an item in this company, else the company default."""
	if item:
		from erpnext.stock.doctype.item.item import get_item_defaults

		account = (get_item_defaults(item, ctx.company) or {}).get(account_field)
		if account:
			return account
	field = "default_income_account" if account_field == "income_account" else "default_expense_account"
	return frappe.get_cached_value("Company", ctx.company, field)


def is_deduct_line(line: dict) -> bool:
	"""A line that item_lines puts in the taxes table when it is given a `negative` list (OI-10).
	Code that pairs QBO lines with item rows must skip it, like an empty account line."""
	return line.get("DetailType") in (SALES_DETAIL, ITEM_EXPENSE, ACCOUNT_EXPENSE) and money(line.get("Amount")) < 0


def is_empty_account_line(line: dict) -> bool:
	"""A $0 account line posts nothing, so it makes no row. As a row it would take the price list
	rate of the placeholder item (mock cycle, Mould bill #165). Code that pairs QBO lines with
	rows must skip it too."""
	return line.get("DetailType") == ACCOUNT_EXPENSE and not money(line.get("Amount"))


def item_row(ctx, record: dict, line: dict, account_field: str, sign: int) -> dict:
	detail = line.get(line["DetailType"]) or {}
	if (
		not flt(detail.get("Qty"))
		and detail.get("ItemRef")
		and is_stock_item(ctx.lookup("Item", detail.get("ItemRef")))
	):
		# A stock line with no quantity would move one unit that QBO did not move (phase 10 review).
		raise ReviewNeeded(UNSUPPORTED, _("A stock item line has no quantity, so post the document by hand."))
	qty = flt(detail.get("Qty")) or 1
	if qty < 0:
		raise ReviewNeeded(
			UNSUPPORTED,
			_(
				"A line has a negative quantity, which an ERPNext invoice cannot hold, so post the document by hand."
			),
		)
	amount = money(line.get("Amount"))
	if not detail.get("ItemRef"):
		# A billable expense markup line has an account and no item (recorded in GB, phase 8).
		return account_row(
			ctx,
			record,
			{**line, ACCOUNT_EXPENSE: {"AccountRef": detail.get("ItemAccountRef")}},
			account_field,
			sign,
		)
	if (detail.get("ItemRef") or {}).get("value") == "SHIPPING_ITEM_ID":
		# The QBO shipping line has no item in the masters (phase 10 review).
		raise ReviewNeeded(
			UNSUPPORTED, _("A shipping line has no ERPNext item, so post the document by hand.")
		)
	item = ctx.require("Item", detail.get("ItemRef"))
	row = {
		"item_code": item,
		"description": line.get("Description") or item,
		"qty": sign * qty,
		"rate": flt(detail.get("UnitPrice")) or (amount / qty),
		**dimensions(ctx, detail, record),
	}
	row.setdefault("cost_center", default_cost_center(ctx))
	account = ledger_lookup(ctx, detail.get("ItemAccountRef") or detail.get("AccountRef"))
	if account and not is_stock_item(item):
		row[account_field] = account
	if is_stock_item(item):
		row["warehouse"] = warehouse(ctx)
	if not detail.get("UnitPrice") or money(row["rate"] * qty) != amount:
		# The amount is the truth: a price with more decimals than ERPNext keeps changes the total.
		row["rate"] = amount / qty
	return keep_zero_rate(row)


def keep_zero_rate(row: dict) -> dict:
	"""ERPNext gives a row with rate 0 the price list rate of its item. A free line in QBO must
	stay free, so its row gets a 100% discount, which ERPNext keeps at rate 0."""
	if not flt(row.get("rate")):
		row["discount_percentage"] = 100
	return row


def account_row(ctx, record: dict, line: dict, account_field: str, sign: int) -> dict:
	"""A purchase line with an account and no item: an item row with no item code."""
	detail = line.get(ACCOUNT_EXPENSE) or {}
	account = ledger_account(ctx, detail.get("AccountRef"))
	row = {
		"item_code": account_line_item(),
		"item_name": (line.get("Description") or account)[:140],
		"description": line.get("Description") or account,
		"qty": sign,
		"rate": money(line.get("Amount")),
		"uom": "Nos",
		"conversion_factor": 1,
		account_field: account,
		**dimensions(ctx, detail, record),
	}
	row.setdefault("cost_center", default_cost_center(ctx))
	return keep_zero_rate(row)


def discount(record: dict) -> float:
	"""The document discount from a QBO DiscountLineDetail line."""
	return sum(
		money(line.get("Amount"))
		for line in record.get("Line") or []
		if line.get("DetailType") == "DiscountLineDetail"
	)


CLOSED_PERIOD = "Closed Period"


# These documents post no ledger entries, so a closed period does not stop them.
NO_LEDGER = ("Quotation", "Purchase Order")


# Split out to keep each file under 300 lines (SPEC 4.3.16, phase 10).
from quickbooks_integration.mappers.transactions.posting import (
	check_closed_period,
	free_document_name,
	insert_name,
	qbo_fields,
	submit,
)
