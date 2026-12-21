"""The actions of the Accounts step: read the accounts, decide each finding, move and add groups,
and apply the structure (design of 20 Dec 2026, OI-19). Nothing goes to QuickBooks."""

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from quickbooks_integration.setup.chart.findings import Checks
from quickbooks_integration.setup.chart.groups import USER_PREFIX
from quickbooks_integration.setup.chart.plan import QBO_PREFIX, build_tree, read_plan, snapshot, write_plan
from quickbooks_integration.setup.chart.rules import rule_cards


def load_accounts(connection, refresh: bool = False) -> dict:
	"""Read the QuickBooks accounts once (or again on refresh), then give the state of the step."""
	plan = read_plan(connection)
	if refresh or not plan["qbo"]:
		from quickbooks_integration.api.batch import read_lists
		from quickbooks_integration.api.client import QuickBooksClient
		from quickbooks_integration.setup.step_errors import quickbooks_errors

		with quickbooks_errors():
			records = read_lists(QuickBooksClient(connection), ("Account",))["Account"]
		plan["qbo"] = snapshot(records)
		write_plan(connection, plan)
	return chart_state(connection, plan)


def chart_state(connection, plan: dict | None = None) -> dict:
	plan = plan or read_plan(connection)
	checks = Checks(connection, plan)
	found = checks.all()
	tree = build_tree(connection, plan, entries_of(connection))
	top = [r for r in plan["qbo"] if not r.get("SubAccount")]
	return {
		"loaded": bool(plan["qbo"]),
		"qbo_count": len(plan["qbo"]),
		"group_count": len({a["group"] for a in tree["accounts"] if a["how"] != "standard"}),
		"top_count": len(top),
		"moved": len(plan["moves"]),
		"findings": found,
		"pending": sum(1 for f in found if not f["done"]),
		"ok_checks": checks.ok_checks(found),
		"tree": tree,
		"rules": rule_cards(),
		"applied_on": connection.get("chart_applied_on"),
	}


def entries_of(connection) -> dict:
	"""The GL entries of each QuickBooks account that ERPNext already holds: {QuickBooks Id: text}."""
	rows = frappe.get_all(
		"QuickBooks Record Map",
		filters={"connection": connection.name, "qbo_entity": "Account", "document_name": ("is", "set")},
		fields=["qbo_id", "document_name"],
	)
	if not rows:
		return {}
	counts = dict(
		frappe.get_all(
			"GL Entry",
			filters={"account": ("in", [r.document_name for r in rows]), "is_cancelled": 0},
			fields=["account", {"COUNT": "*", "as": "n"}],
			group_by="account",
			as_list=True,
		)
	)
	out = {}
	for row in rows:
		n = cint(counts.get(row.document_name))
		out[row.qbo_id] = _("1 entry") if n == 1 else _("{0} entries").format(n) if n else _("No entries")
	return out


def decide(connection, finding: str, pick: str, value: str | None = None, values: dict | None = None) -> dict:
	"""Store the choice for one finding. pick: "suggested" or "other"."""
	plan = read_plan(connection)
	row = next((f for f in Checks(connection, plan).all() if f["id"] == finding), None)
	if not row:
		frappe.throw(
			_("The finding {0} is not open, so read the accounts again.").format(finding),
			title=_("Finding Not Found"),
		)
	option = row["suggested"] if pick == "suggested" else row["other"]
	effect = dict(option["effect"])
	text = option["text"]
	if effect.get("numbers") is not None:
		effect["numbers"] = typed_numbers(effect["numbers"], value, values)
		if row["kind"] == "dup":
			text = _("The other account gets the number {0}.").format(", ".join(effect["numbers"].values()))
	plan["decisions"][finding] = {
		"pick": pick,
		"option": option["id"],
		"title": option["title"],
		"text": text,
		**effect,
	}
	write_plan(connection, plan)
	return chart_state(connection, plan)


def typed_numbers(numbers: dict, value: str | None, values: dict | None) -> dict:
	"""The numbers that the user typed take the place of the suggested ones."""
	out = dict(numbers)
	if values:
		out.update({k: str(v).strip() for k, v in values.items() if k in out and str(v).strip()})
	elif value and len(out) == 1:
		out = {next(iter(out)): str(value).strip()}
	return out


def undo(connection, finding: str) -> dict:
	plan = read_plan(connection)
	plan["decisions"].pop(finding, None)
	write_plan(connection, plan)
	return chart_state(connection, plan)


def move(connection, account: str, group: str) -> dict:
	plan = read_plan(connection)
	if not account.startswith(QBO_PREFIX):
		frappe.throw(
			_("Only an account from QuickBooks can move in this step."), title=_("Account Not Moved")
		)
	plan["moves"][account] = group
	write_plan(connection, plan)
	return chart_state(connection, plan)


def add_group(connection, parent: str, label: str) -> dict:
	label = (label or "").strip()
	if not label:
		frappe.throw(_("Type a name for the new group."), title=_("Name Missing"))
	plan = read_plan(connection)
	group_id = f"{USER_PREFIX}{len(plan['groups']) + 1}"
	plan["groups"][group_id] = {"label": label, "parent": parent}
	write_plan(connection, plan)
	return chart_state(connection, plan)


def apply_structure(connection) -> dict:
	"""Apply the structure. The accounts are made later, in the Taxes step, with this plan. When ERPNext
	already holds the accounts (a run again), a job moves them now."""
	plan = read_plan(connection)
	state = chart_state(connection, plan)
	if state["pending"]:
		frappe.throw(_("Resolve the items to review first."), title=_("Items Pending"))
	from quickbooks_integration.setup.chart.apply import apply_now, has_accounts

	if has_accounts(connection):
		frappe.enqueue(
			"quickbooks_integration.setup.chart.apply.apply_job",
			queue="long",
			connection_name=connection.name,
			job_id=f"qbo_chart::{connection.name}",
			deduplicate=True,
		)
	else:
		apply_now(connection, plan)
	connection.db_set("chart_applied_on", now_datetime())
	return {"next": "history"}
