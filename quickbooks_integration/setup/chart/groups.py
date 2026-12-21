"""The ERPNext groups that the placement rules put the QuickBooks accounts in.

A target resolves in this order: a group of the root type with the account type of the target
(Bank, Receivable, Payable, ...), then a group with one of the names of the target in the ERPNext
chart templates. A target that ERPNext makes on demand ("new") becomes a group under its parent
target. When a ledger account already has the name of a new group (the "Standard" chart has a
ledger "Cost of Goods Sold"), the accounts go into the group of that ledger. A target that the chart
cannot hold falls back to the root group of its root type, as before the review.
"""

import frappe
from frappe import _

from quickbooks_integration.engine.mapper import mark_inbound
from quickbooks_integration.setup.chart.rules import TARGETS

NEW_PREFIX = "new:"
USER_PREFIX = "user:"


class ChartGroups:
	"""The group accounts of one company, read once."""

	def __init__(self, company: str):
		self.company = company
		self.groups = frappe.get_all(
			"Account",
			filters={"company": company, "is_group": 1},
			fields=["name", "account_name", "parent_account", "root_type", "account_type", "lft"],
			order_by="lft asc",
		)
		self.ledgers = {
			(row.account_name or "").lower(): row
			for row in frappe.get_all(
				"Account",
				filters={"company": company, "is_group": 0},
				fields=["name", "account_name", "parent_account"],
			)
		}

	def root(self, root_type: str) -> str | None:
		return next((g.name for g in self.groups if g.root_type == root_type and not g.parent_account), None)

	def existing(self, key: str) -> str | None:
		"""The ERPNext group of a target, or None when the chart has none."""
		label, root_type, account_type, names, _new = TARGETS[key]
		if key in ("equity", "expenses"):
			return self.root(root_type)
		if account_type:
			for group in self.groups:
				if group.root_type == root_type and group.account_type == account_type:
					return group.name
		wanted = {name.lower() for name in names}
		for group in self.groups:
			if group.root_type == root_type and (group.account_name or "").lower() in wanted:
				return group.name
		ledger = self.ledgers.get(label.lower()) or next(
			(self.ledgers[n] for n in wanted if n in self.ledgers), None
		)
		if ledger and TARGETS[key][4]:
			return ledger.parent_account
		return None

	def place(self, key: str | None, root_type: str | None) -> str | None:
		"""The group id of a target for the proposal: an ERPNext group, or "new:<key>" for a group
		that ERPNext makes when an account goes in. Without a target, the root group."""
		if not key:
			return self.root(root_type)
		name = self.existing(key)
		if name:
			return name
		if TARGETS[key][4]:
			return NEW_PREFIX + key
		return self.root(TARGETS[key][1])

	def parent_of_new(self, key: str) -> str | None:
		parent_key = TARGETS[key][4]
		return self.existing(parent_key) or self.root(TARGETS[parent_key][1])

	def make(self, group_id: str, user_groups: dict | None = None) -> str | None:
		"""The ERPNext name of a group id; a "new:" or "user:" group is made now."""
		if not group_id:
			return None
		if group_id.startswith(NEW_PREFIX):
			key = group_id[len(NEW_PREFIX) :]
			return self.make_group(TARGETS[key][0], self.parent_of_new(key))
		if group_id.startswith(USER_PREFIX):
			row = (user_groups or {}).get(group_id)
			if not row:
				return None
			return self.make_group(row["label"], self.make(row["parent"], user_groups))
		return group_id if frappe.db.exists("Account", group_id) else None

	def make_group(self, label: str, parent: str | None) -> str | None:
		if not parent:
			return None
		name = frappe.db.get_value(
			"Account",
			{"company": self.company, "account_name": label, "is_group": 1, "parent_account": parent},
		)
		if name:
			return name
		root_type = frappe.db.get_value("Account", parent, "root_type")
		doc = frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": label,
				"company": self.company,
				"parent_account": parent,
				"root_type": root_type,
				"is_group": 1,
			}
		)
		mark_inbound(doc)
		doc.insert(ignore_permissions=True)
		self.groups.append(
			frappe._dict(
				name=doc.name,
				account_name=label,
				parent_account=parent,
				root_type=root_type,
				account_type=None,
				lft=0,
			)
		)
		return doc.name


def label_of(group_id: str, groups: list[dict]) -> str:
	row = next((g for g in groups if g["id"] == group_id), None)
	return row["label"] if row else group_id


def path_of(group_id: str, groups: list[dict]) -> str:
	by_id = {g["id"]: g for g in groups}
	parts, seen = [], set()
	row = by_id.get(group_id)
	while row and row["id"] not in seen:
		seen.add(row["id"])
		parts.insert(0, row["label"])
		row = by_id.get(row.get("parent"))
	return " \u203a ".join(parts) or _("Unknown group")
