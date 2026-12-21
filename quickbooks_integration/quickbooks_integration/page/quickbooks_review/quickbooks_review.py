"""Whitelisted methods of the Errors page, route quickbooks-review (engine/review_actions.py).

Reading needs read on the connection, so an Accounts Manager can read the page. Each action needs
write on the connection (review_actions.check).
"""

import json

import frappe
from frappe import _
from frappe.utils import cint

from quickbooks_integration.engine import monitor, review_actions
from quickbooks_integration.engine.field_map import unsynced_fields
from quickbooks_integration.engine.monitor_types import type_label

# The Errors page shows every open item in its group at once; 500 is its one page.
PAGE_LENGTHS = (20, 50, 100, 500)
PAGE_LENGTH = PAGE_LENGTHS[0]
CATEGORIES = (
	"Unsupported Structure",
	"Tax Not Mapped",
	"Total Mismatch",
	"Conflict",
	"Edit Held",
	"Closed Period",
	"Missing Mapping",
	"Region Limit",
)
FIELDS = [
	"name",
	"category",
	"direction",
	"record_map",
	"summary",
	"qbo_entity",
	"qbo_id",
	"qbo_total",
	"erpnext_total",
	"document_type",
	"document_name",
	"detail",
	"creation",
]


@frappe.whitelist(methods=["GET", "POST"])
def get_review(
	connection: str,
	category: str | None = None,
	start: int = 0,
	item: str | None = None,
	page_length: int = PAGE_LENGTH,
	search: str | None = None,
) -> dict:
	"""One page of open items. `item` shows that one item (a link from its form), with the counts of
	the whole connection; an item that is closed by now shows the tab instead. `search` is the text
	of the search box of the Document column: it filters the rows, not the counts."""
	frappe.has_permission("QuickBooks Connection", "read", connection, throw=True)
	base = {"connection": connection, "status": "Open"}
	counts = category_counts(base)
	item_category = item and frappe.db.get_value("QuickBooks Review Item", {**base, "name": item}, "category")
	if item_category:
		category, filters, total = item_category, {**base, "name": item}, 1
	elif category in CATEGORIES:
		filters, total = {**base, "category": category}, counts[category]
	else:
		category, filters, total = "All", base, counts["All"]
	plain = len(filters)
	filters, or_filters = search_of(filters, search if not item_category else None)
	# A search changes the total of the tab; the grouped counts do not know it.
	if or_filters or len(filters) > plain:
		total = frappe.get_all(
			"QuickBooks Review Item",
			filters=filters,
			or_filters=or_filters,
			fields=[{"COUNT": "*", "as": "n"}],
		)[0].n
	length = cint(page_length) if cint(page_length) in PAGE_LENGTHS else PAGE_LENGTH
	# A page past the end (an action closed its last rows) shows the last page.
	start = min(max(cint(start), 0), max(total - 1, 0) // length * length)
	rows = frappe.get_all(
		"QuickBooks Review Item",
		filters=filters,
		or_filters=or_filters,
		fields=FIELDS,
		order_by="creation desc",
		start=start,
		page_length=length,
	)
	can_act = bool(frappe.has_permission("QuickBooks Connection", "write", connection))
	describe(connection, rows, can_act)
	return {
		"counts": counts,
		"rows": rows,
		"total": total,
		"start": start,
		"page_length": length,
		"category": category,
		"item": item if item_category else None,
		"can_act": can_act,
		"company": frappe.db.get_value("QuickBooks Connection", connection, "company"),
		"unsynced_fields": unsynced_fields(connection),
	}


# The columns of the table that the search boxes filter with a plain LIKE.
LIKE_COLUMNS = ("summary", "qbo_total", "erpnext_total")


def search_of(filters: dict, search) -> tuple[list, list | None]:
	"""The filters of the page with the search boxes of the table. The Document box matches the
	ERPNext document or the QuickBooks ID. The boxes filter the rows, not the counts of the tabs."""
	terms = monitor.parse_search(search)
	conditions = monitor.as_list(filters)
	or_filters = None
	if text := terms.get("document"):
		or_filters = [["document_name", "like", f"%{text}%"], ["qbo_id", "like", f"%{text}%"]]
	for column in LIKE_COLUMNS:
		if text := terms.get(column):
			value = text.replace(",", "").lstrip("$€£ ") if column != "summary" else text
			conditions.append([column, "like", f"%{value}%"])
	return conditions, or_filters


def category_counts(base: dict) -> dict:
	"""The open items of each category, from one grouped read. All is their sum."""
	grouped = frappe.get_all(
		"QuickBooks Review Item",
		filters=base,
		fields=["category", {"COUNT": "*", "as": "count"}],
		group_by="category",
	)
	counts = dict.fromkeys(CATEGORIES, 0)
	counts.update({row.category: row.count for row in grouped})
	counts["All"] = sum(counts.values())
	return counts


def describe(connection: str, rows: list, can_act: bool) -> None:
	"""What the page shows of each row: the record in plain words, its links, its currency, and the
	actions that fit it. The raw detail stays on the server."""
	doc = frappe.get_doc("QuickBooks Connection", connection)
	base = monitor.qbo_base(doc)
	currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	documents = mapped_documents(connection, [r for r in rows if not r.document_name])
	for row in rows:
		detail = frappe.parse_json(row.pop("detail") or "{}")
		if not row.document_name and (row.qbo_entity, row.qbo_id) in documents:
			# A held edit has its document on the record map row: the page links it too.
			row.document_type, row.document_name = documents[(row.qbo_entity, row.qbo_id)]
		row["type_label"] = type_label(row.qbo_entity) if row.qbo_entity else _(row.document_type or "")
		row["qbo_url"] = qbo_link(base, row)
		row["currency"] = detail.get("currency") or currency
		row["actions"] = review_actions.actions_of(row, detail) if can_act else []
		if review_actions.LINK in row["actions"]:
			row["link_doctypes"] = review_actions.link_doctypes(row, detail)


def mapped_documents(connection: str, rows: list) -> dict:
	"""The ERPNext document of each record that has one, from one read."""
	ids = [r.qbo_id for r in rows if r.qbo_id]
	if not ids:
		return {}
	return {
		(m.qbo_entity, m.qbo_id): (m.document_type, m.document_name)
		for m in frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": connection, "qbo_id": ("in", ids), "document_name": ("is", "set")},
			fields=["qbo_entity", "qbo_id", "document_type", "document_name"],
		)
	}


