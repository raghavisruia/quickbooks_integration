"""The review actions that read QBO again: "Try again" and the bulk job (P6-S15)."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.review_actions import TRY_AGAIN, act

BULK_DONE = "qbo_review_bulk_done"


def run_many(names: list[str], action: str, reason: str | None = None) -> list[dict]:
	"""Job: run the action on each item. An error of one item stays on that item. "Try again" holds
	the sync lock of each connection for the whole job: the lock is freed only after the job's
	commit, so a lock for each item would refuse every item after the first."""
	from quickbooks_integration.engine.monitor import wait_for_lock
	from quickbooks_integration.engine.poll import release_after_commit

	tokens = {}
	if action == TRY_AGAIN:
		for connection in {frappe.db.get_value("QuickBooks Review Item", n, "connection") for n in names}:
			tokens[connection] = wait_for_lock(connection)
			release_after_commit(connection, tokens[connection])
	results = []
	for name in names:
		frappe.db.savepoint("qbo_review_bulk")
		try:
			connection = frappe.db.get_value("QuickBooks Review Item", name, "connection")
			if action == TRY_AGAIN and not tokens.get(connection):
				frappe.throw(
					_("A sync job of the connection held the lock, so try again later."),
					title=_("Sync Running"),
				)
			results.append(act(name, action, reason=reason, token=tokens.get(connection)))
		except Exception as e:
			frappe.db.rollback(save_point="qbo_review_bulk")
			frappe.clear_last_message()
			frappe.get_doc("QuickBooks Review Item", name).add_comment(
				"Comment", _("{0} failed: {1}").format(_(action), frappe.utils.strip_html(str(e))[:300])
			)
			results.append({"item": name, "error": frappe.utils.strip_html(str(e))})
	# The page that started the job shows the result, so nobody has to refresh to learn it.
	frappe.publish_realtime(BULK_DONE, outcome(action, results), user=frappe.session.user, after_commit=True)
	return results


def outcome(action: str, results: list[dict]) -> dict:
	"""The counts of a bulk job: closed, queued for QuickBooks, still open, and failed."""
	failed = [r for r in results if r.get("error")]
	done = [r for r in results if not r.get("error")]
	closed = [r for r in done if r.get("status") != "Open"]
	queued = [r for r in done if r.get("status") == "Open" and r.get("result") == "Queued"]
	return {
		"action": action,
		"closed": len(closed),
		"queued": len(queued),
		"open": len(done) - len(closed) - len(queued),
		"failed": len(failed),
		"error": failed[0]["error"][:300] if failed else None,
	}


def try_again(item, token: str | None = None, **_kwargs) -> dict:
	"""Read the record from QBO and map it again, under the sync lock of the connection. When it
	posts, the engine closes the item. A record that QBO deleted cancels its document (D24)."""
	from quickbooks_integration.engine.poll import release_after_commit, take_sync_lock
	from quickbooks_integration.engine.registry import registry

	entry = registry.get(item.qbo_entity)
	if not entry or entry.kind != "transaction":
		frappe.throw(_("Only a transaction can be tried again."), title=_("Not a Transaction"))
	detail = frappe.parse_json(item.detail or "{}")
	if detail.get("scope") != "history" or detail.get("opening"):
		# An opening item is an open balance on the opening date, not a full document.
		frappe.throw(
			_("An opening item cannot be tried again, so use Post as Journal Entry."), title=_("Opening Item")
		)
	if token:
		status = map_again(item)
	else:
		token = take_sync_lock(item.connection)
		if not token:
			frappe.throw(
				_("A sync job of the connection runs now, so try again in a minute."), title=_("Sync Running")
			)
		try:
			status = map_again(item)
		finally:
			release_after_commit(item.connection, token)
	# P6-S15: each action records the user and the time, also when the record stays in review.
	item.add_comment("Comment", _("Try again by {0}: {1}").format(frappe.session.user, _(status)))
	if frappe.db.get_value("QuickBooks Review Item", item.name, "status") != "Open":
		item.reload()
		item.db_set(
			{"action_taken": TRY_AGAIN, "resolved_by": frappe.session.user, "resolved_on": now_datetime()}
		)
	return {"result": status}


def map_again(item) -> str:
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.api.errors import QuickBooksAPIError
	from quickbooks_integration.api.query import BODY_KEYS
	from quickbooks_integration.engine import inbound
	from quickbooks_integration.engine.mapper import MapperContext
	from quickbooks_integration.engine.poll import SYNC_MODES

	connection = frappe.get_doc("QuickBooks Connection", item.connection)
	ctx = MapperContext.for_connection(connection)
	row = record_map.find(item.connection, item.qbo_entity, item.qbo_id)
	try:
		record = QuickBooksClient(connection).get(item.qbo_entity, item.qbo_id)
	except QuickBooksAPIError as e:
		if e.info.kind == "not found" and row and inbound.has_live_document(row.name):
			return inbound.delete(ctx, item.qbo_entity, item.qbo_id)
		raise
	record = record[BODY_KEYS.get(item.qbo_entity, item.qbo_entity)]
	if row and row.status == "In Review":
		# The same version is held in review; clear the token so the engine maps it again.
		row.db_set("qbo_sync_token", "")
	return inbound.process(ctx, item.qbo_entity, record, sync=connection.mode in SYNC_MODES, apply_held=True)
