"""Check Your Data, the first card of the step "Move Your Data to ERPNext" (design of 20 Dec 2026).

The readiness report (readiness.py) and the rows that other modules add go under six headings.
Each row says what was found, how many, and what its arrow opens. Open rows come first. A row is
open while it needs the user; a done row shows the rule that ERPNext uses.
"""

import frappe
from frappe import _

from quickbooks_integration.setup.readiness import CHECK_FAILED, STOCK_SHORTAGE

# The groups of "Check Your Data", in the order of the screen: (key, heading, information text).
CHECK_GROUPS = (
	(
		"accounts",
		_("Accounts and Lines"),
		_("Lines that ERPNext cannot hold as they are, because of their account, sign or amount."),
	),
	(
		"prices",
		_("Prices and Discounts"),
		_("Prices and discounts that need a setting or a rule in ERPNext."),
	),
	("payments", _("Invoices and Payments"), _("How payments and write-offs apply to invoices.")),
	(
		"parties",
		_("Customers and Suppliers"),
		_("Data of customers and suppliers that QuickBooks hides or that ERPNext refuses."),
	),
	("stock", _("Items and Stock"), _("Stock that ERPNext cannot post as it is.")),
	("files", _("Attachments and Templates"), _("Files and schedules that come with the records.")),
)
# Another module (for example the data patterns of the Exceptions page) adds its rows through this
# hook: each dotted path gets the connection and returns rows in the shape of check_row().
CHECK_ROWS_HOOK = "qbo_check_rows"


def check_row(
	key: str,
	group: str,
	title: str,
	count: str,
	is_open: bool = True,
	rule: str = "",
	action: str = "",
	target: dict | None = None,
) -> dict:
	"""One row of Check Your Data. target says what the arrow opens: {"type": "names"},
	{"type": "shortages"}, {"type": "check"} or {"type": "route", "route": [...], "options": {...}}."""
	return {
		"key": key,
		"group": group,
		"title": title,
		"count": count,
		"open": is_open,
		"rule": rule,
		"action": action,
		"target": target or {},
	}


def plural(n: int, one: str, many: str) -> str:
	"""A count in words: the singular text for 1, else the plural text with the number."""
	return one if n == 1 else many.format(f"{n:,}")


def readiness_rows(report: list[dict]) -> list[dict]:
	"""The rows of the readiness report that need the user, as check rows."""
	rows = []
	tax_ids = next((i for i in report if i["key"] == "masked_tax_ids" and i.get("count")), None)
	if tax_ids:
		n = tax_ids["count"]
		row = check_row(
			"masked_tax_ids",
			"parties",
			_("Supplier Tax IDs Hidden by QuickBooks"),
			plural(n, _("1 supplier"), _("{0} suppliers")),
			action=_("See the Suppliers"),
			target={"type": "names"},
		)
		row.update(names=tax_ids.get("names") or [], detail=tax_ids["detail"])
		rows.append(row)
	addresses = next((i for i in report if i["key"] == "refused_addresses" and i.get("count")), None)
	if addresses:
		row = check_row(
			"refused_addresses",
			"parties",
			_("Addresses ERPNext Refuses"),
			plural(addresses["count"], _("1 address"), _("{0} addresses")),
			action=_("See the Addresses"),
			target={"type": "names"},
		)
		row.update(names=addresses.get("names") or [], detail=addresses["detail"])
		rows.append(row)
	collisions = [i for i in report if i["key"] == "name_collision"]
	if collisions:
		row = check_row(
			"name_collision",
			"parties",
			_("Names Used Twice"),
			plural(len(collisions), _("1 name"), _("{0} names")),
			action=_("See the Names"),
			target={"type": "names"},
		)
		row.update(
			names=[i["detail"] for i in collisions],
			detail=_("Rename one of each pair in QuickBooks or in ERPNext."),
		)
		rows.append(row)
	rows.extend(rate_rows(report))
	shortages = [i for i in report if i["key"] == STOCK_SHORTAGE]
	if any(i.get("shortage") for i in shortages):
		n = sum(1 for i in shortages if i.get("shortage"))
		rows.append(
			check_row(
				STOCK_SHORTAGE,
				"stock",
				_("Stock Goes Below Zero"),
				plural(n, _("1 item"), _("{0} items")),
				action=_("Fix the Stock"),
				target={"type": "shortages"},
			)
		)
	elif shortages:
		row = check_row(
			STOCK_SHORTAGE,
			"stock",
			_("Stock Check Did Not Run"),
			"",
			action=_("Check Again"),
			target={"type": "check"},
		)
		row["detail"] = shortages[0]["detail"]
		rows.append(row)
	return rows


