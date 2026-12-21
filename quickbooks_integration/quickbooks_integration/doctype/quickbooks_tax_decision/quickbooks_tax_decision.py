"""One choice of the user on the tax step (design of 20 Dec 2026, OI-17 and OI-18).

A row holds the item it answers (issue_key), the choice, and what changed, so "Change" can put
the books back as they were before the choice.
"""

from frappe.model.document import Document


class QuickBooksTaxDecision(Document):
	pass
