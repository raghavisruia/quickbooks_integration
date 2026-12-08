"""ERPNext Journal Entries and Stock Reconciliations to QBO (SPEC 6.2, outbound).

A Stock Reconciliation becomes an InventoryAdjustment of quantities, in the US only. QBO keeps one
location and adjusts the quantity, not the value (SPEC 5.5, 6.3).
"""

from frappe import _
from frappe.utils import flt

from quickbooks_integration.mappers.outbound.refs import (
	REGION_LIMIT,
	UNSUPPORTED,
	OutboundReview,
	base_fields,
	money,
)

PARTY_TYPES = {"Customer": "Customer", "Supplier": "Vendor", "Employee": "Employee"}


def journal_entry(ctx, doc) -> dict:
	if doc.get("multi_currency"):
		raise OutboundReview(
			UNSUPPORTED, _("The journal entry uses more than one currency, so post it in QuickBooks by hand.")
		)
	lines = []
	for row in doc.accounts:
		# The company currency amounts: a single-currency entry has them on each row.
		side = "Debit" if money(row.debit) else "Credit"
		amount = row.debit if side == "Debit" else row.credit
		if not money(amount):
			continue
		detail = {"PostingType": side, "AccountRef": ctx.ref("Account", row.account)}
		if row.get("party_type") and row.get("party"):
			if row.party_type not in PARTY_TYPES:
				raise OutboundReview(
					UNSUPPORTED,
					_(
						"Row {0} has a party of type {1}, which QuickBooks does not take, so post the entry in QuickBooks by hand."
					).format(row.idx, _(row.party_type)),
				)
			detail["Entity"] = {
				"Type": PARTY_TYPES[row.party_type],
				"EntityRef": ctx.ref(row.party_type, row.party),
			}
		lines.append(
			{
				"DetailType": "JournalEntryLineDetail",
				"Amount": abs(money(amount)),
				"Description": (row.get("user_remark") or "")[:4000],
				"JournalEntryLineDetail": detail,
			}
		)
	return {**base_fields(ctx, doc), "Line": lines}


def inventory_adjustment(ctx, doc) -> dict:
	if not ctx.us:
		raise OutboundReview(
			REGION_LIMIT,
			_("QuickBooks keeps inventory adjustments only for US companies, so post this one by hand."),
		)
	lines = []
	for row in doc.items:
		if ctx.connection.default_warehouse and row.warehouse != ctx.connection.default_warehouse:
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"Row {0} uses the warehouse {1}, and QuickBooks keeps one location, so post the change in QuickBooks by hand."
				).format(row.idx, row.warehouse),
			)
		if money(row.valuation_rate) != money(row.current_valuation_rate) and flt(row.current_qty):
			# QBO adjusts the quantity at its own cost, so a new rate would move the stock value apart.
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"Row {0} changes the valuation rate, and QuickBooks adjusts only the quantity, so post the change in QuickBooks by hand."
				).format(row.idx),
			)
		change = flt(row.qty) - flt(row.current_qty)
		if not change:
			if money(row.amount_difference):
				raise OutboundReview(
					UNSUPPORTED,
					_(
						"Row {0} changes only the value, and QuickBooks adjusts only the quantity, so post the change in QuickBooks by hand."
					).format(row.idx),
				)
			continue
		lines.append(
			{
				"DetailType": "ItemAdjustmentLineDetail",
				"ItemAdjustmentLineDetail": {"ItemRef": ctx.ref("Item", row.item_code), "QtyDiff": change},
			}
		)
	return {
		**base_fields(ctx, doc),
		"AdjustAccountRef": ctx.ref("Account", doc.expense_account),
		"Line": lines,
	}


def stock_entry(ctx, doc) -> dict:
	"""A Material Issue (US) is a negative quantity adjustment on the account of its rows. QBO
	adjusts at its own cost, so a Material Receipt at a rate goes to review (round 2 of phase 7)."""
	if not ctx.us:
		raise OutboundReview(
			REGION_LIMIT,
			_("QuickBooks keeps inventory adjustments only for US companies, so post this one by hand."),
		)
	if doc.purpose != "Material Issue" or len({row.expense_account for row in doc.items}) > 1:
		# QBO adjusts at its own cost on one account, so a receipt at a rate, or rows on more than
		# one account, would move the stock value apart (round 2 of phase 7).
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"QuickBooks adjusts only the quantity on one account, so post this stock entry in QuickBooks by hand."
			),
		)
	lines = []
	for row in doc.items:
		warehouse = row.s_warehouse
		if ctx.connection.default_warehouse and warehouse != ctx.connection.default_warehouse:
			raise OutboundReview(
				UNSUPPORTED,
				_(
					"Row {0} uses the warehouse {1}, and QuickBooks keeps one location, so post the change in QuickBooks by hand."
				).format(row.idx, warehouse),
			)
		lines.append(
			{
				"DetailType": "ItemAdjustmentLineDetail",
				"ItemAdjustmentLineDetail": {
					"ItemRef": ctx.ref("Item", row.item_code),
					"QtyDiff": -flt(row.transfer_qty or row.qty),
				},
			}
		)
	account = doc.items[0].expense_account if doc.items else None
	return {**base_fields(ctx, doc), "AdjustAccountRef": ctx.ref("Account", account), "Line": lines}


BUILDERS = {"JournalEntry": journal_entry, "InventoryAdjustment": inventory_adjustment}
