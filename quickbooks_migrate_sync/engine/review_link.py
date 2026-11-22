"""The review actions Link and Ignore, and the record map row of an item, out of review_actions.py."""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, today

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.engine.review_actions import *


def link(item, doctype: str | None = None, docname: str | None = None, **_kwargs) -> dict:
	if not (doctype and docname and frappe.db.exists(doctype, docname)):
		frappe.throw(_("Select a document that exists."), title=_("Document Missing"))
	from quickbooks_migrate_sync.engine.registry import registry

	entry = registry.get(item.qbo_entity)
	detail = frappe.parse_json(item.detail or "{}")
	if item.category == "Edit Held" or detail.get("opening"):
		# The old document stays live, so a link would count its amount two times (phase 10 review).
		frappe.throw(
			_("An edit in review links to no document: try it again, or ignore it with a reason."),
			title=_("Link Not Supported"),
		)
	if item.qbo_entity in NOT_LINKED:
		# A budget or a recurring template is no posting: the user makes it by hand, then
		# ignores the item (round 2 of phase 9).
		frappe.throw(
			_("A QuickBooks {0} links to no posting, so make it by hand, then ignore this item.").format(
				item.qbo_entity
			),
			title=_("Link Not Supported"),
		)
	allowed = {entry.doctype if entry else None, "Journal Entry", "Payment Entry"}
	if doctype not in allowed:
		frappe.throw(
			_("A QuickBooks {0} links to a {1}, a Journal Entry, or a Payment Entry.").format(
				item.qbo_entity, _(entry.doctype) if entry else _("document")
			),
			title=_("Wrong Document Type"),
		)
	document = frappe.get_doc(doctype, docname)
	company = frappe.db.get_value("QuickBooks Connection", item.connection, "company")
	if document.docstatus != 1 or (document.get("company") and document.company != company):
		frappe.throw(
			_("Select a submitted document of the company {0}.").format(company), title=_("Wrong Document")
		)
	frappe.has_permission(doctype, "read", docname, throw=True)
	holder = frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": item.connection, "document_type": doctype, "document_name": docname},
		["qbo_entity", "qbo_id"],
		as_dict=True,
	) or frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": item.connection, "second_document_type": doctype, "second_document_name": docname},
		["qbo_entity", "qbo_id"],
		as_dict=True,
	)
	if holder:
		frappe.throw(
			_("{0} {1} is mapped to QuickBooks {2} {3} already, so select another document.").format(
				_(doctype), docname, holder.qbo_entity, holder.qbo_id
			),
			title=_("Document Mapped"),
		)
	map_row(item, "Synced", doctype, docname, LINK)
	close(item, LINK)
	return {"document": docname}


def ignore(item, reason: str | None = None, **_kwargs) -> dict:
	"""Close the item. A held edit keeps the current document: the row stays Synced and takes the
	QBO version of the item, so a later read does not post the edit or a second document."""
	if not (reason or "").strip():
		frappe.throw(_("Enter a reason to ignore the item."), title=_("Reason Missing"))
	detail = frappe.parse_json(item.detail or "{}")
	token = detail.get("sync_token")
	row = record_map.find(item.connection, item.qbo_entity, item.qbo_id)
	live = (
		row
		and row.document_name
		and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 1
	)
	if token and live:
		values = {
			"status": "Synced",
			"qbo_sync_token": token,
			"reason": reason,
			"last_synced": now_datetime(),
		}
		if detail.get("material_hash"):
			# The hash of the ignored version, so the next payment is not taken as an edit again.
			values["payload_hash"] = detail["material_hash"]
		row.db_set(values)
	else:
		map_row(item, "Excluded", reason=reason)
	close(item, IGNORE, "Ignored", reason)
	return {}


def map_row(
	item, status: str, doctype: str | None = None, docname: str | None = None, reason: str | None = None
) -> None:
	"""Point the record's row at the result. A master's row (an opening stock item is an Item) is
	never changed: the action gets a row of its own under the entity "Opening"."""
	from quickbooks_migrate_sync.engine.registry import registry
	from quickbooks_migrate_sync.migrate.opening_base import OPENING_ENTITY

	entity, qbo_id = item.qbo_entity, item.qbo_id
	entry = registry.get(entity)
	if entry and entry.kind != "transaction":
		entity, qbo_id = OPENING_ENTITY, f"review-{item.qbo_entity}-{item.qbo_id}"
	row = record_map.find(item.connection, entity, qbo_id)
	values = {"status": status, "reason": reason, "last_synced": now_datetime()}
	if doctype:
		values.update({"document_type": doctype, "document_name": docname})
	if row:
		row.db_set(values)
	else:
		record_map.store(item.connection, entity, {"Id": qbo_id}, status, doctype, docname, reason)
