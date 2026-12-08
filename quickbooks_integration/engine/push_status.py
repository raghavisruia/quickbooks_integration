"""The status side of the push (SPEC 7.4 outbound flow 4 and 6, D19, D20, D23, P7-S21, P7-S24,
P7-S29): the total check, the close date check, a failure, and an outbound review item."""

import json

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate, now_datetime

from quickbooks_integration.api.errors import (
	KIND_AUTH,
	KIND_CLOSED_PERIOD,
	KIND_DUPLICATE_NAME,
	RETRYABLE_KINDS,
	QuickBooksAPIError,
)
from quickbooks_integration.engine.outbound import FAILED, IN_REVIEW, SYNCED, mark_form
from quickbooks_integration.mappers.outbound.refs import (
	CLOSED_PERIOD,
	TOTAL_MISMATCH,
	UNSUPPORTED,
	OutboundReview,
	money,
)

# The ERPNext field that holds the total that QBO returns in TotalAmt (D20).
TOTAL_FIELDS = {"Payment Entry": "paid_amount"}
NO_TOTAL = ("JournalEntry", "Transfer", "InventoryAdjustment")


def erpnext_total(doc) -> float:
	"""The total of the ledger: the rounded total when ERPNext rounds, else the grand total. A
	difference from the QBO total is a rounding difference, which D20 sends to review."""
	if doc.doctype in TOTAL_FIELDS:
		return abs(money(doc.get(TOTAL_FIELDS[doc.doctype])))
	if not doc.get("disable_rounded_total") and flt(doc.get("rounded_total")):
		return abs(money(doc.rounded_total))
	return abs(money(doc.get("grand_total")))


def check_totals(connection, doc, row, entity: str, record: dict) -> None:
	"""D20: a total that still differs after the write goes to review with the two totals (P7-S21)."""
	if entity in NO_TOTAL or doc.doctype in ("Customer", "Supplier", "Item") or "TotalAmt" not in record:
		return
	total = erpnext_total(doc)
	qbo_total = money(record.get("TotalAmt"))
	if abs(total - qbo_total) <= 0.005:
		return
	currency = doc.get("currency")
	summary = _(
		"The QuickBooks total {0} differs from the ERPNext total {1}, so correct one of the two."
	).format(fmt_money(qbo_total, currency=currency), fmt_money(total, currency=currency))
	detail = {"qbo_id": record["Id"], **({"currency": currency} if currency else {})}
	open_review(connection, doc, row, TOTAL_MISMATCH, summary, detail, qbo_total, total)


def check_close_date(connection, doc) -> None:
	"""SPEC 6.3: QBO refuses a write dated on or before its book close date (P7-S29)."""
	close = frappe.parse_json(connection.enabled_features or "{}").get("book_close_date")
	date = doc.get("posting_date") or doc.get("transaction_date")
	if close and date and getdate(date) <= getdate(close):
		raise OutboundReview(
			CLOSED_PERIOD,
			_(
				"The document is dated on or before the QuickBooks book close date {0}, so QuickBooks refuses it. Post a correction in an open QuickBooks period."
			).format(close),
		)


def api_failure(connection, doc, row, error: QuickBooksAPIError) -> None:
	kind = error.info.kind
	if kind == KIND_CLOSED_PERIOD:
		open_review(connection, doc, row, CLOSED_PERIOD, error.info.message)
	elif kind == KIND_DUPLICATE_NAME:
		summary = _(
			"QuickBooks has a customer, supplier, or employee with this name, so change one of the names."
		)
		open_review(connection, doc, row, UNSUPPORTED, summary)
	else:
		fail(
			doc,
			row,
			error.info.message,
			retryable=error.info.retryable or kind in RETRYABLE_KINDS or kind == KIND_AUTH,
		)


def fail(doc, row, reason: str, retryable: bool) -> None:
	"""P7-S24: the document shows Failed with one sentence and a retry button. The row keeps the
	time of its last sync, so a QBO change still meets the conflict check (round 2 of phase 7)."""
	row.reload()
	row.db_set(
		{
			"status": FAILED,
			"reason": reason[:500],
			"retryable": 1 if retryable else 0,
		}
	)
	mark_form(doc, row.connection, FAILED, reason[:500])


def open_review(connection, doc, row, category: str, summary: str, detail=None, qbo_total=0, erpnext_total=0):
	"""One open review item for each document; a second call updates it (D19)."""
	row.db_set({"status": IN_REVIEW, "reason": summary[:500], "retryable": 0})
	mark_form(doc, row.connection, IN_REVIEW, summary[:500])
	name = frappe.db.get_value(
		"QuickBooks Review Item",
		{
			"connection": connection.name,
			"document_type": doc.doctype,
			"document_name": doc.name,
			"status": "Open",
		},
	)
	item = (
		frappe.get_doc("QuickBooks Review Item", name) if name else frappe.new_doc("QuickBooks Review Item")
	)
	item.update(
		{
			"connection": connection.name,
			"direction": "Outbound",
			"category": category,
			"status": "Open",
			"summary": summary[:250],
			"qbo_entity": row.qbo_entity,
			"qbo_id": row.qbo_id,
			"qbo_total": qbo_total,
			"erpnext_total": erpnext_total,
			"document_type": doc.doctype,
			"document_name": doc.name,
			"record_map": row.name,
			"detail": json.dumps(detail or {}, default=str),
		}
	)
	item.save(ignore_permissions=True)
	return item.name


def kept(doc, row, side: str, record: dict | None = None) -> None:
	"""A stale token that the conflict rule decided for QBO, or holds: nothing waits to go any more.
	For QBO, the version that the push read is mapped now: the poll may have skipped that change
	while the update waited (phase 7 follow-up 1). A held conflict keeps its Conflict row."""
	from quickbooks_integration.engine.conflict import QUICKBOOKS

	row.db_set({"pending_operation": None, "pending_fields": None})
	if side != QUICKBOOKS:
		return
	if record:
		from quickbooks_integration.engine.conflict_actions import keep_quickbooks

		keep_quickbooks(row, record)
		row.reload()
		if row.status != SYNCED:
			# The mapping put the record in review or failed it: the row shows that.
			return
	reason = _("QuickBooks wins: the QuickBooks version stays.")
	row.db_set({"status": SYNCED, "reason": reason, "retryable": 0, "last_synced": now_datetime()})
	mark_form(doc, row.connection, SYNCED, reason)
