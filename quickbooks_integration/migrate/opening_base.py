"""Shared parts of the opening steps (SPEC 7.5 steps 5 to 8)."""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import mark_inbound
from quickbooks_integration.engine.monitor_types import type_label

# The record map entity of the opening documents that have no QBO record of their own.
OPENING_ENTITY = "Opening"


class OpeningContext:
	"""The connection, its company, the temporary opening account, and the record map lookups."""

	def __init__(self, connection, data: dict):
		self.connection = connection
		self.data = data
		self.company = connection.company
		self.opening_date = data["opening_date"]
		self.temp_account = connection.temporary_opening_account
		# A step that stops at its slice size sets this, so the chain queues the next slice.
		self.more = False
		if not self.temp_account:
			frappe.throw(
				_("The connection has no opening balance account, so set it in the Map taxes step."),
				title=_("Opening Account Missing"),
			)
		self.cost_center = frappe.get_cached_value("Company", self.company, "cost_center")
		self.currency = frappe.get_cached_value("Company", self.company, "default_currency")

	def mapped(self, entity: str, qbo_id: str | None) -> str | None:
		if not qbo_id:
			return None
		return frappe.db.get_value(
			"QuickBooks Record Map",
			{
				"connection": self.connection.name,
				"qbo_entity": entity,
				"qbo_id": str(qbo_id),
				"status": "Synced",
			},
			"document_name",
		)

	def require(self, entity: str, qbo_id: str | None) -> str:
		name = self.mapped(entity, qbo_id)
		if not name:
			frappe.throw(
				_("{0} {1} is not in ERPNext yet, so run the Move data step first.").format(
					type_label(entity), qbo_id
				),
				title=_("Master Missing"),
			)
		return name


def existing(doctype: str, connection: str, qbo_id: str) -> str | None:
	"""The submitted document that an earlier run made for this QBO key (P4-S12). A draft is not
	posted, so it does not count."""
	return frappe.db.get_value(
		doctype, {"qbo_connection": connection, "qbo_id": qbo_id, "docstatus": 1}, "name"
	)


def submit_new(doc_dict: dict, connection: str, qbo_id: str, doc_number: str | None = None) -> str:
	"""Insert and submit a document of the migration with its QBO keys."""
	doc = frappe.get_doc(
		{**doc_dict, "qbo_connection": connection, "qbo_id": qbo_id, "qbo_doc_number": doc_number}
	)
	mark_inbound(doc)
	doc.insert()
	# A Stock Reconciliation with more than 100 rows would queue its own submit. The worker
	# submits here, so the reconciliation after it sees the stock.
	doc._submit() if doc.doctype == "Stock Reconciliation" else doc.submit()
	# The unique index of the record map refuses a second document for one key, also when two
	# chains run at the same time (rule 4.3.8).
	record_map.store(connection, OPENING_ENTITY, {"Id": qbo_id}, "Synced", doc.doctype, doc.name)
	return doc.name


def held(connection: str, qbo_id: str) -> bool:
	"""True when an earlier run posted this opening key or sent it to review. A key whose document was
	deleted is not held (OI-23)."""
	row = record_map.find(connection, OPENING_ENTITY, qbo_id)
	in_review = bool(row and row.status == "In Review")
	return in_review or record_map.posted(row) or bool(existing_any(connection, qbo_id))


def existing_any(connection: str, qbo_id: str) -> str | None:
	for doctype in ("Journal Entry", "Stock Reconciliation", "Stock Entry"):
		if name := existing(doctype, connection, qbo_id):
			return name
	return None


def hold_for_review(connection: str, qbo_id: str, reason: str) -> None:
	"""Mark an opening key In Review, so later slices and runs skip it (D19)."""
	record_map.store(connection, OPENING_ENTITY, {"Id": qbo_id}, "In Review", reason=reason[:140])


def money(value) -> float:
	return flt(value, 2)


def party_of(ctx, party_entity: str, qbo_id: str | None) -> str:
	"""The ERPNext party of a QBO party id. A QBO project is a customer: its parent is the party."""
	name = ctx.require(party_entity, qbo_id)
	if party_entity == "Customer" and frappe.db.exists("Project", name):
		return frappe.db.get_value("Project", name, "customer")
	return name


def mapped_party(ctx, party_entity: str, qbo_id: str | None) -> str | None:
	"""The ERPNext party of a QBO party id, or None. A QBO project counts as its parent customer."""
	name = ctx.mapped(party_entity, qbo_id)
	if name and party_entity == "Customer" and frappe.db.exists("Project", name):
		return frappe.db.get_value("Project", name, "customer")
	return name


def amounts(ctx, row: dict, currency: str, rate: float = 0) -> tuple[float, float, float]:
	"""(home amount, amount in `currency`, exchange rate) of an aged report row.

	The aged reports give the open balance in the home currency. A report with multi-currency
	columns also gives the foreign open balance. Without that column, the record's own exchange
	rate converts the home amount. The rate is home / foreign, so the base amount in ERPNext is
	the QBO home amount exactly."""
	home = money(row["open_balance"])
	if currency == ctx.currency:
		return home, home, 1
	if row.get("foreign_open_balance") is not None and row.get("currency") in (None, "", currency):
		foreign = money(row["foreign_open_balance"])
	elif rate:
		foreign = money(home / rate)
	else:
		frappe.throw(
			_("The QuickBooks row has no balance in {0}, so the app cannot post it.").format(currency),
			title=_("Currency Missing"),
		)
	return home, foreign, (home / foreign) if foreign else flt(rate)


def unmapped_party_key(party_entity: str, qbo_party_id) -> str:
	return f"QBO {party_entity} {qbo_party_id}"


DEFAULT_PARTY_ACCOUNTS = {"Customer": "default_receivable_account", "Supplier": "default_payable_account"}


def review_detail(ctx, party_entity: str, party_type: str, qbo_party_id, amount: float) -> dict:
	"""The detail of a party amount in review. It always names the account and a party key, also
	when the QBO party is not migrated, so checks R2 and R3 can subtract the amount (SPEC 10)."""
	party = mapped_party(ctx, party_entity, qbo_party_id)
	if party:
		from erpnext.accounts.party import get_party_account

		account = get_party_account(party_type, party, ctx.company)
	else:
		account = frappe.get_cached_value("Company", ctx.company, DEFAULT_PARTY_ACCOUNTS[party_type])
	return {
		"party_type": party_type,
		"party": party,
		# The same key as checks.add gives a party that is not migrated. It is not translated,
		# because the job and the check can run in two languages.
		"party_label": party or unmapped_party_key(party_entity, qbo_party_id),
		"account": account,
		"amount": money(amount),
	}


def log_fault(error: Exception) -> None:
	"""A record that cannot post goes to review. A fault that is not a validation of the record
	(a KeyError, for example) is a fault of the app: the Error Log keeps its traceback, so a review
	item never hides it (phase 10 review)."""
	if not isinstance(error, frappe.ValidationError):
		frappe.log_error(title=f"QuickBooks migration fault: {type(error).__name__}")
