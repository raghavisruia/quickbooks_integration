"""The data patterns of the Exceptions page as rows of Check Your Data (hook qbo_check_rows).

Each pattern with open records is one row under the heading of its group. A pattern that waits for
the user is open; a pattern with an approved fix is done and shows the fix. The arrow opens the
pattern on the Exceptions page.
"""

import frappe
from frappe import _

from quickbooks_integration.engine import pattern_rules
from quickbooks_integration.engine.patterns import PATTERNS
from quickbooks_integration.setup.check_groups import check_row

# The group of a pattern (engine/patterns.py GROUPS) and its heading in Check Your Data.
CHECK_GROUP = {"lines": "accounts", "amounts": "prices", "sales": "payments", "files": "files"}


def check_rows(connection) -> list[dict]:
	name = connection if isinstance(connection, str) else connection.name
	by_pattern, _single = pattern_rules.classify(pattern_rules.open_items(name))
	rules = pattern_rules.rules_of(name)
	rows = []
	for pattern in PATTERNS:
		items = by_pattern.get(pattern.id)
		if not items:
			continue
		rule = rules.get(pattern.id)
		state = pattern_rules.state_of(pattern, rule)
		option = pattern.option(pattern_rules.chosen_fix(pattern, rule))
		count = _("1 record") if len(items) == 1 else _("{0} records").format(len(items))
		rows.append(
			check_row(
				key=f"pattern:{pattern.id}",
				group=CHECK_GROUP.get(pattern.group, "accounts"),
				title=str(pattern.title),
				count=count,
				is_open=state != pattern_rules.APPROVED,
				rule=str(option.label) if option and state == pattern_rules.APPROVED else "",
				action=_("Open the Pattern"),
				target={"type": "route", "route": ["quickbooks-review"], "options": {"connection": name, "pattern": pattern.id}},
			)
		)
	return rows
