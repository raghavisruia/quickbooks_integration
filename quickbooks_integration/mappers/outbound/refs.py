"""References from an ERPNext document to QBO records, for the outbound mappers (SPEC 6, 7.4).

A reference comes from the record map row of the linked ERPNext document. A party or an item that
QBO does not have yet goes to QBO first, in the same push job (P7-S16).
"""

from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import flt

UNSUPPORTED = "Unsupported Structure"
TAX_NOT_MAPPED = "Tax Not Mapped"
TOTAL_MISMATCH = "Total Mismatch"
CLOSED_PERIOD = "Closed Period"
REGION_LIMIT = "Region Limit"
MISSING_MAPPING = "Missing Mapping"


class OutboundReview(Exception):
	"""QBO cannot represent the document (SPEC 6.3), so it goes to review and is not sent."""

	def __init__(self, category: str, summary: str, **detail):
		super().__init__(summary)
		self.category = category
		self.summary = summary
		self.detail = detail


@dataclass
class OutboundContext:
	connection: object
	doc: object
	us: bool
	# An update of a record that QBO has: some fields go only with a create (round 1 of phase 7).
	update: bool = False
	# The entity of each ERPNext document that a payload links to, by (doctype, name).
	_refs: dict = field(default_factory=dict)

	@classmethod
	def for_doc(cls, connection, doc, update: bool = False) -> "OutboundContext":
		from quickbooks_integration.regions.base import qbo_is_us

		return cls(connection, doc, qbo_is_us(connection), update)

	def ref(self, doctype: str, name: str | None, required: bool = True) -> dict | None:
		"""{"value": qbo_id} of a linked document. A missing master goes to QBO first."""
		if not name:
			return None
		key = (doctype, name)
		if key not in self._refs:
			qbo_id = qbo_id_of(self.connection.name, doctype, name, ENTITY_OF.get(doctype))
			if not qbo_id and doctype == "Account":
				qbo_id = own_group_id(self.connection.name, name)
			if not qbo_id and doctype in MASTER_DOCTYPES:
				from quickbooks_integration.engine.push import push_master

				qbo_id = push_master(self.connection, doctype, name)
			self._refs[key] = {"value": qbo_id} if qbo_id else None
		if required and not self._refs[key]:
			raise OutboundReview(
				MISSING_MAPPING,
				_("{0} {1} has no QuickBooks record, so map it first.").format(_(doctype), name),
			)
		return self._refs[key]


# The ERPNext masters that the push sends on its own when a transaction needs them.
MASTER_DOCTYPES = ("Customer", "Supplier", "Item", "Account")
# The QBO entity of a referenced doctype. A TaxAgency is also a Supplier, and a TaxRate is also an
# Account, so the reference needs the entity.
ENTITY_OF = {
	"Customer": "Customer",
	"Supplier": "Vendor",
	"Item": "Item",
	"Account": "Account",
	"Cost Center": "Class",
	"Payment Terms Template": "Term",
	"Mode of Payment": "PaymentMethod",
	"Employee": "Employee",
}


def qbo_id_of(connection: str, doctype: str, name: str, entity: str | None = None) -> str | None:
	filters = {"connection": connection, "document_type": doctype, "document_name": name}
	if entity:
		filters["qbo_entity"] = entity
	return frappe.db.get_value(
		"QuickBooks Record Map", {**filters, "qbo_id": ("is", "set"), "status": ("!=", "Failed")}, "qbo_id"
	)


def own_group_id(connection: str, account: str) -> str | None:
	"""The QBO ID of the parent account whose own balance this "QuickBooks own" ledger holds."""
	from quickbooks_integration.mappers.masters.account import own_group

	group = own_group(account)
	return qbo_id_of(connection, "Account", group, "Account") if group else None


def account_ref(ctx, account: str | None, required: bool = True) -> dict | None:
	return ctx.ref("Account", account, required)


def money(value) -> float:
	return round(flt(value), 2)


def base_fields(ctx, doc, date_field: str = "posting_date") -> dict:
	"""The number, the date, and the note of a transaction (D25). A document in a second currency
	goes to review (SPEC 6.3)."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	if doc.get("currency") and doc.currency != company_currency:
		raise OutboundReview(
			UNSUPPORTED,
			_("The document uses the second currency {0}, so post it in QuickBooks by hand.").format(
				doc.currency
			),
		)
	return {
		"DocNumber": doc.name[:21],
		"TxnDate": str(doc.get(date_field)),
		"PrivateNote": (doc.get("remarks") or doc.name)[:4000],
	}
