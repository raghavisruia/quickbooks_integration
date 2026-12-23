"""QBO sales transactions to ERPNext (SPEC 6.2): Invoice, SalesReceipt, CreditMemo, RefundReceipt,
Estimate. A stock item sets `update_stock`, so the invoice moves the stock (P5-S25)."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from quickbooks_integration.engine.mapper import ref_value
from quickbooks_integration.mappers.transactions.base import (
	UNSUPPORTED,
	ReviewNeeded,
	check_party_currency,
	currency_of,
	customer_of,
	dimensions,
	discount,
	is_stock_item,
	item_lines,
	ledger_account,
	qbo_fields,
	stock_moves_in_qbo,
	submit,
	warehouse,
)
from quickbooks_integration.mappers.transactions.payments import payment_entry
from quickbooks_integration.mappers.transactions.tax import tax_rows


def sales_invoice(ctx, record: dict, is_return: bool = False, bad_debt: list | None = None) -> dict:
	customer, project = customer_of(ctx, record.get("CustomerRef"))
	currency, rate = currency_of(ctx, record)
	check_party_currency(ctx, "Customer", customer, currency)
	sign = -1 if is_return else 1
	# A negative line of an invoice or a sales receipt is a row of the taxes table (OI-10). A return
	# keeps its lines as they are.
	negative = None if is_return else []
	items = item_lines(ctx, record, "income_account", sign, negative, bad_debt)
	template, taxes = tax_rows(ctx, record, "Sales")
	for row in taxes:
		row["tax_amount"] = sign * row["tax_amount"]
	# Sales Taxes and Charges has no Add or Deduct: the negative amount deducts.
	taxes.extend(negative or [])
	stock = stock_moves_in_qbo(items, record["TxnDate"])
	posting = record["TxnDate"]
	due = record.get("DueDate") or posting
	doc = {
		"doctype": "Sales Invoice",
		"company": ctx.company,
		"customer": customer,
		"project": project,
		"set_posting_time": 1,
		"posting_date": posting,
		"due_date": max(getdate(due), getdate(posting)),
		"currency": currency,
		"conversion_rate": rate,
		"selling_price_list": frappe.db.get_single_value("Selling Settings", "selling_price_list")
		or "Standard Selling",
		"price_list_currency": currency,
		"plc_conversion_rate": rate,
		"ignore_pricing_rule": 1,
		"ignore_default_payment_terms_template": 1,
		"disable_rounded_total": 1,
		"is_return": 1 if is_return else 0,
		"update_stock": 1 if stock else 0,
		"set_warehouse": warehouse(ctx) if stock else None,
		"items": items,
		"taxes_and_charges": template,
		"taxes": taxes,
		**dimensions(ctx, record),
		**qbo_fields(ctx, record),
	}
	from quickbooks_integration.mappers.transactions.party_account import party_account

	doc.update(party_account(ctx, record, "Sales Invoice", currency))
	apply_discount(ctx, doc, record, sign)
	return doc


def apply_discount(ctx, doc: dict, record: dict, sign: int) -> None:
	"""QBO posts a discount line to its discount account. ERPNext does the same only with discount
	accounting on (Selling Settings). The app changes no site setting, so without it the invoice
	goes to review."""
	amount = discount(record)
	if not amount:
		return
	if not cint(frappe.db.get_single_value("Selling Settings", "enable_discount_accounting")):
		raise ReviewNeeded(
			UNSUPPORTED,
			_("A discount line needs discount accounting, so turn it on in Selling Settings and try again."),
		)
	line = next(ln for ln in record["Line"] if ln.get("DetailType") == "DiscountLineDetail")
	account = ledger_account(ctx, (line.get("DiscountLineDetail") or {}).get("DiscountAccountRef"))
	doc.update(
		{
			"apply_discount_on": "Net Total",
			"discount_amount": sign * amount,
			"additional_discount_account": account,
		}
	)


def invoice(ctx, record: dict):
	if flt(record.get("Deposit")):
		# QBO posts the deposit of an invoice to the bank at once; the invoice holds no payment for
		# it (phase 10 review).
		raise ReviewNeeded(
			UNSUPPORTED, _("The invoice has a deposit, so post the invoice and its payment by hand.")
		)
	bad_debt = []
	doc = sales_invoice(ctx, record, bad_debt=bad_debt)
	if not bad_debt:
		return submit(doc, record, record.get("TotalAmt"))
	# Step 5.9: the invoice keeps its sale amount, and a Journal Entry posts the Bad Debt lines.
	if doc["currency"] != frappe.get_cached_value("Company", ctx.company, "default_currency"):
		raise ReviewNeeded(
			UNSUPPORTED,
			_("An invoice in another currency has a Bad Debt line, so post the write-off by hand."),
		)
	if frappe.flags.qbo_draft:
		raise ReviewNeeded(UNSUPPORTED, _("A recurring template has a Bad Debt line, so make it by hand."))
	written_off = sum(flt(line["amount"]) for line in bad_debt)
	invoice_doc = submit(doc, record, flt(record.get("TotalAmt")) - written_off)
	from quickbooks_integration.setup.bad_debt import journal_entry

	return invoice_doc, journal_entry(ctx, invoice_doc, bad_debt)


def credit_memo(ctx, record: dict):
	"""A CreditMemo is a return with no original invoice (SPEC 6.2)."""
	return submit(sales_invoice(ctx, record, is_return=True), record, record.get("TotalAmt"), sign=-1)


def sales_receipt(ctx, record: dict):
	"""A SalesReceipt is an invoice and its payment. The record map row keeps both (SPEC 6.2)."""
	doc = submit(sales_invoice(ctx, record), record, record.get("TotalAmt"))
	payment = payment_entry(
		ctx,
		record,
		"Receive",
		"Customer",
		doc.customer,
		ref_value(record.get("DepositToAccountRef")),
		flt(record.get("TotalAmt")),
		[("Sales Invoice", doc.name, flt(doc.grand_total))],
		name_from_record=False,
	)
	return doc, payment


def refund_receipt(ctx, record: dict):
	"""A RefundReceipt is a return and the money paid back (SPEC 6.2)."""
	doc = submit(sales_invoice(ctx, record, is_return=True), record, record.get("TotalAmt"), sign=-1)
	payment = payment_entry(
		ctx,
		record,
		"Pay",
		"Customer",
		doc.customer,
		ref_value(record.get("DepositToAccountRef")),
		flt(record.get("TotalAmt")),
		[("Sales Invoice", doc.name, flt(doc.grand_total))],
		name_from_record=False,
	)
	return doc, payment


def estimate(ctx, record: dict):
	customer, _project = customer_of(ctx, record.get("CustomerRef"))
	currency, rate = currency_of(ctx, record)
	template, taxes = tax_rows(ctx, record, "Sales")
	items = item_lines(ctx, record, "income_account")
	for row in items:
		row.pop("income_account", None)
		row.pop("warehouse", None)
	doc = {
		"doctype": "Quotation",
		"company": ctx.company,
		"quotation_to": "Customer",
		"party_name": customer,
		"transaction_date": record["TxnDate"],
		"valid_till": record.get("ExpirationDate") or None,
		"currency": currency,
		"conversion_rate": rate,
		"selling_price_list": frappe.db.get_single_value("Selling Settings", "selling_price_list")
		or "Standard Selling",
		"price_list_currency": currency,
		"plc_conversion_rate": rate,
		"ignore_pricing_rule": 1,
		"disable_rounded_total": 1,
		"items": items,
		"taxes_and_charges": template,
		"taxes": taxes,
		**qbo_fields(ctx, record),
	}
	if discount(record):
		doc.update({"apply_discount_on": "Net Total", "discount_amount": discount(record)})
	return submit(doc, record, record.get("TotalAmt"))
