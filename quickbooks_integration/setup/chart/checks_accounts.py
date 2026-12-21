"""The checks of the chart review that read the QuickBooks accounts: deleted accounts with no
balance, one number on two accounts, and accounts with no number (design of 20 Dec 2026, OI-19)."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from quickbooks_integration.setup.chart.plan import root_type, rule_target

ROOT_BASE = {"Asset": 10000, "Liability": 20000, "Equity": 30000, "Income": 40000, "Expense": 60000}


class AccountChecks:
	def deleted(self) -> dict | None:
		rows = [
			r for r in self.ledgers if r.get("Active") is False and abs(flt(r.get("CurrentBalance"))) < 0.005
		]
		if not rows:
			return None
		ids = [r["Id"] for r in rows]
		return self.finding(
			"deleted",
			"deleted",
			_("Deleted in QuickBooks, Not Used"),
			_(
				"QuickBooks keeps a deleted account as inactive, because older transactions can point to it. These have no balance."
			),
			[
				{
					"left": {"num": r.get("AcctNum"), "text": r.get("Name"), "note": _("Inactive")},
					"right": {"old": self.group_label(r), "text": _("Left out"), "note": _("No balance")},
				}
				for r in rows
			],
			{
				"id": "out",
				"title": _("Leave Them Out"),
				"why": _(
					"QuickBooks deleted them and no balance is on them, so the chart is cleaner without them. No balance changes."
				),
				"text": _("The {0} deleted accounts are left out.").format(len(rows)),
				"effect": {"out": ids},
			},
			{
				"id": "off",
				"title": _("Keep Them Turned Off"),
				"why": _("They come in, turned off, so no new document can use them."),
				"text": _("The {0} deleted accounts come in, turned off.").format(len(rows)),
				"effect": {},
				"rows": [
					{
						"left": {"num": r.get("AcctNum"), "text": r.get("Name"), "note": _("Inactive")},
						"right": {
							"text": _("Turned off · {0}").format(self.group_label(r)),
							"note": _("No balance"),
						},
					}
					for r in rows
				],
			},
		)

	def duplicates(self) -> list[dict]:
		by_number: dict[str, list[dict]] = {}
		for record in self.records:
			if record.get("AcctNum"):
				by_number.setdefault(str(record["AcctNum"]), []).append(record)
		used = {str(r["AcctNum"]) for r in self.records if r.get("AcctNum")}
		out = []
		for number, rows in by_number.items():
			if len(rows) < 2:
				continue
			main = max(rows, key=lambda r: (r.get("Active") is not False, abs(flt(r.get("CurrentBalance")))))
			others = [r for r in rows if r is not main]
			free = next_numbers(number, used, len(others))
			chosen = (self.plan["decisions"].get("dup:" + number) or {}).get("numbers") or {}
			table = [
				{
					"left": {"num": number, "text": main.get("Name"), "note": balance_note(main)},
					"right": {"text": _("{0} · {1} · no change").format(number, self.group_label(main))},
				}
			]
			table += [
				{
					"left": {"num": number, "text": r.get("Name"), "note": balance_note(r)},
					"right": {
						"old": self.group_label(r),
						"text": _("Entries move to {0}, then off").format(number),
					},
				}
				for r in others
			]
			out.append(
				self.finding(
					"dup:" + number,
					"dup",
					_("Same Number Twice"),
					_("Two accounts carry the same account number. ERPNext needs each number once."),
					table,
					{
						"id": "merge",
						"title": _("Move the Entries"),
						"why": _(
							"It is one account in two places. A Journal Entry moves the entries of the second account to the first one, then the second account is turned off."
						),
						"text": _("A Journal Entry moves the entries of {0} to {1} {2}.").format(
							others[0].get("Name"), number, main.get("Name")
						),
						"effect": {"merge": {r["Id"]: main["Id"] for r in others}},
					},
					{
						"id": "renumber",
						"title": _("Give the Other Account a New Number"),
						"why": _("Both accounts stay, and the other account gets its own number."),
						"input": {"label": _("New number"), "value": free[0]},
						"text": "",
						"effect": {"numbers": {r["Id"]: n for r, n in zip(others, free, strict=True)}},
						"rows": table[:1]
						+ [
							{
								"left": {"num": number, "text": r.get("Name"), "note": balance_note(r)},
								"right": {
									"old": number,
									"text": _("{0} · {1}").format(
										chosen.get(r["Id"]) or n, self.group_label(r)
									),
								},
							}
							for r, n in zip(others, free, strict=True)
						],
					},
				)
			)
		return out

	def no_number(self) -> dict | None:
		missing = [r for r in self.ledgers if not r.get("AcctNum")]
		if not missing or len(missing) * 2 > len(self.ledgers):
			return None
		suggested = self.suggest_numbers(missing)
		return self.finding(
			"nonum",
			"nonum",
			_("Accounts with No Number"),
			_(
				"Most QuickBooks accounts of this company have a number. These do not, so they sort apart from their group."
			),
			[
				{
					"left": {"text": r.get("Name"), "note": _("No number")},
					"right": {
						"text": self.group_label(r),
						"input": {"id": r["Id"], "value": suggested[r["Id"]]},
					},
				}
				for r in missing
			],
			{
				"id": "num",
				"title": _("Give These Numbers"),
				"why": _(
					"Each one gets the next free number of its group, so it sorts with its group. You can type another number."
				),
				"text": _("{0} accounts get a number.").format(len(missing)),
				"effect": {"numbers": suggested},
			},
			{
				"id": "keep",
				"title": _("Keep without Numbers"),
				"why": _("They sort at the end of each group."),
				"text": _("The {0} accounts keep no number.").format(len(missing)),
				"effect": {},
				"rows": [
					{
						"left": {"text": r.get("Name"), "note": _("No number")},
						"right": {"text": _("{0} · no number").format(self.group_label(r))},
					}
					for r in missing
				],
			},
			limit=5,
		)

	def suggest_numbers(self, missing: list[dict]) -> dict:
		used = {str(r["AcctNum"]) for r in self.records if r.get("AcctNum")}
		by_group: dict[str, list[int]] = {}
		for record in self.records:
			if record.get("AcctNum") and str(record["AcctNum"]).isdigit():
				by_group.setdefault(rule_target(record, self.chart) or "", []).append(int(record["AcctNum"]))
		out = {}
		for record in missing:
			numbers = by_group.get(rule_target(record, self.chart) or "")
			start = min(numbers) if numbers else ROOT_BASE.get(root_type(record), 90000)
			candidate = start + 10
			while str(candidate) in used:
				candidate += 10
			used.add(str(candidate))
			out[record["Id"]] = str(candidate)
		return out


def balance_note(record: dict) -> str:
	# QuickBooks keeps a liability balance as a negative number; the screen shows the amount.
	balance = abs(flt(record.get("CurrentBalance")))
	return frappe.format_value(balance, {"fieldtype": "Currency"}) if balance else _("No balance")


def next_numbers(number: str, used: set, count: int) -> list[str]:
	out = []
	candidate = cint(number) if number.isdigit() else 0
	while len(out) < count:
		candidate += 1
		if str(candidate) not in used:
			out.append(str(candidate))
			used.add(str(candidate))
	return out
