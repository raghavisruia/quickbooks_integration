"""The proposed chart: where each QuickBooks account goes, and the choices of the user.

The plan lives on the connection (`chart_plan`, JSON):
- "qbo": the QuickBooks accounts as the step read them (the fields the rules and checks need),
- "decisions": the choice for each finding, with what it does to each account,
- "moves": accounts that the user moved, {account id: group id},
- "groups": groups that the user added, {group id: {label, parent}}.
The step reads QuickBooks once; each later call works from this copy, with no request.
"""

import json

import frappe
from frappe.utils import flt

from quickbooks_integration.engine.mapper import PATH_EXISTING, ref_value
from quickbooks_integration.setup.chart.groups import NEW_PREFIX, ChartGroups
from quickbooks_integration.setup.chart.rules import ROOT_OF_CLASSIFICATION, TARGETS, target_of, type_text

SNAPSHOT_FIELDS = (
	"Id",
	"Name",
	"AcctNum",
	"Classification",
	"AccountType",
	"AccountSubType",
	"Active",
	"CurrentBalance",
	"SubAccount",
	"FullyQualifiedName",
)
QBO_PREFIX = "qbo:"


def snapshot(records: list[dict]) -> list[dict]:
	rows = []
	for record in records:
		row = {k: record.get(k) for k in SNAPSHOT_FIELDS if record.get(k) is not None}
		parent = ref_value(record.get("ParentRef"))
		if parent:
			row["Parent"] = parent
		rows.append(row)
	return rows


def read_plan(connection) -> dict:
	try:
		plan = json.loads(connection.get("chart_plan") or "{}")
	except ValueError:
		plan = {}
	for key, default in (("qbo", []), ("decisions", {}), ("moves", {}), ("groups", {})):
		plan.setdefault(key, default)
	return plan


def write_plan(connection, plan: dict) -> None:
	connection.db_set("chart_plan", json.dumps(plan, separators=(",", ":")), update_modified=False)


def root_type(record: dict) -> str | None:
	return ROOT_OF_CLASSIFICATION.get(record.get("Classification"))


def has_children(record: dict, records: list[dict]) -> bool:
	return any(r.get("Parent") == record["Id"] for r in records)


def rule_target(record: dict, chart: ChartGroups) -> str | None:
	"""The group id of a top-level account by the rules."""
	return chart.place(target_of(record), root_type(record))


def placement(record: dict, plan: dict, chart: ChartGroups) -> str | None:
	"""The group id of an account: the user's move, else its QuickBooks parent, else the rules."""
	moved = plan["moves"].get(QBO_PREFIX + record["Id"])
	if moved:
		return moved
	if record.get("SubAccount") and record.get("Parent"):
		return QBO_PREFIX + record["Parent"]
	return rule_target(record, chart)


def money(value) -> str:
	return frappe.format_value(flt(value), {"fieldtype": "Currency"})


def build_tree(connection, plan: dict, entries: dict) -> dict:
	"""The groups and accounts of the proposed structure, for the tree on the screen."""
	from quickbooks_integration.setup.chart.effects import left_out, merged_away
	from quickbooks_integration.setup.chart.groups import USER_PREFIX

	chart = ChartGroups(connection.company)
	records = plan["qbo"]
	skipped = left_out(plan) | merged_away(plan)
	numbers = numbers_of(plan)
	groups = [{"id": g.name, "label": g.account_name, "parent": g.parent_account} for g in chart.groups]
	known = {g["id"] for g in groups}
	accounts = []
	used_new = set()

	def note_new(group_id):
		while group_id and group_id.startswith(NEW_PREFIX) and group_id not in used_new:
			used_new.add(group_id)
			group_id = chart.parent_of_new(group_id[len(NEW_PREFIX) :])

	for record in records:
		if record["Id"] in skipped:
			continue
		group_id = placement(record, plan, chart)
		note_new(group_id)
		qbo_id = QBO_PREFIX + record["Id"]
		if has_children(record, records):
			groups.append({"id": qbo_id, "label": record.get("Name"), "parent": group_id})
			continue
		moved = qbo_id in plan["moves"]
		accounts.append(
			{
				"id": qbo_id,
				"num": numbers.get(record["Id"]) or record.get("AcctNum") or "",
				"name": record.get("Name"),
				"group": group_id,
				"entries": entries.get(record["Id"]) or balance_text(record),
				"how": "moved" if moved else "rule",
				"rule": type_text(record),
				"active": record.get("Active", True),
			}
		)
	for group_id in sorted(used_new):
		key = group_id[len(NEW_PREFIX) :]
		groups.append(
			{"id": group_id, "label": TARGETS[key][0], "parent": chart.parent_of_new(key), "is_new": True}
		)
	for group_id, row in plan["groups"].items():
		if group_id.startswith(USER_PREFIX):
			groups.append({"id": group_id, "label": row["label"], "parent": row["parent"], "is_new": True})
	ledgers = [r for r in records if r["Id"] not in skipped and not has_children(r, records)]
	accounts.extend(standard_accounts(connection, plan, known, ledgers))
	return {"groups": groups, "accounts": accounts}


def balance_text(record: dict) -> str:
	"""Before the move ERPNext has no entries, so the tree shows the QuickBooks balance."""
	balance = abs(flt(record.get("CurrentBalance")))
	return money(balance) if balance else frappe._("No balance")


def standard_accounts(connection, plan: dict, known: set, records: list[dict]) -> list[dict]:
	"""The ledger accounts that ERPNext made with the company, in their groups. A QuickBooks account
	with the same name and root type takes over such an account in the move (path 1,
	mappers/masters/account.py existing_account), so the tree shows only the QuickBooks row."""
	from quickbooks_integration.setup.chart.effects import unused_turned_off

	off = unused_turned_off(plan)
	taken = (
		set()
		if connection.get("company_path") == PATH_EXISTING
		else {
			((r.get("Name") or "").lower(), ROOT_OF_CLASSIFICATION.get(r.get("Classification")))
			for r in records
		}
	)
	mapped = set(
		frappe.get_all(
			"QuickBooks Record Map",
			filters={"connection": connection.name, "qbo_entity": "Account"},
			pluck="document_name",
		)
	)
	rows = []
	for acc in frappe.get_all(
		"Account",
		filters={"company": connection.company, "is_group": 0},
		fields=["name", "account_name", "account_number", "parent_account", "disabled", "root_type"],
	):
		if acc.name in mapped or acc.parent_account not in known:
			continue
		if ((acc.account_name or "").lower(), acc.root_type) in taken:
			continue
		rows.append(
			{
				"id": acc.name,
				"num": acc.account_number or "",
				"name": acc.account_name,
				"group": acc.parent_account,
				"entries": "",
				"how": "standard",
				"rule": frappe._("ERPNext standard account"),
				"off": bool(acc.disabled) or acc.name in off,
			}
		)
	return rows


def numbers_of(plan: dict) -> dict:
	"""The account numbers that a decision gives: {QuickBooks Id: number}."""
	out = {}
	for decision in plan["decisions"].values():
		out.update(decision.get("numbers") or {})
	return out
