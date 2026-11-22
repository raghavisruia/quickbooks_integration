"""The actions of the review page (SPEC 8, D19, P6-S15, P6-S18).

"Post as Journal Entry" posts the amounts of the item on their accounts. "Link to an existing
document" maps the record to a document that the user made. "Ignore with a reason" closes the
item and excludes the record. "Try again" reads the record from QBO and maps it again. Each action
records the user and the time. An action needs write on the connection (QuickBooks Manager); an
Accounts Manager can read the page but cannot act. A bulk action checks every row first.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, today

from quickbooks_migrate_sync.engine import record_map

POST_JOURNAL = "Post as Journal Entry"
LINK = "Link to an existing document"
IGNORE = "Ignore with a reason"
TRY_AGAIN = "Try again"
# A held conflict (D17): engine/conflict_actions.py.
KEEP_QBO, KEEP_ERPNEXT = "Keep QuickBooks", "Keep ERPNext"
ACTIONS = (POST_JOURNAL, LINK, IGNORE, TRY_AGAIN, KEEP_QBO, KEEP_ERPNEXT)


def check(item) -> None:
	"""Write on the connection, and an open item."""
	frappe.has_permission("QuickBooks Connection", "write", item.connection, throw=True)
	if item.status != "Open":
		frappe.throw(_("The review item {0} is closed already.").format(item.name), title=_("Item Closed"))


def act(
	name: str,
	action: str,
	reason: str | None = None,
	doctype: str | None = None,
	docname: str | None = None,
	token: str | None = None,
) -> dict:
	"""Run one action. `token` is a sync lock that the caller holds already (a bulk job)."""
	item = frappe.get_doc("QuickBooks Review Item", name)
	check(item)
	if action not in ACTIONS:
		frappe.throw(_("{0} is not a review action.").format(action), title=_("Unknown Action"))
	from quickbooks_migrate_sync.engine import outbound_actions
	from quickbooks_migrate_sync.engine.review_retry import try_again

	outbound_actions.check_action(item, action)
	if action in (KEEP_QBO, KEEP_ERPNEXT):
		result = keep_side(item, action)
	elif outbound_actions.is_outbound(item):
		# An ERPNext document in review (round 2 of phase 7).
		if action == TRY_AGAIN:
			result = outbound_actions.try_again(item, token=token)
		else:
			result = outbound_actions.ignore(item, reason=reason)
	else:
		result = {POST_JOURNAL: post_journal, LINK: link, IGNORE: ignore, TRY_AGAIN: try_again}[action](
			item, reason=reason, doctype=doctype, docname=docname, token=token
		)
	return {
		"item": item.name,
		"status": frappe.db.get_value("QuickBooks Review Item", item.name, "status"),
		**result,
	}


def act_many(names: list[str], action: str, reason: str | None = None) -> dict:
	"""A bulk action checks the permission of every row before it changes one. The work runs as a
	job, because each row can call QBO and a web request must stay short."""
	from quickbooks_migrate_sync.engine.outbound_actions import check_action

	items = [frappe.get_doc("QuickBooks Review Item", name) for name in names]
	for item in items:
		check(item)
		check_action(item, action, bulk=True)
	if action not in ACTIONS:
		frappe.throw(_("{0} is not a review action.").format(action), title=_("Unknown Action"))
	if action == IGNORE and not (reason or "").strip():
		frappe.throw(_("Enter a reason to ignore the item."), title=_("Reason Missing"))
	frappe.enqueue(
		"quickbooks_migrate_sync.engine.review_retry.run_many",
		queue="long",
		job_id=f"qbo-review-bulk::{frappe.generate_hash(length=8)}",
		deduplicate=True,
		enqueue_after_commit=True,
		names=names,
		action=action,
		reason=reason,
	)
	return {"queued": len(items)}


def keep_side(item, action: str) -> dict:
	from quickbooks_migrate_sync.engine.conflict_actions import keep

	result = keep(item, action)
	close(item, action, reason=_("{0} by {1}.").format(_(action), frappe.session.user))
	return result


def close(item, action: str, status: str = "Resolved", reason: str | None = None) -> None:
	item.db_set(
		{
			"status": status,
			"action_taken": action,
			"reason": reason,
			"resolved_by": frappe.session.user,
			"resolved_on": now_datetime(),
		}
	)


def post_journal(item, **_kwargs) -> dict:
	"""Post the item's amounts on their accounts. The party account line keeps the party."""
	from quickbooks_migrate_sync.engine.mapper import mark_inbound

	detail = frappe.parse_json(item.detail or "{}")
	connection = frappe.get_doc("QuickBooks Connection", item.connection)
	if detail.get("qbo_item"):
		# ERPNext posts stock only through a stock document, never through a Journal Entry.
		frappe.throw(
			_("Opening stock posts with a Stock Reconciliation, so enter it there and link it."),
			title=_("Stock Item"),
		)
	if detail.get("ledger_difference"):
		# A difference inside QBO (phase 8): a receivable line needs a party, and a stock account
		# takes only stock documents, so the user posts it with the right document.
		frappe.throw(
			_(
				"The difference is inside QuickBooks, so post it with a party or a stock document, then resolve this item; until then the checks subtract it."
			),
			title=_("Difference in QuickBooks"),
		)
	accounts = detail.get("accounts") or {}
	opening = not accounts and detail.get("account") and flt(detail.get("amount"))
	if opening:
		# An opening item: its amount on its account, against the temporary opening account.
		accounts = {
			detail["account"]: flt(detail["amount"]),
			connection.temporary_opening_account: -flt(detail["amount"]),
		}
		detail["date"] = str(connection.opening_date)
	if not accounts:
		frappe.throw(
			_("The review item has no amounts, so it cannot post a Journal Entry."), title=_("No Amounts")
		)
	if abs(sum(flt(v) for v in accounts.values())) > 0.005:
		frappe.throw(_("The amounts of the review item do not balance."), title=_("Not Balanced"))
	company = frappe.db.get_value("QuickBooks Connection", item.connection, "company")
	currency = frappe.get_cached_value("Company", company, "default_currency")
	foreign = [
		a
		for a in accounts
		if (frappe.get_cached_value("Account", a, "account_currency") or currency) != currency
	]
	if foreign:
		frappe.throw(
			_("The account {0} is in another currency, so post this item by hand.").format(foreign[0]),
			title=_("Another Currency"),
		)
	rows = []
	for account, amount in accounts.items():
		row = {
			"account": account,
			"debit_in_account_currency": flt(amount) if flt(amount) > 0 else 0,
			"credit_in_account_currency": -flt(amount) if flt(amount) < 0 else 0,
			"cost_center": frappe.get_cached_value("Company", company, "cost_center"),
		}
		if account == detail.get("account") and detail.get("party"):
			row.update({"party_type": detail["party_type"], "party": detail["party"]})
		rows.append(row)
	doc = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Opening Entry" if opening else "Journal Entry",
			"is_opening": "Yes" if opening else "No",
			"company": company,
			"posting_date": detail.get("date") or today(),
			"user_remark": item.summary,
			"accounts": rows,
			"qbo_connection": item.connection,
			"qbo_id": item.qbo_id,
		}
	)
	mark_inbound(doc)
	doc.insert()
	doc.submit()
	map_row(item, "Synced", doc.doctype, doc.name, POST_JOURNAL)
	close(item, POST_JOURNAL)
	return {"document": doc.name}


NOT_LINKED = ("Budget", "RecurringTransaction", "Attachable")


def link(item, doctype: str | None = None, docname: str | None = None, **_kwargs) -> dict:
	if not (doctype and docname and frappe.db.exists(doctype, docname)):
		frappe.throw(_("Select a document that exists."), title=_("Document Missing"))
	from quickbooks_migrate_sync.engine.registry import registry

	entry = registry.get(item.qbo_entity)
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
