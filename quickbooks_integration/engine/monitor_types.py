"""Plain words for the QuickBooks entity of a row, and the amount of its document (Phase 12, W8).

The sync page shows "Invoice" or "Supplier", never a raw QuickBooks entity name (P12-S07).
"""

import re

import frappe
from frappe import _

# The entity of each row in the words of a bookkeeper. Two entities can share one word.
TYPE_LABELS = {
	"Invoice": "Invoice",
	"SalesReceipt": "Sales receipt",
	"CreditMemo": "Credit note",
	"RefundReceipt": "Refund",
	"Payment": "Payment received",
	"Estimate": "Quote",
	"Bill": "Bill",
	"VendorCredit": "Supplier credit",
	"BillPayment": "Bill payment",
	"Purchase": "Expense",
	"PurchaseOrder": "Purchase order",
	"JournalEntry": "Journal entry",
	"Deposit": "Deposit",
	"Transfer": "Transfer",
	"CreditCardPayment": "Credit card payment",
	"InventoryAdjustment": "Stock adjustment",
	"Customer": "Customer",
	"Vendor": "Supplier",
	"Employee": "Employee",
	"Item": "Item",
	"Account": "Account",
	"TaxCode": "Tax code",
	"TaxRate": "Tax rate",
	"TaxAgency": "Tax agency",
	"Class": "Class",
	"Department": "Location",
	"Term": "Payment term",
	"PaymentMethod": "Payment method",
	"Budget": "Budget",
	"RecurringTransaction": "Recurring document",
	"Attachable": "Attachment",
}
# The amount and the currency field of each document type that has an amount.
AMOUNT_FIELDS = {
	"Sales Invoice": ("grand_total", "currency"),
	"Purchase Invoice": ("grand_total", "currency"),
	"Quotation": ("grand_total", "currency"),
	"Sales Order": ("grand_total", "currency"),
	"Purchase Order": ("grand_total", "currency"),
	"Payment Entry": ("paid_amount", "paid_from_account_currency"),
	"Journal Entry": ("total_debit", None),
}


def words_of(entity: str) -> str:
	"""An entity with no entry: its words, for example "RecurringTransaction" as "Recurring transaction"."""
	parts = re.findall(r"[A-Z][a-z]*|[a-z]+|\d+", entity or "")
	return " ".join(parts).capitalize() if parts else (entity or "")


def type_label(entity: str | None) -> str:
	english = TYPE_LABELS.get(entity) or words_of(entity or "")
	return _(english)


def erpnext_type(entity: str | None) -> str | None:
	"""The ERPNext DocType that a QuickBooks entity maps to, from the mapper registry."""
	from quickbooks_integration.engine.registry import registry

	entry = registry.get(entity) if entity else None
	return entry.doctype if entry else None


def record_type(row) -> str:
	"""The Record column (owner decision of 14 Dec 2026): always the ERPNext DocType, the one of the
	row's document, or the one that its QuickBooks entity maps to. The QuickBooks words go to the
	tooltip."""
	doctype = row.get("document_type") or erpnext_type(row.get("qbo_entity"))
	return _(doctype) if doctype else type_label(row.get("qbo_entity"))


def type_options() -> list[dict]:
	"""The choices of the Type filter: the ERPNext DocTypes of the entities, as the Record column."""
	doctypes = {erpnext_type(entity) for entity in TYPE_LABELS} - {None}
	return [{"value": doctype, "label": _(doctype)} for doctype in sorted(doctypes)]


def entities_of(label: str) -> list[str]:
	"""The entities of a Type: those that map to the DocType, or, for an old link, those with the
	QuickBooks words."""
	by_doctype = [entity for entity in TYPE_LABELS if erpnext_type(entity) == label]
	return by_doctype or [entity for entity, words in TYPE_LABELS.items() if words == label]


def add_labels(rows: list) -> None:
	"""The name a person reads for a row's document: the file name of an attachment, not its ID."""
	files = [
		row.document_name for row in rows if row.get("document_type") == "File" and row.get("document_name")
	]
	# get_list applies the rules of each file (private files, the attached document) (round 3).
	names = (
		dict(
			frappe.get_list(
				"File", filters={"name": ("in", files)}, fields=["name", "file_name"], as_list=True
			)
		)
		if files
		else {}
	)
	for row in rows:
		row["document_label"] = names.get(row.get("document_name")) or row.get("document_name")


def add_amounts(rows: list) -> None:
	"""Add the amount and the currency of each row's document: one read for each document type of
	the page, with the user's permission. A row with no readable document has no amount."""
	by_type = {}
	for row in rows:
		if row.get("document_type") in AMOUNT_FIELDS and row.get("document_name"):
			by_type.setdefault(row.document_type, []).append(row.document_name)
	values = {}
	for doctype, names in by_type.items():
		if not frappe.has_permission(doctype, "read"):
			continue
		amount, currency = AMOUNT_FIELDS[doctype]
		fields = ["name", amount, "company"] + ([currency] if currency else [])
		for found in frappe.get_list(doctype, filters={"name": ("in", names)}, fields=fields):
			values[(doctype, found.name)] = (
				found.get(amount),
				found.get(currency) if currency else None,
				found.company,
			)
	currencies = {}
	for row in rows:
		amount, currency, company = values.get(
			(row.get("document_type"), row.get("document_name")), (None, None, None)
		)
		if company and not currency:
			if company not in currencies:
				currencies[company] = frappe.get_cached_value("Company", company, "default_currency")
			currency = currencies[company]
		row["amount"], row["currency"] = amount, currency
