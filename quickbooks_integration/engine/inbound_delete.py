"""QBO deletes (D24) and the review items of a record that posts, out of inbound.py."""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.changes import (
	EDIT_HELD,
	HOLD_EDITS,
	before_opening,
	cancel_documents,
	end_amend,
	flag_edit,
	opening_change,
	same_material,
	start_amend,
	stop_retries,
	take_version,
)
from quickbooks_integration.engine.inbound import *
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.engine.review_amounts import review_detail
from quickbooks_integration.mappers.transactions.base import DocumentMissing, ExcludedRecord, ReviewNeeded


def delete(ctx, entity: str, qbo_id: str) -> str:
	"""D24: a QBO delete cancels the ERPNext document. Return Excluded, In Review, or Skipped."""
	row = record_map.find(ctx.connection.name, entity, qbo_id)
	if not row or row.status == EXCLUDED or document_cancelled(row):
		# Nothing to cancel: the record never came in, or its document is cancelled already (a void,
		# or a cancel in ERPNext that deleted the QuickBooks record).
		return SKIPPED
	if opening_document(row) and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 1:
		# An opening invoice holds an opening balance: its delete changes that balance (D6). The item
		# always takes the delete, also when an edit of the record is in review; it counts once.
		known = open_review(ctx.connection.name, entity, qbo_id)
		stop_retries(row)
		summary = _(
			"QuickBooks deleted a record that an opening balance holds, so change the opening balance by hand."
		)
		send_to_review(
			ctx.connection.name, entity, qbo_id, summary, 0, {"scope": "history", "opening": 1}, EDIT_HELD
		)
		return SKIPPED if known else IN_REVIEW
	frappe.db.savepoint("qbo_txn")
	try:
		cancel_documents(row, _("QuickBooks deleted this record."))
	except ReviewNeeded as e:
		frappe.db.rollback(save_point="qbo_txn")
		send_to_review(ctx.connection.name, entity, qbo_id, e.summary, 0, {"scope": "history"}, e.category)
		return IN_REVIEW
	except Exception as e:
		# One delete that fails must not stop the batch: the row keeps its document and the reason.
		frappe.db.rollback(save_point="qbo_txn")
		fail(ctx, entity, {"Id": qbo_id}, row, e)
		return FAILED
	# A change of ERPNext that waited has no QBO record to go to any more (phase 10 review).
	# The cancel reached ERPNext: Synced, as TaxJar keeps a cancel it sent (14 Dec 2026). A row with
	# no document had nothing to cancel, so it stays out of the sync.
	done = SYNCED if row.document_name else EXCLUDED
	row.db_set(
		{
			"status": done,
			"reason": _("Deleted in QuickBooks."),
			"last_synced": now_datetime(),
			"pending_operation": None,
			"pending_fields": None,
		}
	)
	resolve_reviews(ctx.connection.name, entity, qbo_id, _("Deleted in QuickBooks."))
	return done


def document_cancelled(row) -> bool:
	return bool(
		row.document_name
		and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 2
	)


def opening_document(row) -> bool:
	"""The row's document is an opening document (is_opening): an opening invoice or bill, or an
	opening Journal Entry that a review action posted."""
	if not (row and row.document_type and row.document_name):
		return False
	if not frappe.get_meta(row.document_type).has_field("is_opening"):
		return False
	return frappe.db.get_value(row.document_type, row.document_name, "is_opening") == "Yes"


def has_live_document(row_name: str) -> bool:
	row = frappe.db.get_value(
		"QuickBooks Record Map", row_name, ["document_type", "document_name"], as_dict=True
	)
	return bool(
		row
		and row.document_name
		and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 1
	)


def resolve_reviews(connection: str, entity: str, qbo_id: str, reason: str | None = None) -> None:
	"""A record in review posts again only with a new sync token (an edit in QBO), or when the
	review page tries it again (phase 6). When it posts, its open review item closes, so the checks
	stop subtracting its amounts."""
	for name in frappe.get_all(
		"QuickBooks Review Item",
		# An outbound item (a pushed document) closes only through its own actions (phase 10).
		filters={
			"connection": connection,
			"qbo_entity": entity,
			"qbo_id": str(qbo_id),
			"status": "Open",
			"direction": ("!=", "Outbound"),
		},
		pluck="name",
	):
		frappe.db.set_value(
			"QuickBooks Review Item",
			name,
			{
				"status": "Resolved",
				"reason": reason or _("The record posted on a later run."),
				"resolved_by": frappe.session.user,
				"resolved_on": now_datetime(),
			},
		)
