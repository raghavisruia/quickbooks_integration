"""ERPNext masters to QBO (SPEC 6.1, outbound). A new master is a create; a change is a sparse
update of the fields below. A masked tax ID is never written (SPEC 6.1)."""

import re

import frappe
from frappe import _
from frappe.utils import cint

from quickbooks_integration.mappers.outbound.refs import UNSUPPORTED, OutboundReview

# A QBO DisplayName has no colon, tab, or newline (SPEC 5.5).
NOT_IN_NAMES = re.compile(r"[:\t\n\r]")
ACCOUNT_TYPES = {
	"Bank": "Bank",
	"Cash": "Bank",
	"Receivable": "Accounts Receivable",
	"Payable": "Accounts Payable",
	"Fixed Asset": "Fixed Asset",
	"Cost of Goods Sold": "Cost of Goods Sold",
	"Equity": "Equity",
}
ROOT_TYPES = {
	"Asset": "Other Current Asset",
	"Liability": "Other Current Liability",
	"Equity": "Equity",
	"Income": "Income",
	"Expense": "Expense",
}
# The ERPNext field of a master and the QBO field that it fills. An update sends only the QBO fields
# whose ERPNext fields changed (round 2 of phase 7).
FIELD_KEYS = {
	"Customer": {"customer_name": "DisplayName", "disabled": "Active"},
	"Supplier": {"supplier_name": "DisplayName", "disabled": "Active"},
	"Item": {"item_name": "Name", "disabled": "Active"},
	"Account": {"account_name": "Name", "disabled": "Active"},
	"Payment Terms Template": {"template_name": "Name"},
	"Mode of Payment": {"mode_of_payment": "Name", "enabled": "Active"},
	"Cost Center": {"cost_center_name": "Name", "disabled": "Active"},
	"Employee": {
		"employee_name": "DisplayName",
		"first_name": "GivenName",
		"last_name": "FamilyName",
		"status": "Active",
	},
}
# The child tables of a master and the QBO fields that they fill (round 3 of phase 7).
CHILD_KEYS = {
	"Item": {"item_defaults": ("IncomeAccountRef", "ExpenseAccountRef")},
	"Payment Terms Template": {"terms": ("DueDays",)},
}
ENTITIES = {
	"Customer": "Customer",
	"Supplier": "Vendor",
	"Item": "Item",
	"Account": "Account",
	"Payment Terms Template": "Term",
	"Mode of Payment": "PaymentMethod",
	"Cost Center": "Class",
	"Employee": "Employee",
}


def display_name(value: str) -> str:
	return NOT_IN_NAMES.sub(" ", value or "").strip()[:500]


def home_currency_only(ctx, doc, field: str) -> None:
	"""SPEC 6.3: QBO makes a party or an account in the home currency and cannot change it later,
	so one in a second currency goes to review (phase 10 review)."""
	currency = doc.get(field)
	home = frappe.get_cached_value("Company", ctx.connection.company, "default_currency")
	if currency and currency != home:
		raise OutboundReview(
			UNSUPPORTED,
			_("{0} uses the second currency {1}, so make it in QuickBooks by hand.").format(
				doc.name, currency
			),
		)


def customer(ctx, doc) -> dict:
	if not ctx.update:
		home_currency_only(ctx, doc, "default_currency")
	return {"DisplayName": display_name(doc.customer_name), "Active": not cint(doc.disabled)}


def vendor(ctx, doc) -> dict:
	if not ctx.update:
		home_currency_only(ctx, doc, "default_currency")
	return {"DisplayName": display_name(doc.supplier_name), "Active": not cint(doc.disabled)}


def employee(ctx, doc) -> dict:
	return {
		"DisplayName": display_name(doc.employee_name),
		"GivenName": (doc.first_name or doc.employee_name)[:100],
		"FamilyName": (doc.last_name or "")[:100] or None,
		"Active": doc.status == "Active",
	}


