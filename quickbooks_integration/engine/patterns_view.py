"""What the Exceptions page shows (design of 20 Dec 2026): the summary, the data patterns, and the
individual records of a connection. The page reads it with one call.

- Manual Review: the patterns that wait for the user's choice, and the records that fit no pattern,
  grouped by their category.
- Auto-Resolved: the patterns with a fix: a suggestion that waits for approval, or an approved rule.
"""

import frappe
from frappe import _, _lt
from frappe.utils import cint, flt

from quickbooks_integration.engine import pattern_rules
from quickbooks_integration.engine.field_map import unsynced_fields
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.patterns import BY_ID, GROUPS, PATTERNS

# The categories of the Individual Records section, in the order of the design, with their words.
CATEGORIES = (
	("Tax Not Mapped", _lt("Tax Code Not Mapped"), _lt("These documents use a tax that has no match in the other system. Map it once, and each document that uses it can sync.")),
	("Missing Mapping", _lt("Account Not Mapped"), _lt("An account of these records has no match in ERPNext. Map it, then try again.")),
	("Edit Held", _lt("Changed After Posting"), _lt("These documents changed in QuickBooks after posting, and they have payments in ERPNext, so the change cannot apply by itself. Update them in ERPNext, then try again.")),
	("Conflict", _lt("Changed on Both Sides"), _lt("The record changed in both systems. Keep one of the two versions.")),
	("Total Mismatch", _lt("Totals Differ"), _lt("The total in ERPNext differs from the total in QuickBooks. Check the lines and the taxes, then try again.")),
	("Closed Period", _lt("Closed Period"), _lt("These records fall in a closed accounting period. Open the period, or post them as a journal entry.")),
	("Unsupported Structure", _lt("Cannot Copy as Is"), _lt("ERPNext cannot hold these records as they are in QuickBooks. Edit them in QuickBooks, or skip them.")),
	("Region Limit", _lt("Not Supported in This Country"), _lt("ERPNext does not support these records for the country of this company. Skip them, or post them as a journal entry.")),
)
SAMPLES = 5


def text(value) -> str:
	return str(value) if value is not None else ""


def lines_of(detail: dict) -> list:
	"""The amounts of an item on its accounts, for the tables of the page."""
	return [[account, flt(amount, 2)] for account, amount in (detail.get("accounts") or {}).items()]


def pattern_summary(pattern, items: list, rule) -> dict:
	"""One row of the Data Patterns section, or one card of the Auto-Resolved tab."""
	accounts = {a for i in items for a in (frappe.parse_json(i.detail or "{}").get("accounts") or {})}
	types = sorted({type_label(i.qbo_entity) for i in items if i.qbo_entity})
	fix = pattern_rules.chosen_fix(pattern, rule)
	option = pattern.option(fix)
	return {
		"id": pattern.id,
		"group": pattern.group,
		"title": text(pattern.title),
		"why": text(pattern.why),
		"rule": text(pattern.rule),
		"state": pattern_rules.state_of(pattern, rule),
		"fix": fix,
		"fix_label": text(option.label) if option else "",
		"approved_by": rule.approved_by if rule else None,
		"count": len(items),
		"types": ", ".join(types),
		"amount": flt(sum(flt(i.qbo_total) for i in items), 2),
		"accounts": len(accounts),
	}


def exceptions(connection: str) -> dict:
	"""Everything the list of the page needs, from one read of the open items."""
	from quickbooks_integration.quickbooks_integration.page.quickbooks_review.quickbooks_review import describe

	frappe.has_permission("QuickBooks Connection", "read", connection, throw=True)
	doc = frappe.get_doc("QuickBooks Connection", connection)
	items = pattern_rules.open_items(connection)
	by_pattern, single = pattern_rules.classify(items)
	rules = pattern_rules.rules_of(connection)
	patterns = [pattern_summary(p, by_pattern[p.id], rules.get(p.id)) for p in PATTERNS if p.id in by_pattern]
	can_act = bool(frappe.has_permission("QuickBooks Connection", "write", connection))
	for row in single:
		row["lines"] = lines_of(frappe.parse_json(row.detail or "{}"))
	describe(connection, single, can_act)
	manual = [p for p in patterns if p["state"] == pattern_rules.MANUAL]
	auto = [p for p in patterns if p["state"] != pattern_rules.MANUAL]
	return {
		"patterns": patterns,
		"records": single,
		"groups": [{"id": g, "label": text(label), "why": text(why)} for g, label, why in GROUPS],
		"categories": [{"id": c, "label": text(label), "why": text(why)} for c, label, why in CATEGORIES],
		"summary": {
			"manual": len(manual) + len(single),
			"manual_patterns": len(manual),
			"manual_other": len(single),
			"manual_records": sum(p["count"] for p in manual) + len(single),
			"auto": len(auto),
			"awaiting": len([p for p in auto if p["state"] == pattern_rules.AWAITING]),
		},
		"paused": cint(doc.paused),
		# D38, P9-S08: the custom fields with no Field Map row, for the note at the top of the page.
		"unsynced_fields": unsynced_fields(connection),
		"can_act": can_act,
		"company": doc.company,
		"currency": frappe.get_cached_value("Company", doc.company, "default_currency") if doc.company else None,
	}


def pattern_detail(connection: str, pattern_id: str) -> dict:
	"""The pattern screen: the pattern, its fixes, and up to five of its records as samples."""
	from quickbooks_integration.quickbooks_integration.page.quickbooks_review.quickbooks_review import describe

	frappe.has_permission("QuickBooks Connection", "read", connection, throw=True)
	pattern = BY_ID.get(pattern_id)
	if not pattern:
		frappe.throw(_("{0} is not a data pattern.").format(pattern_id), title=_("Unknown Pattern"))
	items = pattern_rules.classify(pattern_rules.open_items(connection))[0].get(pattern_id, [])
	rule = pattern_rules.rules_of(connection).get(pattern_id)
	samples = items[:SAMPLES]
	for row in samples:
		detail = frappe.parse_json(row.detail or "{}")
		row["lines"] = lines_of(detail)
		row["date"] = detail.get("date")
	describe(connection, samples, False)
	return {
		**pattern_summary(pattern, items, rule),
		"intro": text(pattern.intro),
		"question": text(pattern.question),
		"suggestion": pattern.suggestion,
		"options": [{"id": o.id, "kind": o.kind, "label": text(o.label), "description": text(o.description)} for o in pattern.options],
		"samples": samples,
		"can_act": bool(frappe.has_permission("QuickBooks Connection", "write", connection)),
	}


def continue_sync(connection: str) -> dict:
	"""The sync of a paused connection goes on once no record waits for the user's choice."""
	frappe.has_permission("QuickBooks Connection", "write", connection, throw=True)
	if exceptions(connection)["summary"]["manual"]:
		frappe.throw(_("Resolve the Manual Review items first."), title=_("Items Wait for You"))
	doc = frappe.get_doc("QuickBooks Connection", connection)
	return doc.set_paused(0)
