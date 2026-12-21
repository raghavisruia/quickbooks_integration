"""The checks of the chart review that read the company: the default receivable and payable
accounts, and the standard accounts that nothing uses (design of 20 Dec 2026, OI-19)."""

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.setup.chart.checks_accounts import balance_note
from quickbooks_integration.setup.chart.standard import unused_standard

DEFAULT_TYPES = (("Accounts Receivable", _("Receivable")), ("Accounts Payable", _("Payable")))


class CompanyChecks:
	def defaults(self) -> dict | None:
		rows, use, keep_note, keep_rows = [], {}, [], []
		for kind, label in DEFAULT_TYPES:
			candidates = [
				r for r in self.ledgers if r.get("AccountType") == kind and r.get("Active") is not False
			]
			if len(candidates) < 2:
				continue
			current = candidates[0]
			best = max(candidates, key=lambda r: abs(flt(r.get("CurrentBalance"))))
			if best is current:
				continue
			use[kind] = best["Id"]
			keep_note.append(current.get("Name"))
			keep_rows.append(
				{
					"left": {
						"num": current.get("AcctNum"),
						"text": current.get("Name"),
						"note": balance_note(current),
					},
					"right": {
						"text": _("Default {0}: {1} · no change").format(label.lower(), current.get("Name"))
					},
				}
			)
			rows.append(
				{
					"left": {
						"num": best.get("AcctNum"),
						"text": best.get("Name"),
						"note": balance_note(best),
					},
					"right": {
						"old": current.get("Name"),
						"text": _("Default {0}: {1}").format(label.lower(), best.get("Name")),
					},
				}
			)
		if not rows:
			return None
		names = ", ".join(r["left"]["text"] for r in rows)
		return self.finding(
			"defaults",
			"defaults",
			_("Company Default Accounts"),
			_(
				"ERPNext uses the default receivable and payable accounts of the company for each new document that names no account. The rule: the account with the largest balance."
			),
			rows,
			{
				"id": "use",
				"title": _("Use the Main Account as the Default"),
				"why": _(
					"It holds the largest balance, so most QuickBooks documents use it. New documents that name no account then post to it."
				),
				"text": _("New documents post to {0}.").format(names),
				"effect": {"defaults": use},
			},
			{
				"id": "keep",
				"title": _("Keep the First Account"),
				"why": _("New documents post to {0}.").format(", ".join(keep_note)),
				"text": _("The defaults stay as they are."),
				"effect": {},
				"rows": keep_rows,
			},
		)

	def unused(self) -> dict | None:
		names = unused_standard(self.connection, self.records)
		if not names:
			return None
		labels = dict(
			frappe.get_all(
				"Account", filters={"name": ("in", names)}, fields=["name", "account_name"], as_list=True
			)
		)
		parents = dict(
			frappe.get_all(
				"Account", filters={"name": ("in", names)}, fields=["name", "parent_account"], as_list=True
			)
		)
		return self.finding(
			"unused",
			"unused",
			_("Unused Standard Accounts"),
			_(
				"ERPNext made these accounts from its standard chart when it made the company. Nothing posts to them."
			),
			[
				{
					"left": {"system": "erp", "text": labels[n], "note": _("0 entries")},
					"right": {
						"text": _("Turned off · {0}").format(
							frappe.db.get_value("Account", parents[n], "account_name")
						)
					},
				}
				for n in names
			],
			{
				"id": "off",
				"title": _("Turn Them Off"),
				"why": _(
					"Nothing posts to them. ERPNext keeps the accounts it needs, such as Round Off and Stock Adjustment."
				),
				"text": _("{0} standard accounts are turned off.").format(len(names)),
				"effect": {"off": names},
			},
			{
				"id": "keep",
				"title": _("Keep Them"),
				"why": _("They stay in the account lists."),
				"text": _("The {0} standard accounts stay as they are.").format(len(names)),
				"effect": {},
				"rows": [
					{
						"left": {"system": "erp", "text": labels[n], "note": _("0 entries")},
						"right": {
							"text": _("{0} · no change").format(
								frappe.db.get_value("Account", parents[n], "account_name")
							)
						},
					}
					for n in names
				],
			},
			limit=5,
			left_caption=_("Made with the Company"),
		)

	# ------------------------------------------------------------ shape
