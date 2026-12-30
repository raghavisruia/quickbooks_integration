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

from quickbooks_integration.engine import record_map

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
	# The row lock makes two clicks, or two managers, run one action: the second sees the item
	# closed (phase 10 review).
	item = frappe.get_doc("QuickBooks Review Item", name, for_update=True)
	check(item)
	if action not in ACTIONS:
		frappe.throw(_("{0} is not a review action.").format(action), title=_("Unknown Action"))
	from quickbooks_integration.engine import outbound_actions
	from quickbooks_integration.engine.review_retry import try_again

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
	after = frappe.db.get_value("QuickBooks Review Item", item.name, ["status", "summary"], as_dict=True)
	# The page says what happened: the new summary of an item that stays open, or the reason of a
	# record that failed again.
	outcome = {"item": item.name, "status": after.status, "summary": after.summary, **result}
	if result.get("result") == "Failed":
		outcome["reason"] = failure_reason(item)
	return outcome


def act_many(names: list[str], action: str, reason: str | None = None) -> dict:
	"""A bulk action checks the permission of every row before it changes one. The work runs as a
	job, because each row can call QBO and a web request must stay short."""
	from quickbooks_integration.engine.outbound_actions import check_action

	items = [frappe.get_doc("QuickBooks Review Item", name) for name in names]
	if action not in ACTIONS:
		frappe.throw(_("{0} is not a review action.").format(action), title=_("Unknown Action"))
	for item in items:
		check(item)
		check_action(item, action, bulk=True)
		# The page sends only the rows that take the action; a row that changed since is refused
		# before any row changes.
		if action not in actions_of(item):
			frappe.throw(
				_("{0} does not fit the item {1}, so clear its tick and try again.").format(
					_(action), item.name
				),
				title=_("Action Does Not Fit"),
			)
	if action == IGNORE and not (reason or "").strip():
		frappe.throw(_("Enter a reason to ignore the item."), title=_("Reason Missing"))
	frappe.enqueue(
		"quickbooks_integration.engine.review_retry.run_many",
		queue="long",
		job_id=f"qbo-review-bulk::{frappe.generate_hash(length=8)}",
		deduplicate=True,
		enqueue_after_commit=True,
		names=names,
		action=action,
		reason=reason,
	)
	return {"queued": len(items)}


def actions_of(item, detail: dict | None = None) -> list[str]:
	"""The actions that fit the item, in the order the row shows them. act() refuses each other action
	with a message, so the page offers no press that can only fail."""
	from quickbooks_integration.engine.outbound_actions import CONFLICT, is_outbound
	from quickbooks_integration.engine.registry import registry

	if item.category == CONFLICT:
		return [KEEP_QBO, KEEP_ERPNEXT]
	if is_outbound(item):
		return [TRY_AGAIN, IGNORE]
	if detail is None:
		detail = frappe.parse_json(item.detail or "{}")
	entry = registry.get(item.qbo_entity)
	actions = []
	if (
		entry
		and entry.kind == "transaction"
		and detail.get("scope") == "history"
		and not detail.get("opening")
	):
		actions.append(TRY_AGAIN)
	if journal_fits(detail):
		actions.append(POST_JOURNAL)
	if item.category != "Edit Held" and not detail.get("opening") and item.qbo_entity not in NOT_LINKED:
		actions.append(LINK)
	return [*actions, IGNORE]


def journal_fits(detail: dict) -> bool:
	"""The rules of post_journal that the detail alone decides."""
	if detail.get("qbo_item") or detail.get("ledger_difference"):
		return False
	accounts = detail.get("accounts") or {}
	if accounts:
		return abs(sum(flt(v) for v in accounts.values())) <= 0.005
	return bool(detail.get("account") and flt(detail.get("amount")))


def link_doctypes(item, detail: dict) -> list[str]:
	"""The document types that "Link to an existing document" accepts for the item. Opening stock
	posts with a Stock Reconciliation (a Journal Entry where stock is not perpetual), and a master's
	own form has no submitted state."""
	from quickbooks_integration.engine.registry import registry

	if detail.get("qbo_item"):
		return ["Stock Reconciliation", "Journal Entry"]
	entry = registry.get(item.qbo_entity)
	own = entry.doctype if entry and entry.kind == "transaction" else None
	return list(dict.fromkeys(d for d in (own, "Journal Entry", "Payment Entry") if d))


def failure_reason(item) -> str | None:
	name = item.record_map or frappe.db.get_value(
		"QuickBooks Record Map",
		{"connection": item.connection, "qbo_entity": item.qbo_entity, "qbo_id": item.qbo_id},
	)
	return name and frappe.db.get_value("QuickBooks Record Map", name, "reason")


def keep_side(item, action: str) -> dict:
	from quickbooks_integration.engine.conflict_actions import keep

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
	from quickbooks_integration.engine.mapper import mark_inbound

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


NOT_LINKED = ("Budget", "RecurringTransaction", "Attachable", "Address")


# Split out to keep each file under 300 lines (SPEC 4.3.16, phase 10).
from quickbooks_integration.engine.review_link import ignore, link, map_row
