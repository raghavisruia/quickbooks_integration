"""Open invoices and bills as opening invoices (SPEC 7.5 step 6, D10, D25, P4-S03, P4-S04, P4-S07).

Each "Invoice" row of the aged receivable report and each "Bill" row of the aged payable report
as of the opening date becomes an opening invoice. It has the QBO number (as its name when that
name is free), posting date, due date, item lines, quantity, and currency. The lines post to the
temporary opening account and the invoice does not update stock. The open balance on the opening
date decides the total: a balance line adds the tax, and a discount reduces a part-paid invoice.
A record that cannot post goes to review with its amount (D19).
"""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import mark_inbound
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.migrate.opening_base import amounts, log_fault, money, party_of, review_detail

KINDS = {
	# kind: (aging key, aging type, QBO entity, doctype, party entity, party type, party field, account field)
	"invoices": (
		"receivable",
		"Invoice",
		"Invoice",
		"Sales Invoice",
		"Customer",
		"Customer",
		"customer",
		"income_account",
	),
	"bills": (
		"payable",
		"Bill",
		"Bill",
		"Purchase Invoice",
		"Vendor",
		"Supplier",
		"supplier",
		"expense_account",
	),
}
ITEM_DETAILS = ("SalesItemLineDetail", "ItemBasedExpenseLineDetail")


@contextmanager
def round_off_for_opening(company: str):
	"""An open invoice in a second currency can have a cent of difference after the exchange rate.
	ERPNext posts that cent of an opening entry only to the company account "Round Off for
	Opening". While the step runs, an empty field takes the company's round-off account; then it is
	empty again (round 1 of phase 8)."""
	empty = not frappe.db.get_value("Company", company, "round_off_for_opening")
	account = frappe.db.get_value("Company", company, "round_off_account")
	if empty and account:
		frappe.db.set_value("Company", company, "round_off_for_opening", account)
	try:
		yield
	finally:
		if empty and account:
			frappe.db.set_value("Company", company, "round_off_for_opening", None)


def run(ctx, kind: str, max_records: int | None = None) -> list[str]:
	"""Post the open invoices or bills. With `max_records`, stop after that many records were
	handled (posted or sent to review) and set `ctx.more`, so the chain queues the next slice."""
	with round_off_for_opening(ctx.company):
		return post_all(ctx, kind, max_records)


def opening_done(row) -> bool:
	"""A row that needs no work: in review, or Synced while its document still exists. A Synced row
	whose document was deleted posts again (OI-23), as the history step does (inbound.held)."""
	return bool(row and row.status == "In Review") or record_map.posted(row)


def post_all(ctx, kind: str, max_records: int | None = None) -> list[str]:
	aging_key, aging_type, entity, doctype, party_entity, party_type = KINDS[kind][:6]
	sign = 1 if aging_key == "receivable" else -1
	records = {r["Id"]: r for r in ctx.data[kind]}
	made, handled = [], 0
	for row in ctx.data[aging_key]:
		if row["type"] != aging_type or money(row["open_balance"]) <= 0:
			continue
		existing = record_map.find(ctx.connection.name, entity, row["type_id"])
		if opening_done(existing):
			continue
		if max_records is not None and handled >= max_records:
			ctx.more = True
			break
		handled += 1
		record = records.get(row["type_id"]) or {
			"Id": row["type_id"],
			"DocNumber": row.get("number"),
			"TxnDate": row.get("date"),
			"DueDate": row.get("due_date"),
			"Line": [],
		}
		frappe.db.savepoint("qbo_opening_invoice")
		try:
			name = post(ctx, record, row, KINDS[kind])
			record_map.store(
				ctx.connection.name, entity, record, "Synced", doctype, name, _("Opening invoice.")
			)
			made.append(name)
		except Exception as e:
			# A fault of the app, not of the record, keeps its traceback (phase 10 review).
			log_fault(e)
			frappe.db.rollback(save_point="qbo_opening_invoice")
			reason = failure_reason(e)[:300]
			# The amount in review is in the home currency, with a debit as a positive value.
			detail = review_detail(
				ctx, party_entity, party_type, row.get("party_id"), sign * row["open_balance"]
			)
			summary = _("Opening {0} {1} could not post: {2}").format(
				type_label(entity).lower(), row.get("number") or row["type_id"], reason
			)
			send_to_review(ctx.connection.name, entity, row["type_id"], summary, row["open_balance"], detail)
			record_map.store(ctx.connection.name, entity, record, "In Review", reason=reason)
	return made


