"""The inbound engine for transactions (SPEC 7.4 inbound flow, steps 2, 5, and 6).

One QBO record is mapped in a savepoint. A mapper that cannot represent the record raises
ReviewNeeded: the savepoint rolls back and a review item opens with the amounts that R2 and R3
subtract (D19 to D21). Any other error fails the record with its reason, and the run goes on.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from quickbooks_migrate_sync.engine import record_map
from quickbooks_migrate_sync.engine.registry import registry
from quickbooks_migrate_sync.engine.review import send_to_review
from quickbooks_migrate_sync.engine.review_amounts import review_detail
from quickbooks_migrate_sync.mappers.transactions.base import ExcludedRecord, ReviewNeeded

SYNCED, IN_REVIEW, FAILED, SKIPPED, EXCLUDED = "Synced", "In Review", "Failed", "Skipped", "Excluded"
EDIT_HELD = "Edit Held"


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
	"""A posted record that QBO changed later. Phase 6 applies such edits (D18). Until then the
	record goes to review, so the import never posts it a second time."""
	return bool(
		row
		and row.status == SYNCED
		and row.document_name
		and frappe.db.exists(row.document_type, row.document_name)
		and str(row.qbo_sync_token or "") != str(record.get("SyncToken") or "")
	)


def process(ctx, entity: str, record: dict) -> str:
	"""Map one QBO transaction. Return Synced, In Review, Excluded, Failed, or Skipped."""
	row = record_map.find(ctx.connection.name, entity, record["Id"])
	if held(row, record):
		return SKIPPED
	if voided(record) and not changed_after_import(row, record):
		record_map.store(ctx.connection.name, entity, record, EXCLUDED, reason=_("Voided in QuickBooks."))
		# A record in review that QBO voids leaves no amount to subtract (D24).
		resolve_reviews(ctx.connection.name, entity, record["Id"], _("Voided in QuickBooks."))
		return EXCLUDED
	if changed_after_import(row, record):
		# A review item that is open already counts once, not on each run.
		if open_review(ctx.connection.name, entity, record["Id"], EDIT_HELD):
			return SKIPPED
		send_to_review(
			ctx.connection.name,
			entity,
			record["Id"],
			_("QuickBooks changed this record after the import, so check the change with {0} {1}.").format(
				_(row.document_type), row.document_name
			),
			record.get("TotalAmt"),
			{"scope": "history"},
			EDIT_HELD,
		)
		return IN_REVIEW
	handler = frappe.get_attr(registry.get(entity).module)
	frappe.db.savepoint("qbo_txn")
	try:
		result = handler(ctx, record)
		doc, second = result if isinstance(result, tuple) else (result, None)
		stored = record_map.store(ctx.connection.name, entity, record, SYNCED, doc.doctype, doc.name)
		if second:
			stored.db_set({"second_document_type": second.doctype, "second_document_name": second.name})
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
		detail = {**review_detail(ctx, entity, record), **e.detail, "scope": "history"}
		item = send_to_review(
			ctx.connection.name, entity, record["Id"], e.summary, record.get("TotalAmt"), detail, e.category
		)
		if e.erpnext_total is not None:
			frappe.db.set_value("QuickBooks Review Item", item, "erpnext_total", e.erpnext_total)
		record_map.store(ctx.connection.name, entity, record, IN_REVIEW, reason=e.summary[:500])
		return SKIPPED if known else IN_REVIEW
	except Exception as e:
		frappe.db.rollback(save_point="qbo_txn")
		reason = f"{type(e).__name__}: {frappe.utils.strip_html(str(e))}"[:500]
		record_map.store(ctx.connection.name, entity, record, FAILED, reason=reason)
		frappe.log_error(
			title=f"QuickBooks {entity} {record['Id']} failed",
			reference_doctype="QuickBooks Connection",
			reference_name=ctx.connection.name,
		)
		return FAILED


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
