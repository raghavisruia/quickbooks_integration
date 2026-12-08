"""Edits, deletes, and voids of synced QBO transactions (SPEC 7.4 step 7, D18, D24).

An edit cancels the ERPNext document and posts an amended document; the record map row then
points to the new document (D18). With the edit rule "Hold all edits for review", or a document
in a closed ERPNext period, the edit goes to review instead. A delete or a void cancels the
document (D24). A cancel that ERPNext refuses, because another document links to it, goes to
review: the app never cancels the other document by itself.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.mappers.transactions.base import (
	CLOSED_PERIOD,
	ReviewNeeded,
	check_closed_period,
	money,
)

HOLD_EDITS = "Hold all edits for review"
# The same values as in engine/inbound.py, which imports this module.
EXCLUDED, SKIPPED, IN_REVIEW = "Excluded", "Skipped", "In Review"
EDIT_HELD = "Edit Held"


def documents(row):
	"""The submitted ERPNext documents of a record map row, the second one (a payment) first. Each
	loads only when its turn comes: the cancel of a payment changes its invoice."""
	for doctype, name in (
		(row.second_document_type, row.second_document_name),
		(row.document_type, row.document_name),
	):
		if doctype and name and frappe.db.get_value(doctype, name, "docstatus") == 1:
			yield frappe.get_doc(doctype, name)


def cancel_documents(row, reason: str) -> dict:
	"""Cancel the documents of a row. Return {doctype: name} of the cancelled ones, for the amend."""
	cancelled = {}
	for doc in documents(row):
		try:
			check_closed_period(doc)
		except ReviewNeeded:
			raise ReviewNeeded(
				CLOSED_PERIOD,
				_(
					"{0} {1} is in a closed ERPNext period, so open the period and try again, or apply the QuickBooks change by hand."
				).format(_(doc.doctype), doc.name),
			) from None
		if paid_by_others(doc, row):
			# ERPNext unlinks the payments of a cancelled invoice, so the amended one would show open
			# and the payments would become advances. The user applies this edit by hand.
			raise ReviewNeeded(
				EDIT_HELD,
				_("{0} {1} has payments, so apply the QuickBooks change by hand.").format(
					_(doc.doctype), doc.name
				),
			)
		doc.flags.qbo_inbound = True
		doc.flags.ignore_permissions = True
		doc.add_comment("Comment", reason)
		try:
			from quickbooks_integration.integrations.taxjar import inbound

			with inbound(doc):
				doc.cancel()
		except frappe.LinkExistsError:
			frappe.clear_last_message()
			raise ReviewNeeded(
				EDIT_HELD,
				_("Other documents link to {0} {1}, so cancel them first, then try again.").format(
					_(doc.doctype), doc.name
				),
			) from None
		cancelled[doc.doctype] = doc.name
	return cancelled


def paid_by_others(doc, row) -> bool:
	"""An invoice with a payment that is not the row's own document. A paid purchase (is_paid), a POS
	invoice, and the payment of a sales receipt (the row's second document) do not count."""
	if (
		doc.doctype not in ("Sales Invoice", "Purchase Invoice")
		or doc.is_return
		or doc.get("is_paid")
		or doc.get("is_pos")
	):
		return False
	own = {row.document_name, row.second_document_name}
	payments = frappe.get_all(
		"Payment Entry Reference", filters={"reference_name": doc.name, "docstatus": 1}, pluck="parent"
	)
	journals = frappe.get_all(
		"Journal Entry Account", filters={"reference_name": doc.name, "docstatus": 1}, pluck="parent"
	)
	return any(name not in own for name in payments + journals)


def start_amend(cancelled: dict) -> None:
	"""The next inserts of these doctypes amend the cancelled documents (`base.insert_name`)."""
	frappe.flags.qbo_amend = dict(cancelled)


def end_amend() -> None:
	frappe.flags.qbo_amend = None


def before_opening(ctx, record: dict) -> bool:
	"""A transaction dated on or before the opening date: the opening balances hold it (D6)."""
	opening = ctx.connection.get("opening_date")
	return bool(opening and record.get("TxnDate") and record["TxnDate"] <= str(opening))


def same_material(row, record: dict) -> bool:
	return bool(row and row.payload_hash and row.payload_hash == record_map.material_hash(record))


def take_version(row, record: dict) -> None:
	"""Take the new QBO version: only the balance or the links changed. A failed row with a live
	document is Synced again, so the retry job does not post it a second time."""
	values = {
		"qbo_sync_token": str(record.get("SyncToken") or ""),
		"qbo_last_updated": record_map.qbo_time(record),
		"payload_hash": record_map.material_hash(record),
		"last_synced": now_datetime(),
	}
	if (
		row.status == "Failed"
		and row.document_name
		and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 1
	):
		values.update({"status": "Synced", "reason": None, "retryable": 0})
	row.db_set(values)


def stop_retries(row) -> None:
	"""A failed row whose edit is in review: the retry job must not run it again."""
	if row and row.status == "Failed":
		row.db_set("retryable", 0)


def flag_edit(
	ctx, entity: str, record: dict, summary: str, amounts: dict | None = None, opening: bool = False
) -> bool:
	"""Open an Edit Held item with the QBO version (its token and material hash), so "Ignore with a
	reason" can take it. An open item of another kind keeps its category and amounts; it gets the
	version only. Return True when an item was open already."""
	version = {
		"sync_token": str(record.get("SyncToken") or ""),
		"material_hash": record_map.material_hash(record),
		"date": record.get("TxnDate"),
	}
	name = frappe.db.get_value(
		"QuickBooks Review Item",
		{
			"connection": ctx.connection.name,
			"qbo_entity": entity,
			"qbo_id": str(record["Id"]),
			"status": "Open",
		},
	)
	if name:
		item = frappe.get_doc("QuickBooks Review Item", name)
		if opening:
			# The record is in the opening period now: a new detail with this version's amounts only,
			# and the text that tells the user to change the opening balance (phase 6 follow-up 1).
			detail = {"scope": "history", "opening": 1, **(amounts or {}), **version}
			item.db_set(
				{
					"detail": frappe.as_json(detail),
					"summary": summary[:250],
					"category": EDIT_HELD,
					"qbo_total": flt(record.get("TotalAmt")),
				}
			)
		else:
			detail = {**frappe.parse_json(item.detail or "{}"), **version, "opening": 0}
			item.db_set("detail", frappe.as_json(detail))
		return True
	send_to_review(
		ctx.connection.name,
		entity,
		record["Id"],
		summary,
		record.get("TotalAmt"),
		# An opening record is marked: "Try again" refuses it (it would post a full document).
		{"scope": "history", "opening": 1 if opening else 0, **(amounts or {}), **version},
		EDIT_HELD,
	)
	return False


def opening_change(ctx, entity: str, record: dict, row) -> str:
	"""The sync never posts or amends a record dated on or before the opening date (D6). A payment of
	an opening invoice changes only its balance: the row takes the new version. Another change, or
	a new record with no row, goes to review with its amounts, because it changes an opening
	balance."""
	from quickbooks_integration.engine.review_amounts import review_detail

	if row and same_material(row, record):
		take_version(row, record)
		return SKIPPED
	stop_retries(row)
	summary = _(
		"QuickBooks changed a record dated on or before the opening date, so change the opening balance by hand."
	)
	live = (
		row
		and row.document_name
		and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 1
	)
	# A record with no live document has no amounts in ERPNext: the item keeps its QBO amounts.
	known = flag_edit(
		ctx, entity, record, summary, None if live else review_detail(ctx, entity, record), opening=True
	)
	if not row:
		record_map.store(ctx.connection.name, entity, record, "In Review", reason=summary[:500])
	return SKIPPED if known else IN_REVIEW
