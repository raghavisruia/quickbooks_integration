"""The choices on the Taxes step, and "Change" (design of 20 Dec 2026, OI-17 and OI-18).

Each choice writes a QuickBooks Tax Decision row with what it changed, so "Change" puts the books
back as they were. Nothing goes to QuickBooks.

- Repeated Names: "rename" gives each template the name the user accepts or types; "keep" keeps
  the names.
- Agency Accounts: "use" points every rate of the agency to one account (the QuickBooks payable
  account, or the user's pick); "keep" keeps or makes a separate account for each rate.
- Older Tax Accounts: "keep" changes nothing; "close" freezes the accounts for new documents.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.setup.tax_issues import TEMPLATE_FIELDS, map_rows, older_accounts, tax_review

ISSUE_TYPES = {"name": "Repeated Name", "agency": "Agency Account", "older": "Older Accounts"}


def decide(connection, key: str, choice: str, value: dict | None = None) -> dict:
	"""Apply one choice. A choice that exists already is changed back first."""
	kind = key.split(":", 1)[0]
	if kind not in ISSUE_TYPES:
		frappe.throw(_("The item {0} is not on the Taxes step.").format(key), title=_("Unknown Item"))
	if frappe.db.exists("QuickBooks Tax Decision", {"connection": connection.name, "issue_key": key}):
		change(connection, key)
	apply = {"name": apply_names, "agency": apply_agency, "older": apply_older}[kind]
	title, text, before = apply(connection, key, choice, value or {})
	frappe.get_doc(
		{
			"doctype": "QuickBooks Tax Decision",
			"connection": connection.name,
			"issue_type": ISSUE_TYPES[kind],
			"issue_key": key,
			"choice": choice,
			"value": json.dumps(value or {}),
			"before": json.dumps(before),
			"done_title": title,
			"done_text": text,
		}
	).insert(ignore_permissions=True)
	return tax_review(connection)


def change(connection, key: str) -> dict:
	"""Undo one choice, so the item asks again."""
	name = frappe.db.get_value("QuickBooks Tax Decision", {"connection": connection.name, "issue_key": key})
	if not name:
		return tax_review(connection)
	decision = frappe.get_doc("QuickBooks Tax Decision", name)
	before = json.loads(decision.before or "{}")
	kind = key.split(":", 1)[0]
	if kind == "name":
		for template_doctype, old, new in before.get("renamed", []):
			rename_template(template_doctype, new, old)
	elif kind == "agency":
		restore_agency(before)
	elif kind == "older":
		for account, frozen in before.get("frozen", {}).items():
			frappe.db.set_value("Account", account, "freeze_account", frozen or "No")
	frappe.delete_doc("QuickBooks Tax Decision", name, ignore_permissions=True)
	return tax_review(connection)


# ------------------------------------------------------------ Repeated Names


def apply_names(connection, key: str, choice: str, value: dict):
	name = key.split(":", 1)[1]
	rows = [r for r in map_rows(connection) if r.qbo_tax_code_name == name]
	if choice == "keep":
		return _("Keep the Current Names"), _("The templates keep their names."), {}
	titles = {r.name: (value.get(r.name) or "").strip() for r in rows}
	if not all(titles.values()):
		frappe.throw(_("Type a name for each template."), title=_("Name Missing"))
	if len(set(titles.values())) != len(titles):
		frappe.throw(_("The two names must be different."), title=_("Same Name Twice"))
	renamed = []
	for row in rows:
		for field, doctype in TEMPLATE_FIELDS:
			old = row.get(field)
			if old and frappe.db.get_value(doctype, old, "title") != titles[row.name]:
				renamed.append((doctype, old, rename_template(doctype, old, titles[row.name])))
	text = _("The templates are {0}.").format(_(" and ").join(sorted(titles.values())))
	return _("Rename Both") if len(rows) == 2 else _("Rename the Templates"), text, {"renamed": renamed}


def rename_template(doctype: str, old: str, title: str) -> str:
	"""Give a template a new title; its name follows ("<title> - <abbr>")."""
	doc = frappe.get_doc(doctype, old)
	abbr = frappe.get_cached_value("Company", doc.company, "abbr")
	new = f"{title} - {abbr}" if abbr and not title.endswith(f" - {abbr}") else title
	if new != old and frappe.db.exists(doctype, new):
		frappe.throw(
			_("A template named {0} exists already, so type another name.").format(title),
			title=_("Name Taken"),
		)
	frappe.db.set_value(doctype, old, "title", title.removesuffix(f" - {abbr}") if abbr else title)
	if new != old:
		frappe.rename_doc(doctype, old, new, force=True, show_alert=False)
	return new


# ------------------------------------------------------------ Agency Accounts


def agency_rows(connection, agency_id: str) -> list:
	return [r for r in map_rows(connection) if any(rate.get("agency_id") == agency_id for rate in r.rates)]


def apply_agency(connection, key: str, choice: str, value: dict):
	agency_id = key.split(":", 1)[1]
	rows = agency_rows(connection, agency_id)
	agency = next(
		(rate.get("agency") for r in rows for rate in r.rates if rate.get("agency_id") == agency_id),
		agency_id,
	)
	before = {
		"rows": {
			r.name: {
				"qbo_rates": r.qbo_rates,
				"status": r.status,
				"sales_template": r.sales_template,
				"purchase_template": r.purchase_template,
			}
			for r in rows
		},
		"rows_of": {},
		"made": [],
	}
	if choice == "use":
		account = value.get("account")
		if not account or not frappe.db.exists(
			"Account", {"name": account, "company": connection.company, "is_group": 0}
		):
			frappe.throw(_("Select the payable account of {0}.").format(agency), title=_("Account Missing"))
		pick = lambda rate: account  # noqa: E731
		from quickbooks_integration.setup.tax_issues import account_label

		title, text = (
			_("Use the QuickBooks Account"),
			_("The template rows of this agency post to {0}.").format(account_label(account)),
		)
	else:
		pick = lambda rate: separate_account(connection, rate, before)  # noqa: E731
		title, text = (
			_("Keep Separate Account"),
			_("The tax stays in a separate account. The difference shows in the books check."),
		)
	for row in rows:
		point_rates(connection, row, agency_id, pick, before)
	return title, text, before


def point_rates(connection, row, agency_id: str, pick, before: dict) -> None:
	"""Point the rates of the agency on one code to their account, in the stored rates and in the
	template rows; a code with no template gets its templates now."""
	rates = json.loads(row.qbo_rates or "[]")
	moved = {}
	for rate in rates:
		if rate.get("agency_id") == agency_id:
			new = pick(rate)
			moved[rate.get("name")] = (rate.get("account"), new)
			rate["account"] = new
	frappe.db.set_value("QuickBooks Tax Map", row.name, "qbo_rates", json.dumps(rates), update_modified=False)
	for field, doctype in TEMPLATE_FIELDS:
		if row.get(field):
			old_rows = retarget(doctype, row.get(field), moved)
			before["rows_of"][row.get(field)] = [doctype, old_rows]
	if row.status == "Needs Mapping" and all(r.get("account") for r in rates):
		build_from_rates(connection, row, rates, before)


def retarget(doctype: str, template: str, moved: dict) -> list:
	doc = frappe.get_doc(doctype, template)
	old = [[t.idx, t.account_head] for t in doc.taxes]
	for tax in doc.taxes:
		target = moved.get(tax.description)
		if target and target[1]:
			tax.account_head = target[1]
	doc.flags.ignore_permissions = True
	doc.save()
	return old


def build_from_rates(connection, row, rates: list, before: dict) -> None:
	from quickbooks_integration.regions.templates import template

	ctx = frappe._dict(company=connection.company)
	values = {}
	for side, (field, doctype) in (("Sales", TEMPLATE_FIELDS[0]), ("Purchase", TEMPLATE_FIELDS[1])):
		side_rates = [r for r in rates if r.get("side") == side]
		if side_rates:
			rows = [
				{
					"charge_type": "On Net Total",
					"account_head": r["account"],
					"rate": flt(r.get("rate")),
					"description": r.get("name") or r["account"],
				}
				for r in side_rates
			]
			values[field] = template(ctx, doctype, row.qbo_tax_code_name or row.qbo_tax_code_id, rows)
			before["made"].append([doctype, values[field]])
	doc = frappe.get_doc("QuickBooks Tax Map", row.name)
	doc.update({**values, "status": "Mapped"})
	doc.flags.qbo_tax_sync = True
	doc.save(ignore_permissions=True)


def separate_account(connection, rate: dict, before: dict) -> str:
	"""The account that ERPNext made for the rate, else a new one under Duties and Taxes."""
	from quickbooks_integration.setup.tax_issues import rate_account_of

	existing = rate.get("account") or rate_account_of(connection, rate["id"])
	if existing:
		return existing
	parent = frappe.db.get_value(
		"Account", {"company": connection.company, "account_type": "Tax", "is_group": 1}, order_by="lft asc"
	)
	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": rate.get("name"),
			"company": connection.company,
			"parent_account": parent,
			"root_type": "Liability",
			"account_type": "Tax",
			"tax_rate": flt(rate.get("rate")),
		}
	).insert(ignore_permissions=True)
	before["made"].append(["Account", doc.name])
	return doc.name


def restore_agency(before: dict) -> None:
	for template, (doctype, old_rows) in before.get("rows_of", {}).items():
		if not frappe.db.exists(doctype, template):
			continue
		doc = frappe.get_doc(doctype, template)
		heads = {idx: head for idx, head in old_rows}
		for tax in doc.taxes:
			tax.account_head = heads.get(tax.idx, tax.account_head)
		doc.flags.ignore_permissions = True
		doc.save()
	for name, values in before.get("rows", {}).items():
		frappe.db.set_value("QuickBooks Tax Map", name, values, update_modified=False)
	for doctype, name in reversed(before.get("made", [])):
		if frappe.db.exists(doctype, name) and not (
			doctype == "Account" and frappe.db.exists("GL Entry", {"account": name})
		):
			frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)


# ------------------------------------------------------------ Older Tax Accounts


def apply_older(connection, key: str, choice: str, value: dict):
	accounts = older_accounts(connection, map_rows(connection))
	if choice == "keep":
		return _("Keep as They Are"), _("Older documents keep posting to them."), {}
	frozen = {}
	for account in accounts:
		frozen[account["account"]] = frappe.db.get_value("Account", account["account"], "freeze_account")
		frappe.db.set_value("Account", account["account"], "freeze_account", "Yes")
	# A frozen account takes no new entry: a later QuickBooks document that posts to it waits in
	# Exceptions (ERPNext validate_frozen_account), so the text says so.
	return (
		_("Close to New Documents"),
		_(
			"New ERPNext documents cannot use them. A later QuickBooks document that posts to them waits in Exceptions."
		),
		{"frozen": frozen},
	)
