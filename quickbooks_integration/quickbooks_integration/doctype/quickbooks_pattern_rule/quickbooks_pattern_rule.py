"""The fix of one data pattern of one connection (Exceptions page, design of 20 Dec 2026).

The app writes a row when the user approves a suggestion or chooses a fix. The fix then runs on the
records that wait and on each later record of the pattern (engine/pattern_rules.py).
"""

from frappe.model.document import Document


class QuickBooksPatternRule(Document):
	pass