def post(ctx, record: dict, row: dict, kind: tuple) -> str:
	"""Insert the draft, set the total to the open balance from ERPNext's own totals, then submit."""
	doctype, party_entity, party_field, account_field = kind[3], kind[4], kind[6], kind[7]
	currency = (record.get("CurrencyRef") or {}).get("value") or ctx.currency
	home, balance, rate = amounts(ctx, row, currency, flt(record.get("ExchangeRate")))
	values = header(ctx, record, row, doctype, party_entity, party_field, currency, rate)
	# An open invoice keeps its own date, which can be in a year before the opening date.
	from quickbooks_integration.setup.fiscal_years import ensure_year_for

	ensure_year_for(ctx.connection, values["posting_date"])
	if currency != ctx.currency:
		# A balance in a second currency (phase 8, GB) posts on the party account of that currency.
		# The rows keep their lines (D10); the cent that the exchange rate leaves goes to the round
		# off account of the company (round_off_for_opening).
		values.update(party_account_of(ctx, doctype, currency))
	doc = frappe.get_doc(values | {"items": lines(ctx, record, account_field)})
	if not doc.items:
		doc.append("items", balance_line(ctx, account_field, balance))
	mark_inbound(doc)
	doc.flags.dont_auto_add_taxes = True
	name = record.get("DocNumber")
	from quickbooks_integration.integrations.taxjar import inbound
	from quickbooks_integration.mappers.transactions.retired_items import allow_retired_items

	with inbound(doc), allow_retired_items(doc):
		doc.insert(set_name=name if name and not frappe.db.exists(doctype, name) else None)
	# The balance is in the invoice currency, so it compares with the grand total in that currency.
	difference = money(balance - flt(doc.grand_total))
	if difference > 0:
		doc.append("items", balance_line(ctx, account_field, difference))
	elif difference < 0:
		doc.apply_discount_on = "Grand Total"
		doc.discount_amount = -difference
	if currency != ctx.currency:
		doc.calculate_taxes_and_totals()
		fit_rate(doc, home)
	with inbound(doc), allow_retired_items(doc):
		if difference or currency != ctx.currency:
			doc.save()
		doc.submit()
	return doc.name


def fit_rate(doc, home: float) -> None:
	"""ERPNext sums the rounded base amount of each row, so the base total can miss the QBO home
	amount by a cent. A rate within a few millionths of a percent of the QBO rate makes the rows sum
	to the home amount exactly (round 1 of phase 8, D10 keeps the lines)."""
	# The net amount of each row: a part-paid invoice has a discount (round 2 of phase 8).
	amounts = [flt(row.net_amount) for row in doc.items]
	start = flt(doc.conversion_rate, 9)
	for step in range(0, 4000):
		for rate in (start + step * 1e-9, start - step * 1e-9):
			rate = flt(rate, 9)
			if money(sum(money(a * rate) for a in amounts)) == money(home):
				doc.conversion_rate = doc.plc_conversion_rate = rate
				return
	# No msgprint: the loop of the step sends the invoice to review (round 3 of phase 8).
	raise frappe.ValidationError(
		_(
			"No exchange rate gives the QuickBooks home amount {0} on the rows, so post the invoice by hand."
		).format(home)
	)


def party_account_of(ctx, doctype: str, currency: str) -> dict:
	"""The A/R (or A/P) account that QBO keeps for this currency, from the mapped QBO accounts. With
	none, the invoice uses the company default account, which ERPNext accepts for any currency; R2
	shows a difference on that account (round 1 of phase 8)."""
	from quickbooks_integration.migrate.opening_differences import accounts_of_type

	field, account_type = (
		("credit_to", "Payable") if doctype == "Purchase Invoice" else ("debit_to", "Receivable")
	)
	for _qbo_id, account in accounts_of_type(ctx, account_type):
		if frappe.get_cached_value("Account", account, "account_currency") == currency:
			return {field: account}
	return {}


