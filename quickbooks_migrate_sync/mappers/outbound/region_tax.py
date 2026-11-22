"""The tax of an outbound document outside the US (SPEC 5.5, 7.6, D21, D35; round 1 of phase 8).

Each line has a real QBO tax code: the code mapped to the row's Item Tax Template, else the code of
the document, else the mapped "no tax" code that the region module names. Each tax row of the
override names its QBO rate: by its place in the mapped template, or by its account when one rate
of the code uses that account. A case that the app cannot decide goes to review.
"""

import frappe
from frappe import _

from quickbooks_migrate_sync.mappers.outbound.refs import TAX_NOT_MAPPED, OutboundReview


def line_code(ctx, row, doc_code: str | None, taxed: bool = True) -> str:
	"""The code of one line. A document with no tax: the no-tax code on each line. A taxed
	document: its code on each line. A row whose Item Tax Template has no QBO code, or another code
	than the document, goes to review: the override of one code cannot carry the tax of two codes
	(SPEC 5.5, D19, round 2 of phase 8)."""
	if not taxed:
		return no_tax_code(ctx, row)
	if row.get("item_tax_template"):
		code = frappe.db.get_value(
			"QuickBooks Tax Map",
			{
				"connection": ctx.connection.name,
				"item_tax_template": row.item_tax_template,
				"status": "Mapped",
			},
			"qbo_tax_code_id",
		)
		if not code:
			raise OutboundReview(
				TAX_NOT_MAPPED,
				_("The item tax template {0} of row {1} has no QuickBooks tax code, so map it.").format(
					row.item_tax_template, row.idx
				),
			)
		if code != doc_code:
			raise OutboundReview(
				TAX_NOT_MAPPED,
				_("The document has more than one QuickBooks tax code, so post it in QuickBooks by hand."),
			)
	if doc_code:
		return doc_code
	return no_tax_code(ctx, row)


def no_tax_code(ctx, row) -> str:
	from quickbooks_migrate_sync.regions.base import region_of

	for name in region_of(ctx.connection).no_tax_names:
		code = frappe.db.get_value(
			"QuickBooks Tax Map",
			{"connection": ctx.connection.name, "qbo_tax_code_name": name, "status": "Mapped"},
			"qbo_tax_code_id",
		)
		if code:
			return code
	raise OutboundReview(
		TAX_NOT_MAPPED,
		_(
			"Row {0} has no tax, and QuickBooks needs a tax code on each line, so map a code with no tax."
		).format(row.idx),
	)


def rate_of(tax_map, taxes, side: str, field: str, doc) -> list[dict]:
	"""The QBO rate of each tax row, in the order of the rows."""
	from quickbooks_migrate_sync.mappers.transactions.tax import rate_accounts

	# A rate with no stored account (Generic builds no template) takes the account of its template
	# row, as the inbound side does (phase 8 follow-up 3).
	accounts = rate_accounts(tax_map, side)
	rates = [
		{**r, "account": r.get("account") or accounts.get(r.get("id"))}
		for r in frappe.parse_json(tax_map.qbo_rates or "[]")
		if r.get("side") == side
	]
	if (
		doc.get("taxes_and_charges")
		and doc.taxes_and_charges == tax_map.get(field)
		and len(rates) == len(taxes)
		and all(r.get("account") == row.account_head for r, row in zip(rates, taxes, strict=True))
	):
		# The template has one row for each rate, in the order of the rates, on its account.
		return rates
	found = []
	for row in taxes:
		matches = [r for r in rates if r.get("account") == row.account_head]
		if len(matches) != 1:
			raise OutboundReview(
				TAX_NOT_MAPPED,
				_(
					"The tax row {0} matches {1} QuickBooks rates, so post the document in QuickBooks by hand."
				).format(row.idx, len(matches)),
			)
		found.append(matches[0])
	return found
