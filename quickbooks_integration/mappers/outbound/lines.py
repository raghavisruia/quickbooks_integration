"""Lines and the tax override of an outbound transaction (SPEC 5.5, D21, D35).

The ERPNext tax amount always goes to QBO as an override. US: each line has the code TAX or NON and
the transaction has `TxnTaxDetail.TotalTax`. Other regions: each line has the real tax code, the
transaction has `GlobalTaxCalculation`, and the override has one tax line for each rate.
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.mappers.outbound.refs import (
	TAX_NOT_MAPPED,
	UNSUPPORTED,
	OutboundReview,
	account_ref,
	money,
)

SALES_DETAIL = "SalesItemLineDetail"
ITEM_EXPENSE = "ItemBasedExpenseLineDetail"
ACCOUNT_EXPENSE = "AccountBasedExpenseLineDetail"
SIDES = {"Sales": "sales_template", "Purchase": "purchase_template"}


def check_items(doc) -> None:
	"""SPEC 6.3: QBO has one location and no batch, serial number, or second unit of measure."""
	for row in doc.get("items") or []:
		if row.get("batch_no") or row.get("serial_no") or row.get("serial_and_batch_bundle"):
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"Row {0} has a batch or a serial number, which QuickBooks does not keep, so post it in QuickBooks by hand."
				).format(row.idx),
			)
		if flt(row.get("conversion_factor") or 1) != 1:
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"Row {0} uses the unit {1}, which is not the stock unit, so post it in QuickBooks by hand."
				).format(row.idx, row.uom),
			)
		if flt(row.get("qty")) < 0 and not doc.get("is_return"):
			raise OutboundReview(
				UNSUPPORTED,
				_("Row {0} has a negative quantity, so post the document in QuickBooks by hand.").format(
					row.idx
				),
			)


def sales_lines(ctx, doc, tax_code: str | None = None) -> list[dict]:
	"""One SalesItemLineDetail line for each item row. A return keeps positive amounts."""
	check_items(doc)
	taxed = bool(doc.get("taxes"))
	lines = []
	for row in doc.items:
		check_income_account(ctx, row)
		detail = {
			"ItemRef": ctx.ref("Item", row.item_code),
			"Qty": abs(flt(row.qty)),
			"UnitPrice": round(flt(row.rate), 7),
			"TaxCodeRef": {"value": line_tax_code(ctx, row, taxed, tax_code)},
			**class_of(ctx, row),
		}
		lines.append(
			{
				"DetailType": SALES_DETAIL,
				"Amount": abs(money(row.amount)),
				"Description": text_of(row),
				SALES_DETAIL: detail,
			}
		)
	return lines


def line_tax_code(ctx, row, taxed: bool, tax_code: str | None) -> str:
	if ctx.us:
		return "TAX" if taxed else "NON"
	from quickbooks_integration.mappers.outbound.region_tax import line_code

	return line_code(ctx, row, tax_code, taxed)


def expense_lines(ctx, doc, tax_code: str | None = None) -> list[dict]:
	"""A stock item row is an item line, so QBO moves the stock. Another row is an account line on
	the expense account of the row, so QBO posts to the same account as ERPNext."""
	check_items(doc)
	lines = []
	for row in doc.items:
		if not is_stock_item(row.item_code):
			line = account_line(ctx, row.expense_account, row.amount, text_of(row))
			line[ACCOUNT_EXPENSE].update(class_of(ctx, row))
			lines.append(line)
			continue
		lines.append(
			{
				"DetailType": ITEM_EXPENSE,
				"Amount": abs(money(row.amount)),
				"Description": text_of(row),
				ITEM_EXPENSE: {
					"ItemRef": ctx.ref("Item", row.item_code),
					"Qty": abs(flt(row.qty)),
					"UnitPrice": round(flt(row.rate), 7),
					**class_of(ctx, row),
				},
			}
		)
	if not ctx.us:
		# Outside the US each expense line has its real tax code (round 1 of phase 8).
		for row, line in zip(doc.items, lines, strict=True):
			detail = line.get(ACCOUNT_EXPENSE) or line.get(ITEM_EXPENSE)
			detail["TaxCodeRef"] = {"value": line_tax_code(ctx, row, bool(doc.get("taxes")), tax_code)}
	return lines


def class_of(ctx, row) -> dict:
	"""D26: the QBO class of the row's cost center, when the connection maps classes to cost
	centers and the cost center has a QBO class."""
	if ctx.connection.class_target != "Cost Center" or not row.get("cost_center"):
		return {}
	ref = ctx.ref("Cost Center", row.cost_center, required=False)
	return {"ClassRef": ref} if ref else {}


def text_of(row) -> str:
	"""The plain text of a row description: QBO shows a description as text, not HTML."""
	from html import unescape

	from frappe.utils import strip_html

	return unescape(strip_html(row.get("description") or row.get("item_name") or "")).strip()[:4000]


def is_stock_item(item_code: str) -> bool:
	return bool(frappe.get_cached_value("Item", item_code, "is_stock_item"))


def check_income_account(ctx, row) -> None:
	"""QBO posts a sales line to the income account of its item. A row on another account would post
	to another account in each system, so it goes to review."""
	default = frappe.db.get_value(
		"Item Default", {"parent": row.item_code, "company": ctx.connection.company}, "income_account"
	)
	if default and row.get("income_account") and row.income_account != default:
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"Row {0} uses {1}, and QuickBooks posts the item to {2}, so post it in QuickBooks by hand."
			).format(row.idx, row.income_account, default),
		)


def tax_override(ctx, doc, side: str) -> tuple[dict, str | None]:
	"""(the fields of the override, the QBO tax code). No tax rows: no override. A tax with no QBO
	mapping holds the document in review (D21, P7-S22)."""
	# Each tax row, also a row of 0: a zero-rated or exempt template keeps its own code, which goes
	# on the VAT or GST return (round 3 of phase 8).
	# A row of 0 stays only on a tax account: a charge row of 0 is no tax (phase 8 follow-up 2). The
	# US code is TAX or NON, so there a row of 0 carries nothing (SPEC 5.5).
	taxes = [
		row
		for row in doc.get("taxes") or []
		if money(row.tax_amount) or (not ctx.us and is_tax_account(row.account_head))
	]
	if not taxes:
		# Outside the US QBO needs GlobalTaxCalculation; a document with no tax has none (SPEC 5.5).
		return ({} if ctx.us else {"GlobalTaxCalculation": "NotApplicable"}), None
	if any(row.get("included_in_print_rate") for row in taxes):
		# The row amounts already hold the tax: QBO would add it a second time (round 2).
		raise OutboundReview(
			UNSUPPORTED,
			_("The tax is included in the item rates, so post the document in QuickBooks by hand."),
		)
	for row in taxes:
		# A shipping or other charge row is not a tax: QBO would post it to sales tax payable.
		if money(row.tax_amount) and not is_tax_account(row.account_head):
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"The charge {0} on the account {1} is not a tax, so post the document in QuickBooks by hand."
				).format(row.description or row.idx, row.account_head),
			)
	tax_map = tax_map_of(ctx, doc, side, taxes)
	if not tax_map:
		raise OutboundReview(
			TAX_NOT_MAPPED,
			_("The tax {0} has no QuickBooks tax code, so map it in the Map taxes step.").format(
				doc.get("taxes_and_charges") or taxes[0].account_head
			),
		)
	total = abs(money(sum(flt(row.tax_amount) for row in taxes)))
	detail = {"TxnTaxCodeRef": {"value": tax_map.qbo_tax_code_id}, "TotalTax": total}
	if ctx.us:
		return {"TxnTaxDetail": detail}, tax_map.qbo_tax_code_id
	detail["TaxLine"] = rate_lines(tax_map, taxes, side, doc)
	return {"TxnTaxDetail": detail, "GlobalTaxCalculation": "TaxExcluded"}, tax_map.qbo_tax_code_id


def is_tax_account(account: str) -> bool:
	return frappe.get_cached_value("Account", account, "account_type") == "Tax"


def tax_map_of(ctx, doc, side: str, taxes: list):
	"""The Mapped tax map row of the document's tax template, else of the account of its one row."""
	fields = ["name", "qbo_tax_code_id", "qbo_rates", "tax_account", "sales_template", "purchase_template"]
	base = {"connection": ctx.connection.name, "status": "Mapped"}
	template = doc.get("taxes_and_charges")
	if template:
		found = frappe.db.get_value(
			"QuickBooks Tax Map", {**base, SIDES[side]: template}, fields, as_dict=True
		)
		if found:
			return found
	# The heads of the rows that carry tax (phase 8 follow-up 1).
	heads = {row.account_head for row in taxes}
	if len(heads) == 1:
		return frappe.db.get_value(
			"QuickBooks Tax Map", {**base, "tax_account": heads.pop()}, fields, as_dict=True
		)
	return None


def rate_lines(tax_map, taxes, side: str, doc) -> list[dict]:
	"""Each tax line of the code (SPEC 5.5), with the QBO rate of each tax row (region_tax.rate_of)."""
	from quickbooks_integration.mappers.outbound.region_tax import rate_of

	field = "sales_template" if side == "Sales" else "purchase_template"
	lines = []
	for row, rate in zip(taxes, rate_of(tax_map, taxes, side, field, doc), strict=True):
		lines.append(
			{
				"Amount": abs(money(row.tax_amount)),
				"DetailType": "TaxLineDetail",
				"TaxLineDetail": {
					"TaxRateRef": {"value": rate["id"]},
					"PercentBased": True,
					"TaxPercent": flt(rate.get("rate") or row.rate),
					"NetAmountTaxable": abs(money(doc.net_total)),
				},
			}
		)
	return lines


def account_line(ctx, account: str, amount: float, description: str | None = None) -> dict:
	return {
		"DetailType": ACCOUNT_EXPENSE,
		"Amount": abs(money(amount)),
		"Description": (description or "")[:4000],
		ACCOUNT_EXPENSE: {"AccountRef": account_ref(ctx, account)},
	}