def header(
	ctx,
	record: dict,
	row: dict,
	doctype: str,
	party_entity: str,
	party_field: str,
	currency: str,
	rate: float,
) -> dict:
	price_field, setting = (
		("buying_price_list", ("Buying Settings", "buying_price_list", "Standard Buying"))
		if doctype == "Purchase Invoice"
		else ("selling_price_list", ("Selling Settings", "selling_price_list", "Standard Selling"))
	)
	doc = {
		"doctype": doctype,
		"company": ctx.company,
		party_field: party_of(ctx, party_entity, row.get("party_id")),
		"is_opening": "Yes",
		"set_posting_time": 1,
		"posting_date": record.get("TxnDate") or row.get("date"),
		"due_date": record.get("DueDate") or row.get("due_date") or record.get("TxnDate"),
		"currency": currency,
		"conversion_rate": rate,
		price_field: frappe.db.get_single_value(setting[0], setting[1]) or setting[2],
		"price_list_currency": currency,
		"plc_conversion_rate": rate,
		"ignore_pricing_rule": 1,
		# The QBO balance is exact: no rounding, and the taxes are in the balance already.
		"disable_rounded_total": 1,
		"qbo_connection": ctx.connection.name,
		"qbo_id": record["Id"],
		"qbo_doc_number": record.get("DocNumber"),
	}
	if doctype == "Purchase Invoice":
		doc.update({"bill_no": record.get("DocNumber"), "bill_date": record.get("TxnDate")})
	return doc


def lines(ctx, record: dict, account_field: str) -> list[dict]:
	qbo_lines = [line for line in record.get("Line") or [] if line.get("DetailType") in ITEM_DETAILS]
	items = [line_row(ctx, line, account_field) for line in qbo_lines]
	seen = {}
	for item in items:
		key = (item.get("item_code"), item["description"])
		seen[key] = seen.get(key, 0) + 1
	for item, line in zip(items, qbo_lines, strict=True):
		if seen[(item.get("item_code"), item["description"])] > 1:
			# ERPNext refuses two rows with the same item and description.
			item["description"] = _("{0} (QuickBooks line {1})").format(
				item["description"] or item.get("item_code"), line.get("LineNum") or line.get("Id")
			)
	return items


def line_row(ctx, line: dict, account_field: str) -> dict:
	detail = line.get(line["DetailType"]) or {}
	qty = flt(detail.get("Qty")) or 1
	amount = flt(line.get("Amount"))
	if not detail.get("ItemRef"):
		# A billable expense markup line has an account and no item (recorded in GB, phase 8).
		name = (
			line.get("Description") or _("QuickBooks line {0}").format(line.get("LineNum") or line.get("Id"))
		)[:140]
		return {
			"item_name": name,
			"description": name,
			"qty": 1,
			"rate": amount,
			"uom": "Nos",
			"conversion_factor": 1,
			account_field: ctx.temp_account,
			"cost_center": ctx.cost_center,
		}
	item = ctx.require("Item", (detail.get("ItemRef") or {}).get("value"))
	rate = flt(detail.get("UnitPrice")) or money(amount / qty)
	description = line.get("Description") or item
	row = {
		"description": description,
		"qty": qty,
		"rate": rate,
		account_field: ctx.temp_account,
		"cost_center": ctx.cost_center,
	}
	disabled, uom = frappe.get_cached_value("Item", item, ["disabled", "stock_uom"])
	if disabled:
		# A disabled item cannot be on an invoice. The line keeps its name and amount.
		return row | {"item_name": item, "uom": "Nos", "conversion_factor": 1, "qty": 1, "rate": amount}
	if qty != int(qty) and frappe.get_cached_value("UOM", uom, "must_be_whole_number"):
		# A shared item with a whole-number unit cannot take 3.5. The line keeps the amount.
		row.update(
			{"description": _("{0} ({1} at {2})").format(description, qty, rate), "qty": 1, "rate": amount}
		)
	return row | {"item_code": item}


def balance_line(ctx, account_field: str, amount: float) -> dict:
	return {
		"item_name": _("QuickBooks balance adjustment"),
		"description": _("Brings the total to the open QuickBooks balance."),
		"qty": 1,
		"rate": amount,
		"uom": "Nos",
		"conversion_factor": 1,
		account_field: ctx.temp_account,
		"cost_center": ctx.cost_center,
	}
