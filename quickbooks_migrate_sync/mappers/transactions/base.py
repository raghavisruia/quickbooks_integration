"""Shared parts of the inbound transaction mappers (SPEC 6.2, 6.3, D19 to D21, D25, D26).

A transaction mapper builds one ERPNext document from one QBO record and submits it. A case
that ERPNext cannot represent raises ReviewNeeded: the engine rolls back the savepoint and opens
a review item, so no document posts automatically (D19).
"""

import frappe
from frappe import _, scrub
from frappe.utils import flt, getdate

from quickbooks_migrate_sync.engine.mapper import mark_inbound, ref_value

UNSUPPORTED = "Unsupported Structure"
TAX_NOT_MAPPED = "Tax Not Mapped"
TOTAL_MISMATCH = "Total Mismatch"
SALES_DETAIL = "SalesItemLineDetail"
ITEM_EXPENSE = "ItemBasedExpenseLineDetail"
ACCOUNT_EXPENSE = "AccountBasedExpenseLineDetail"
# Lines that carry no amount of their own.
SKIPPED_DETAILS = ("SubTotalLineDetail", "DescriptionOnly")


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


def ledger_account(ctx, ref) -> str:
	"""The ERPNext ledger account of a QBO account reference that must exist. A QBO parent account
	with a balance of its own is an ERPNext group, so its postings go to its ledger child."""
	from quickbooks_migrate_sync.mappers.masters.account import ledger_for

	name = ctx.require("Account", ref)
	if not name:
		frappe.throw(_("A QuickBooks line has no account."), title=_("Account Missing"))
	return ledger_for(name)


def ledger_lookup(ctx, ref) -> str | None:
	from quickbooks_migrate_sync.mappers.masters.account import ledger_for

	name = ctx.lookup("Account", ref)
	return ledger_for(name) if name else None


ACCOUNT_LINE_ITEM = "QuickBooks Account Line"


def account_line_item() -> str:
	"""ERPNext needs an item code on a purchase invoice line. A QBO account line has none, so it
	uses this one non-stock item, with the line's own expense account."""
	if not frappe.db.exists("Item", ACCOUNT_LINE_ITEM):
		doc = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ACCOUNT_LINE_ITEM,
				"item_name": ACCOUNT_LINE_ITEM,
				"item_group": frappe.db.get_single_value("Stock Settings", "item_group")
				or frappe.db.get_value("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 0,
				"is_purchase_item": 1,
				"include_item_in_manufacturing": 0,
			}
		)
		mark_inbound(doc)
		doc.insert()
	return ACCOUNT_LINE_ITEM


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
			_("The {0} {1} uses {2} in ERPNext, but the QuickBooks document uses {3}.").format(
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
	from quickbooks_migrate_sync.migrate.opening_stock import warehouse as opening_warehouse

	return opening_warehouse(ctx)


def is_stock_item(item: str | None) -> bool:
	return bool(item and frappe.get_cached_value("Item", item, "is_stock_item"))


def item_lines(ctx, record: dict, account_field: str, sign: int = 1) -> list[dict]:
	"""Item rows from the QBO lines. A sales line keeps its income account, a purchase line its
	expense account. A negative quantity on a line goes to review (SPEC 6.3)."""
	rows = []
	for line in record.get("Line") or []:
		detail_type = line.get("DetailType")
		if detail_type in SKIPPED_DETAILS:
			continue
		if detail_type == "GroupLineDetail":
			raise ReviewNeeded(UNSUPPORTED, _("A bundle line has no matching Product Bundle in ERPNext."))
		if detail_type in (SALES_DETAIL, ITEM_EXPENSE):
			rows.append(item_row(ctx, record, line, account_field, sign))
		elif detail_type == ACCOUNT_EXPENSE:
			rows.append(account_row(ctx, record, line, account_field, sign))
		elif detail_type == "DiscountLineDetail":
			continue
		else:
			raise ReviewNeeded(
				UNSUPPORTED, _("A line of the type {0} has no ERPNext mapping.").format(detail_type)
			)
	return rows


def item_row(ctx, record: dict, line: dict, account_field: str, sign: int) -> dict:
	detail = line.get(line["DetailType"]) or {}
	qty = flt(detail.get("Qty")) or 1
	if qty < 0:
		raise ReviewNeeded(
			UNSUPPORTED, _("A line has a negative quantity, which an ERPNext invoice cannot hold.")
		)
	amount = money(line.get("Amount"))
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
	return row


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


def check_closed_period(doc) -> None:
	"""SPEC 6.3: a change in a closed ERPNext period goes to review. ERPNext refuses a posting on or
	before the company's frozen date, on or before the end of the last Period Closing Voucher, and
	in an Accounting Period that is closed for the doctype."""
	if doc.doctype in NO_LEDGER:
		return
	date = getdate(doc.get("posting_date"))
	frozen = frappe.get_cached_value("Company", doc.company, "accounts_frozen_till_date")
	closed_until = frappe.get_all(
		"Period Closing Voucher",
		filters={"company": doc.company, "docstatus": 1},
		pluck="period_end_date",
		order_by="period_end_date desc",
		limit=1,
	)
	closed = frappe.db.sql(
		"""select ap.name from `tabAccounting Period` ap join `tabClosed Document` cd on cd.parent = ap.name
		where ap.company = %s and ap.disabled = 0 and cd.closed = 1 and cd.document_type = %s
		and %s between ap.start_date and ap.end_date""",
		(doc.company, doc.doctype, date),
	)
	if (frozen and date <= getdate(frozen)) or (closed_until and date <= getdate(closed_until[0])) or closed:
		raise ReviewNeeded(
			CLOSED_PERIOD,
			_("The date {0} is in a closed ERPNext period, so the document cannot post.").format(date),
		)


def free_document_name(doctype: str, number: str | None) -> str | None:
	"""D25: the QBO number when it is free, else the number with "-QB2", "-QB3", and so on. Frappe
	names an amendment "<name>-1", so a plain number suffix could clash with a later amendment."""
	if not number:
		return None
	if not frappe.db.exists(doctype, number):
		return number
	n = 2
	while frappe.db.exists(doctype, f"{number}-QB{n}"):
		n += 1
	return f"{number}-QB{n}"


def qbo_fields(ctx, record: dict) -> dict:
	return {
		"qbo_connection": ctx.connection.name,
		"qbo_id": record["Id"],
		"qbo_doc_number": record.get("DocNumber"),
		"qbo_sync_status": "Synced",
	}


def submit(
	doc_dict: dict,
	record: dict,
	qbo_total=None,
	total_field: str = "grand_total",
	sign: int = 1,
):
	"""Insert with the QBO number as the name (D25), compare the totals (D20), then submit."""
	doc = frappe.get_doc(doc_dict)
	check_closed_period(doc)
	mark_inbound(doc)
	doc.insert(set_name=free_document_name(doc.doctype, record.get("DocNumber")))
	if qbo_total is not None:
		erpnext_total = money(sign * flt(doc.get(total_field)))
		if abs(erpnext_total - money(qbo_total)) > 0.005:
			raise ReviewNeeded(
				TOTAL_MISMATCH,
				_("The ERPNext total {0} differs from the QuickBooks total {1}.").format(
					erpnext_total, money(qbo_total)
				),
				erpnext_total=erpnext_total,
			)
	doc.submit()
	return doc
