"""The fixes of the data patterns (Exceptions page, design of 20 Dec 2026).

Approve once, then automatic (owner decision of 20 Dec 2026): a pattern with a suggestion waits on
the Auto-Resolved tab until the user approves it. A pattern with no suggestion waits on the Manual
Review tab until the user chooses a fix. The approval or the choice is a QuickBooks Pattern Rule.
Then the fix runs on the records that wait, and on each later record of the pattern as soon as the
sync sends it to review. The user can change the fix of a rule; the new fix runs the same way.

Nothing goes to QuickBooks: a fix changes an ERPNext setting, reads a record again, or closes its
item with a reason.
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.engine import review_actions
from quickbooks_integration.engine.patterns import BY_ID, DISCOUNT, KEEP, SKIP, pattern_of

RULE = "QuickBooks Pattern Rule"
ITEM = "QuickBooks Review Item"
# The states of a pattern on the page.
MANUAL, AWAITING, APPROVED = "manual", "awaiting", "approved"
ITEM_FIELDS = ["name", "category", "summary", "detail", "qbo_entity", "qbo_id", "qbo_total", "erpnext_total", "direction", "document_type", "document_name", "record_map", "creation"]


def rules_of(connection: str) -> dict:
	"""The rule of each pattern of the connection, by pattern id. A site that has not migrated since
	the rules came has none yet."""
	if not frappe.db.table_exists(RULE):
		return {}
	return {
		r.pattern: r
		for r in frappe.get_all(RULE, filters={"connection": connection}, fields=["name", "pattern", "fix", "approved_by", "approved_on"])
	}


def open_items(connection: str) -> list:
	return frappe.get_all(ITEM, filters={"connection": connection, "status": "Open"}, fields=ITEM_FIELDS, order_by="creation desc")


def classify(items: list) -> tuple[dict, list]:
	"""The items of each pattern, and the items that fit no pattern."""
	by_pattern, single = {}, []
	for item in items:
		pattern = pattern_of(item)
		if pattern:
			by_pattern.setdefault(pattern.id, []).append(item)
		else:
			single.append(item)
	return by_pattern, single


def state_of(pattern, rule) -> str:
	if rule:
		return APPROVED
	return AWAITING if pattern.suggestion else MANUAL


def chosen_fix(pattern, rule) -> str | None:
	"""The fix that runs: the rule's, else the suggestion that waits for approval."""
	return rule.fix if rule else pattern.suggestion


def save_rule(connection: str, pattern_id: str, fix: str) -> dict:
	"""Approve the suggestion, choose a fix, or change the fix of a pattern. Then the fix runs on the
	records that wait (a job)."""
	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	pattern = BY_ID.get(pattern_id)
	if not pattern:
		frappe.throw(_("{0} is not a data pattern.").format(pattern_id), title=_("Unknown Pattern"))
	if not pattern.option(fix):
		frappe.throw(_("{0} is not a fix of this pattern.").format(fix), title=_("Unknown Fix"))
	name = frappe.db.get_value(RULE, {"connection": connection, "pattern": pattern_id})
	doc = frappe.get_doc(RULE, name) if name else frappe.new_doc(RULE)
	doc.update({"connection": connection, "pattern": pattern_id, "fix": fix, "approved_by": frappe.session.user, "approved_on": now_datetime()})
	doc.save(ignore_permissions=True)
	waiting = [i.name for i in open_items(connection) if (p := pattern_of(i)) and p.id == pattern_id]
	queued = run_fix(connection, pattern, fix, waiting)
	return {"rule": doc.name, "waiting": len(waiting), "queued": queued}


def run_fix(connection: str, pattern, fix: str, names: list[str]) -> int:
	"""Run a fix on items: change the setting it needs, then retry or skip the items as one job.
	Returns how many items the job takes."""
	option = pattern.option(fix)
	if not option or option.kind == KEEP or not names:
		return 0
	if option.kind == DISCOUNT:
		frappe.db.set_single_value("Selling Settings", "enable_discount_accounting", 1)
	if option.kind == SKIP:
		action, reason = review_actions.IGNORE, _("Skipped by the rule of the pattern {0}.").format(_(pattern.title))
	else:
		action, reason = review_actions.TRY_AGAIN, None
	fits = [n for n in names if action in review_actions.actions_of(frappe.get_doc(ITEM, n))]
	if not fits:
		return 0
	frappe.enqueue(
		"quickbooks_integration.engine.review_retry.run_many",
		queue="long",
		job_id=f"qbo-pattern::{connection}::{pattern.id}::{frappe.generate_hash(length=6)}",
		enqueue_after_commit=True,
		names=fits,
		action=action,
		reason=reason,
	)
	return len(fits)


def on_new_item(item) -> None:
	"""A later record of a pattern with an approved rule: its fix runs at once. Only a new item: a
	retry that stays in review updates its item, so a fix never runs in a loop."""
	pattern = pattern_of(item)
	if not pattern:
		return
	fix = frappe.db.get_value(RULE, {"connection": item.connection, "pattern": pattern.id}, "fix")
	if fix:
		run_fix(item.connection, pattern, fix, [item.name])

