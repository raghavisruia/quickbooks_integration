"""Open invoices and bills as opening invoices (SPEC 7.5 step 6, D10, D25, P4-S03, P4-S04, P4-S07).

Each "Invoice" row of the aged receivable report and each "Bill" row of the aged payable report
as of the opening date becomes an opening invoice. It has the QBO number (as its name when that
name is free), posting date, due date, item lines, quantity, and currency. The lines post to the
temporary opening account and the invoice does not update stock. The open balance on the opening
date decides the total: a balance line adds the tax, and a discount reduces a part-paid invoice.
A record that cannot post goes to review with its amount (D19).
"""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.engine.mapper import mark_inbound
from quickbooks_migrate_sync.engine.review import send_to_review
from quickbooks_migrate_sync.migrate.opening_base import amounts, money, party_of, review_detail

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


def run(ctx, kind: str, max_records: int | None = None) -> list[str]:
	"""Post the open invoices or bills. With `max_records`, stop after that many records were
	handled (posted or sent to review) and set `ctx.more`, so the chain queues the next slice."""
	aging_key, aging_type, entity, doctype, party_entity, party_type = KINDS[kind][:6]
	sign = 1 if aging_key == "receivable" else -1
	records = {r["Id"]: r for r in ctx.data[kind]}
	made, handled = [], 0
	for row in ctx.data[aging_key]:
		if row["type"] != aging_type or money(row["open_balance"]) <= 0:
			continue
		existing = record_map.find(ctx.connection.name, entity, row["type_id"])
		if existing and existing.status in ("Synced", "In Review"):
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
			frappe.db.rollback(save_point="qbo_opening_invoice")
			reason = f"{type(e).__name__}: {frappe.utils.strip_html(str(e))}"[:300]
			# The amount in review is in the home currency, with a debit as a positive value.
			detail = review_detail(
				ctx, party_entity, party_type, row.get("party_id"), sign * row["open_balance"]
			)
			summary = _("Opening {0} {1} could not post: {2}").format(
				entity, row.get("number") or row["type_id"], reason
			)
			send_to_review(ctx.connection.name, entity, row["type_id"], summary, row["open_balance"], detail)
			record_map.store(ctx.connection.name, entity, record, "In Review", reason=reason)
	return made


def post(ctx, record: dict, row: dict, kind: tuple) -> str:
	"""Insert the draft, set the total to the open balance from ERPNext's own totals, then submit."""
	doctype, party_entity, party_field, account_field = kind[3], kind[4], kind[6], kind[7]
	currency = (record.get("CurrencyRef") or {}).get("value") or ctx.currency
	_home, balance, rate = amounts(ctx, row, currency, flt(record.get("ExchangeRate")))
	values = header(ctx, record, row, doctype, party_entity, party_field, currency, rate)
	doc = frappe.get_doc(values | {"items": lines(ctx, record, account_field)})
	if not doc.items:
		doc.append("items", balance_line(ctx, account_field, balance))
	mark_inbound(doc)
	doc.flags.dont_auto_add_taxes = True
	name = record.get("DocNumber")
	from quickbooks_migrate_sync.integrations.taxjar import inbound

	with inbound(doc):
		doc.insert(set_name=name if name and not frappe.db.exists(doctype, name) else None)
	# The balance is in the invoice currency, so it compares with the grand total in that currency.
	difference = money(balance - flt(doc.grand_total))
	if difference > 0:
		doc.append("items", balance_line(ctx, account_field, difference))
	elif difference < 0:
		doc.apply_discount_on = "Grand Total"
		doc.discount_amount = -difference
	with inbound(doc):
		if difference:
			doc.save()
		doc.submit()
	return doc.name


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