def qbo_link(base: str, row) -> str | None:
	"""The QuickBooks page of the record. A record with no page of its own (an opening balance, a
	budget) gets no link, because the home page of QuickBooks would not show it."""
	in_qbo = row.qbo_entity in monitor.QBO_PAGES or row.qbo_entity in monitor.PARTY_PAGES
	return monitor.qbo_url(base, row.qbo_entity, row.qbo_id) if in_qbo and row.qbo_id else None


@frappe.whitelist(methods=["GET", "POST"])
def get_exceptions(connection: str) -> dict:
	"""The Exceptions page of 20 Dec 2026: the summary, the data patterns and the records."""
	from quickbooks_integration.engine.patterns_view import exceptions

	return exceptions(connection)


@frappe.whitelist(methods=["GET", "POST"])
def get_pattern(connection: str, pattern: str) -> dict:
	from quickbooks_integration.engine.patterns_view import pattern_detail

	return pattern_detail(connection, pattern)


@frappe.whitelist(methods=["POST"])
def save_pattern(connection: str, pattern: str, fix: str) -> dict:
	"""Approve the suggestion of a pattern, or choose or change its fix."""
	from quickbooks_integration.engine.pattern_rules import save_rule

	return save_rule(connection, pattern, fix)


@frappe.whitelist(methods=["POST"])
def continue_sync(connection: str) -> dict:
	from quickbooks_integration.engine.patterns_view import continue_sync as go_on

	return go_on(connection)


@frappe.whitelist(methods=["POST"])
def review_action(
	name: str,
	action: str,
	reason: str | None = None,
	doctype: str | None = None,
	docname: str | None = None,
) -> dict:
	return review_actions.act(name, action, reason=reason, doctype=doctype, docname=docname)


@frappe.whitelist(methods=["POST"])
def review_bulk(names: str | list, action: str, reason: str | None = None) -> dict:
	return review_actions.act_many(json.loads(names) if isinstance(names, str) else names, action, reason)