def item(ctx, doc) -> dict:
	"""A stock item is an Inventory item (FIFO, D13); another item is a Service or NonInventory item."""
	defaults = (
		frappe.db.get_value(
			"Item Default",
			{"parent": doc.name, "company": ctx.connection.company},
			["income_account", "expense_account"],
			as_dict=True,
		)
		or frappe._dict()
	)
	company = frappe.get_cached_doc("Company", ctx.connection.company)
	income = defaults.income_account or company.default_income_account
	expense = defaults.expense_account or company.default_expense_account
	payload = {
		"Name": display_name(doc.item_name or doc.item_code)[:100],
		"Sku": doc.item_code[:100],
		"Active": not cint(doc.disabled),
		"IncomeAccountRef": ctx.ref("Account", income),
		"ExpenseAccountRef": ctx.ref("Account", expense),
	}
	if ctx.update:
		# The type and the stock fields go only with a create: a quantity on an update would change
		# the QBO stock (round 1 of phase 7).
		return payload
	if not cint(doc.is_stock_item):
		return {**payload, "Type": "Service" if not cint(doc.is_purchase_item) else "NonInventory"}
	return {
		**payload,
		"Type": "Inventory",
		"TrackQtyOnHand": True,
		"QtyOnHand": 0,
		"InvStartDate": inventory_start_date(ctx, doc),
		"AssetAccountRef": ctx.ref("Account", company.default_inventory_account),
	}


def inventory_start_date(ctx, doc) -> str:
	"""QBO refuses a stock document dated before the item's start date (error 6270), and it
	ignores a later change of that date through the API (tested 18 December 2026). So a new item
	starts on the first date that the sync can send: the history start, the opening or the cutover
	date of the connection, when it is earlier than the item's creation."""
	connection = ctx.connection
	dates = [
		str(d)[:10]
		for d in (
			connection.get("history_start_date"),
			connection.get("opening_date"),
			connection.get("cutover_date"),
			doc.creation,
		)
		if d
	]
	return min(dates)


def account(ctx, doc) -> dict:
	name = {"Name": display_name(doc.account_name)[:100], "Active": not cint(doc.disabled)}
	if ctx.update:
		# The QBO type is finer than the ERPNext root type, so an update keeps the QBO type.
		return name
	home_currency_only(ctx, doc, "account_currency")
	if cint(doc.is_group):
		# A QBO parent account is an ERPNext group; a new group has no QuickBooks form.
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"The account is a group, and the app sends no new group account, so make it in QuickBooks by hand."
			),
		)
	kind = account_kind(doc)
	if not kind:
		raise OutboundReview(
			UNSUPPORTED,
			_("QuickBooks has no account type for {0}, so make the account in QuickBooks by hand.").format(
				doc.account_type
			),
		)
	return {**name, "AccountType": kind}


def account_kind(doc) -> str | None:
	"""The QBO account type. A "Bank" account on the liability side is a credit card account."""
	if doc.account_type == "Bank" and doc.root_type == "Liability":
		return "Credit Card"
	return ACCOUNT_TYPES.get(doc.account_type) or ROOT_TYPES.get(doc.root_type)


def term(ctx, doc) -> dict:
	rows = doc.get("terms") or []
	days = cint(rows[0].credit_days) if rows else 0
	return {"Name": display_name(doc.template_name or doc.name)[:31], "DueDays": days}


def payment_method(ctx, doc) -> dict:
	kind = "CREDIT_CARD" if "card" in (doc.mode_of_payment or "").lower() else "NON_CREDIT_CARD"
	return {"Name": display_name(doc.mode_of_payment)[:31], "Type": kind, "Active": cint(doc.enabled) == 1}


def class_(ctx, doc) -> dict:
	if cint(doc.is_group) and not ctx.update:
		raise OutboundReview(
			UNSUPPORTED,
			_(
				"The cost center is a group, and the app sends no new group class, so make it in QuickBooks by hand."
			),
		)
	return {"Name": display_name(doc.cost_center_name)[:100], "Active": not cint(doc.disabled)}


BUILDERS = {
	"Customer": customer,
	"Vendor": vendor,
	"Item": item,
	"Account": account,
	"Term": term,
	"PaymentMethod": payment_method,
	"Class": class_,
	"Employee": employee,
}