def rate_rows(report: list[dict]) -> list[dict]:
	"""Unit prices with more decimals than the site keeps (OI-9). The row compares the decimals
	in the report with the site now, so it is done once the rates keep them."""
	from quickbooks_integration.setup.rate_precision import report_item, short_count, site_decimals

	found = report_item(report)
	if not found:
		return []
	site = site_decimals()
	n = short_count(found, site) or sum((found.get("counts") or {}).values())
	is_open = site < found["decimals"]
	row = check_row(
		found["key"],
		"prices",
		_("Unit Prices With More Decimals Than ERPNext Keeps"),
		plural(n, _("1 price"), _("{0} prices")),
		is_open=is_open,
		rule="" if is_open else _("Rates keep {0} decimals").format(site),
		action=_("Choose a Fix") if is_open else _("See the Prices"),
		target={"type": "rate_precision"},
	)
	row.update(decimals=found["decimals"], site=site, examples=found.get("examples") or [], holds=is_open)
	return [row]


# The patterns that the check finds before the move, with a rule that the user accepts in a dialog:
# (report key, pattern id, group, title, the ERPNext side of an example: before and after).
RULE_ROWS = (
	(
		"negative_lines",
		"negative_amounts",
		"accounts",
		_("Negative Lines on Invoices and Bills"),
		(_("Item row"), _("Deduct row")),
	),
	(
		"bad_debt_lines",
		"bad_debt_lines",
		"payments",
		_("Bad Debt Lines on Invoices"),
		(_("Invoice line"), _("Journal Entry")),
	),
)


def negative_rows(report: list[dict], connection) -> list[dict]:
	"""Negative lines (OI-10) and Bad Debt lines (Step 5.9), from the sample of the check. A row is
	done once its pattern has a rule. It does not hold the move: a line with no rule waits on the
	Exceptions page."""
	from quickbooks_integration.engine.pattern_rules import rules_of
	from quickbooks_integration.engine.patterns import BY_ID

	keys = {r[0] for r in RULE_ROWS}
	if not any(i.get("key") in keys and i.get("count") for i in report):
		return []
	name = connection if isinstance(connection, str) else getattr(connection, "name", None)
	rules = rules_of(name) if name else {}
	rows = []
	for key, pattern_id, group, title, sides in RULE_ROWS:
		found = next((i for i in report if i.get("key") == key), None)
		if not found or not found.get("count"):
			continue
		rule = rules.get(pattern_id)
		fix = rule.fix if rule else None
		option = BY_ID[pattern_id].option(fix)
		row = check_row(
			key,
			group,
			title,
			plural(found["count"], _("1 line"), _("{0} lines")),
			is_open=not fix,
			rule=str(option.label) if option else "",
			action=_("Choose a Fix"),
			target={"type": "pattern_rule"},
		)
		row.update(
			pattern=pattern_id,
			fix=fix,
			examples=found.get("examples") or [],
			stock=found.get("stock") or 0,
			sides=list(sides),
			options=[
				{"id": o.id, "label": str(o.label), "why": str(o.description)}
				for o in BY_ID[pattern_id].options
			],
		)
		rows.append(row)
	return rows


def hook_rows(connection) -> list[dict]:
	"""The rows that other modules add (CHECK_ROWS_HOOK). A failing module adds nothing."""
	rows = []
	for path in frappe.get_hooks(CHECK_ROWS_HOOK) or []:
		try:
			rows.extend(frappe.get_attr(path)(connection) or [])
		except Exception:
			frappe.log_error(title="QuickBooks check rows", message=path)
	return rows


def check_groups(report: list[dict], connection=None) -> list[dict]:
	"""Check Your Data: the rows under their headings, open rows first. A group with no row is
	left out. A heading has no "Done" (owner, 23 Dec 2026)."""
	hooked = hook_rows(connection) if connection else []
	keys = {r["key"] for r in hooked}
	# A pattern with records on the Exceptions page shows its own row there, not the row of the check.
	mine = [r for r in negative_rows(report, connection) if f"pattern:{r['pattern']}" not in keys]
	rows = readiness_rows(report) + mine + hooked
	groups = []
	for key, label, why in CHECK_GROUPS:
		mine = [r for r in rows if r["group"] == key]
		if not mine:
			continue
		mine.sort(key=lambda r: 0 if r["open"] else 1)
		groups.append(
			{
				"key": key,
				"label": label,
				"why": why,
				"rows": mine,
			}
		)
	return groups


def note_items(report: list[dict]) -> list[dict]:
	"""The items that only inform: they show under the information icon of the card."""
	shown = {"masked_tax_ids", "refused_addresses", "name_collision", STOCK_SHORTAGE, CHECK_FAILED}
	return [i for i in report if i.get("severity") != "action" and i["key"] not in shown]
