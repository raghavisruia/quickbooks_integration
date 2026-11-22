"""The inbound engine for transactions (SPEC 7.4 inbound flow, steps 2, 5, and 6).

One QBO record is mapped in a savepoint. A mapper that cannot represent the record raises
ReviewNeeded: the savepoint rolls back and a review item opens with the amounts that R2 and R3
subtract (D19 to D21). Any other error fails the record with its reason, and the run goes on.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.engine.changes import (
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
from quickbooks_migrate_sync.engine.registry import registry
from quickbooks_migrate_sync.engine.review import send_to_review
from quickbooks_migrate_sync.engine.review_amounts import review_detail
from quickbooks_migrate_sync.mappers.transactions.base import DocumentMissing, ExcludedRecord, ReviewNeeded

SYNCED, IN_REVIEW, FAILED, SKIPPED, EXCLUDED = "Synced", "In Review", "Failed", "Skipped", "Excluded"


def held(row, record: dict) -> bool:
	"""A record that an earlier run posted or sent to review, with the same sync token, needs no
	work, while its document still exists. A second run of a batch creates no document (SPEC 7.4
	step 8, R6)."""
	if not row or row.status not in (SYNCED, IN_REVIEW, EXCLUDED):
		return False
	if str(row.qbo_sync_token or "") != str(record.get("SyncToken") or ""):
		return False
	return row.status != SYNCED or bool(
		row.document_name and frappe.db.exists(row.document_type, row.document_name)
	)


def voided(record: dict) -> bool:
	"""SPEC 5.3 (verified on the US sandbox): a void keeps the record with a zero total and puts
	"Voided" in front of PrivateNote. D24 makes a void a cancel, so the import excludes it."""
	total = record.get("TotalAmt") if "TotalAmt" in record else record.get("Amount")
	return (record.get("PrivateNote") or "").startswith("Voided") and not flt(total)


def open_review(connection: str, entity: str, qbo_id: str, category: str | None = None) -> bool:
	"""An open review item of the record. `send_to_review` updates it, so it counts once."""
	filters = {"connection": connection, "qbo_entity": entity, "qbo_id": str(qbo_id), "status": "Open"}
	if category:
		filters["category"] = category
	return bool(frappe.db.exists("QuickBooks Review Item", filters))


def changed_after_import(row, record: dict) -> bool:
	"""A posted record that QBO changed later (a new sync token). Its document still exists. An
	Excluded row with a live document counts too, so a later read never posts a second one."""
	return bool(
		row
		and row.status in (SYNCED, FAILED, EXCLUDED)
		and row.document_name
		and frappe.db.get_value(row.document_type, row.document_name, "docstatus") == 1
		and str(row.qbo_sync_token or "") != str(record.get("SyncToken") or "")
	)


def process(ctx, entity: str, record: dict, sync: bool = False, apply_held: bool = False) -> str:
	"""Map one QBO transaction. Return Synced, In Review, Excluded, Failed, or Skipped.

	In the migration (`sync` False) an edit of a posted record goes to review. In the sync an edit
	cancels and amends the document (D18), unless the edit rule holds all edits; a void cancels it
	(D24). `apply_held` is the "Try again" of a held edit: it applies the edit in spite of the rule."""
	row = record_map.find(ctx.connection.name, entity, record["Id"])
	from quickbooks_migrate_sync.engine.region_limits import region_limit

	if region_limit(ctx, entity, record, row):
		return IN_REVIEW
	if held(row, record) or (row and row.pending_operation):
		# An ERPNext change of the record waits to go to QBO (a cancel, for example): the push sends
		# it, and the poll does not post the QBO version over it (round 2 of phase 7).
		return SKIPPED
	# Any mode: a history record is always after the opening date, and "Try again" must not post an
	# opening record as a full document.
	if before_opening(ctx, record):
		return opening_change(ctx, entity, record, row)
	editing = changed_after_import(row, record)
	if editing and opening_document(row):
		# An opening document holds an opening balance, also when QBO moves its date (D6).
		return opening_change(ctx, entity, record, row)
	if editing and not voided(record) and same_material(row, record):
		# A payment or a deposit changed only the balance or the links: keep the document.
		take_version(row, record)
		return SKIPPED
	# D24: a void cancels the document also under "Hold all edits for review".
	holding = ctx.connection.edit_rule == HOLD_EDITS and not apply_held and not voided(record)
	if editing and (not sync or holding):
		return hold_edit(ctx, entity, record, row)
	handler = frappe.get_attr(registry.get(entity).module)
	frappe.db.savepoint("qbo_txn")
	try:
		cancelled = cancel_documents(row, _("QuickBooks changed this record.")) if editing else {}
		if voided(record):
			if row and row.document_name:
				# The row keeps the link to the cancelled document, as a delete does.
				row.db_set(
					{
						"status": EXCLUDED,
						"last_synced": now_datetime(),
						"reason": _("Voided in QuickBooks."),
						"qbo_sync_token": str(record.get("SyncToken") or ""),
					}
				)
			else:
				record_map.store(
					ctx.connection.name, entity, record, EXCLUDED, reason=_("Voided in QuickBooks.")
				)
			# A record in review that QBO voids leaves no amount to subtract (D24).
			resolve_reviews(ctx.connection.name, entity, record["Id"], _("Voided in QuickBooks."))
			return EXCLUDED
		start_amend(cancelled)
		from quickbooks_migrate_sync.engine.field_map import scope

		with scope(ctx.connection.name, entity, record):
			result = handler(ctx, record)
		doc, second = result if isinstance(result, tuple) else (result, None)
		stored = record_map.store(ctx.connection.name, entity, record, SYNCED, doc.doctype, doc.name)
		stored.db_set(
			{
				"second_document_type": second.doctype if second else None,
				"second_document_name": second.name if second else None,
				"retryable": 0,
				"retry_count": 0,
			}
		)
		resolve_reviews(ctx.connection.name, entity, record["Id"])
		return SYNCED
	except ExcludedRecord as e:
		frappe.db.rollback(save_point="qbo_txn")
		record_map.store(ctx.connection.name, entity, record, EXCLUDED, reason=str(e)[:500])
		resolve_reviews(ctx.connection.name, entity, record["Id"], str(e))
		return EXCLUDED
	except ReviewNeeded as e:
		frappe.db.rollback(save_point="qbo_txn")
		known = open_review(ctx.connection.name, entity, record["Id"])
		detail = {
			**review_detail(ctx, entity, record),
			**e.detail,
			"scope": "history",
			"date": record.get("TxnDate"),
		}
		if editing:
			# The old document stays, so its amounts are in ERPNext: subtract none. The QBO version
			# lets "Ignore with a reason" take this edit (round 4 of phase 6).
			detail = {
				"scope": "history",
				"sync_token": str(record.get("SyncToken") or ""),
				"material_hash": record_map.material_hash(record),
			}
		item = send_to_review(
			ctx.connection.name, entity, record["Id"], e.summary, record.get("TotalAmt"), detail, e.category
		)
		if e.erpnext_total is not None:
			frappe.db.set_value("QuickBooks Review Item", item, "erpnext_total", e.erpnext_total)
		if not editing:
			record_map.store(ctx.connection.name, entity, record, IN_REVIEW, reason=e.summary[:500])
		else:
			# The edit is in review now: the retry job must not run it again.
			stop_retries(row)
		return SKIPPED if known else IN_REVIEW
	except Exception as e:
		frappe.db.rollback(save_point="qbo_txn")
		fail(ctx, entity, record, row if editing else None, e)
		return FAILED
	finally:
		end_amend()


def hold_edit(ctx, entity: str, record: dict, row) -> str:
	"""The edit goes to review and the document does not change (D18). A second edit updates the
	open item, so "Ignore with a reason" takes the newest version."""
	stop_retries(row)
	summary = _("QuickBooks changed this record, so check the change with {0} {1}.").format(
		_(row.document_type), row.document_name
	)
	return SKIPPED if flag_edit(ctx, entity, record, summary) else IN_REVIEW


def fail(ctx, entity: str, record: dict, row, error: Exception) -> None:
	"""Store the failure with its reason. A failed edit keeps the link to the old document, so a
	later run cancels it before it posts the new one. A retryable failure gets the retry job."""
	reason = f"{type(error).__name__}: {frappe.utils.strip_html(str(error))}"[:500]
	retryable = int(is_retryable(error))
	if row:
		row.db_set(
			{"status": FAILED, "reason": reason, "retryable": retryable, "last_synced": now_datetime()}
		)
	else:
		stored = record_map.store(ctx.connection.name, entity, record, FAILED, reason=reason)
		stored.db_set("retryable", retryable)
	frappe.log_error(
		title=f"QuickBooks {entity} {record['Id']} failed",
		reference_doctype="QuickBooks Connection",
		reference_name=ctx.connection.name,
	)


def is_retryable(error: Exception) -> bool:
	"""A failure that a later try can fix: a QBO error that is retryable (throttle, connection), or a
	document that the payment needs and that is not posted yet."""
	from quickbooks_migrate_sync.api.errors import QuickBooksAPIError

	if isinstance(error, QuickBooksAPIError):
		return bool(error.info.retryable)
	return isinstance(error, DocumentMissing)


def delete(ctx, entity: str, qbo_id: str) -> str:
	"""D24: a QBO delete cancels the ERPNext document. Return Excluded, In Review, or Skipped."""
	row = record_map.find(ctx.connection.name, entity, qbo_id)
	if not row or row.status == EXCLUDED:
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
	row.db_set({"status": EXCLUDED, "reason": _("Deleted in QuickBooks."), "last_synced": now_datetime()})
	resolve_reviews(ctx.connection.name, entity, qbo_id, _("Deleted in QuickBooks."))
	return EXCLUDED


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
		filters={"connection": connection, "qbo_entity": entity, "qbo_id": str(qbo_id), "status": "Open"},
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
