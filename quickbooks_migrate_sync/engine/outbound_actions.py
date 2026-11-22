"""The review actions of an outbound item and the rules of a Conflict item (round 2 of phase 7).

An outbound item is an ERPNext document that QBO cannot keep yet (D19, D21): a tax with no QBO
code, a master that is missing, a closed period, or a structure that QBO cannot represent. "Try
again" sends the document again after the user corrected the cause. "Ignore with a reason" keeps it
out of QBO: its row is Excluded with the reason. A Conflict item takes only "Keep QuickBooks" and
"Keep ERPNext", one item at a time, because each one reads QBO under the sync lock.
"""

import frappe
from frappe import _

CONFLICT = "Conflict"


def check_action(item, action: str, bulk: bool = False) -> None:
	from quickbooks_migrate_sync.engine.review_actions import IGNORE, KEEP_ERPNEXT, KEEP_QBO, TRY_AGAIN

	keep = action in (KEEP_QBO, KEEP_ERPNEXT)
	if item.category == CONFLICT and not keep:
		frappe.throw(
			_("A conflict needs Keep QuickBooks or Keep ERPNext, so select one of them."), title=_("Conflict")
		)
	if keep and item.category != CONFLICT:
		frappe.throw(_("Only a Conflict item has this action."), title=_("Not a Conflict"))
	if keep and bulk:
		frappe.throw(_("Decide each conflict on its own."), title=_("One Conflict at a Time"))
	if is_outbound(item) and action not in (TRY_AGAIN, IGNORE):
		frappe.throw(
			_("An ERPNext document in review takes Try again or Ignore with a reason."),
			title=_("Outbound Item"),
		)


def is_outbound(item) -> bool:
	return item.direction == "Outbound" and item.category != CONFLICT and bool(item.record_map)


def try_again(item, token: str | None = None) -> dict:
	"""Queue the push of the document again: the job runs in its own transaction, under the sync
	lock (phase 7 follow-up 2). When the document goes, the push closes the item."""
	from quickbooks_migrate_sync.engine.outbound import CANCEL, CREATE, UPDATE, queue_job
	from quickbooks_migrate_sync.engine.review_actions import TRY_AGAIN, close

	row = frappe.get_doc("QuickBooks Record Map", item.record_map, for_update=True)
	docstatus = frappe.db.get_value(row.document_type, row.document_name, "docstatus")
	operation = row.pending_operation or (CANCEL if docstatus == 2 else UPDATE if row.qbo_id else CREATE)
	# A job sends only an operation that waits (round 3 of phase 7).
	row.db_set("pending_operation", operation)
	result = queue_job(row.name, operation, item.connection, frappe.generate_hash(length=8), now=True)
	status = result if isinstance(result, str) else "Queued"
	item.add_comment("Comment", _("Try again by {0}: {1}").format(frappe.session.user, _(status)))
	if (
		status in ("Synced", "Excluded")
		and frappe.db.get_value("QuickBooks Review Item", item.name, "status") == "Open"
	):
		close(item, TRY_AGAIN)
	return {"result": status}


def ignore(item, reason: str | None = None) -> dict:
	"""The document stays out of QBO: its row is Excluded with the user's reason."""
	from quickbooks_migrate_sync.engine.outbound import EXCLUDED, set_status
	from quickbooks_migrate_sync.engine.review_actions import IGNORE, close

	if not (reason or "").strip():
		frappe.throw(_("Enter a reason to ignore the item."), title=_("Reason Missing"))
	row = frappe.get_doc("QuickBooks Record Map", item.record_map)
	connection = frappe.get_doc("QuickBooks Connection", item.connection)
	doc = frappe.get_doc(row.document_type, row.document_name)
	text = _("Ignored by {0}: {1}").format(frappe.session.user, reason.strip())
	row.db_set({"pending_operation": None, "pending_fields": None})
	set_status(connection, doc, row, EXCLUDED, text[:500])
	close(item, IGNORE, status="Ignored", reason=reason.strip())
	return {"result": EXCLUDED}
