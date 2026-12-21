"""The checks of the chart review. Each check reads the shape of the data only, never one client's
account names (design of 20 Dec 2026, OI-19).

A finding has rows (the accounts as QuickBooks has them, and as ERPNext will hold them), a
suggested option and one other option. `decide` stores what the chosen option does to each
account; the mapper and the apply job read it (apply.py).
"""

import frappe
from frappe import _

from quickbooks_integration.setup.chart.checks_accounts import AccountChecks
from quickbooks_integration.setup.chart.checks_company import CompanyChecks
from quickbooks_integration.setup.chart.groups import ChartGroups
from quickbooks_integration.setup.chart.plan import has_children, rule_target
from quickbooks_integration.setup.chart.rules import TARGETS


class Checks(AccountChecks, CompanyChecks):
	"""The findings of one plan."""

	def __init__(self, connection, plan: dict):
		self.connection = connection
		self.plan = plan
		self.records = plan["qbo"]
		self.chart = ChartGroups(connection.company)
		self.ledgers = [r for r in self.records if not has_children(r, self.records)]

	def group_label(self, record: dict) -> str:
		group = rule_target(record, self.chart)
		if group and group.startswith("new:"):
			return TARGETS[group[4:]][0]
		return frappe.db.get_value("Account", group, "account_name") or group or ""

	def all(self) -> list[dict]:
		found = [self.deleted(), *self.duplicates(), self.no_number(), self.defaults(), self.unused()]
		return [f for f in found if f]

	def ok_checks(self, found: list[dict]) -> list[str]:
		ids = {f["kind"] for f in found}
		texts = {
			"deleted": _("No deleted account without a balance."),
			"dup": _("Each account number is used once."),
			"nonum": _("The accounts have numbers, or the company uses none."),
			"defaults": _("The default receivable and payable accounts are the main ones."),
			"unused": _("Each standard account is in use, or the chart is your own."),
		}
		return [text for kind, text in texts.items() if kind not in ids]

	# ------------------------------------------------------------ checks

	def finding(self, fid, kind, label, hint, rows, suggested, other, limit=None, left_caption=None) -> dict:
		decision = self.plan["decisions"].get(fid)
		# The rows show the chosen option: the suggested one until the user picks the other one.
		if decision and decision.get("option") == other["id"] and other.get("rows"):
			rows = other["rows"]
		elif decision and decision.get("numbers"):
			# A chosen number shows as text, no more as a field.
			rows = [
				{
					**row,
					"right": {
						"text": _("{0} · {1}").format(
							decision["numbers"].get(row["right"]["input"]["id"], ""), row["right"]["text"]
						)
					},
				}
				if row["right"].get("input")
				else row
				for row in rows
			]
		other = {k: v for k, v in other.items() if k != "rows"}
		return {
			"id": fid,
			"kind": kind,
			"heading": label,
			"hint": hint,
			"rows": rows,
			"limit": limit,
			"left_caption": left_caption,
			"suggested": suggested,
			"other": other,
			"done": {"title": decision["title"], "text": decision["text"]} if decision else None,
		}
