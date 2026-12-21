"""The screens of the QuickBooks Setup flow, in order, in three phases (design "QuickBooks
Migration v2", 4 Dec 2026).

One screen asks one thing. The phases show in the head of the page: Connect (the welcome, the
books, the Intuit app, the sign-in), Set up (the company, the sync after the move, the history,
the taxes, the custom fields), and Move (the last look, then the move). The key "connect" stays on
the sign-in screen: the return from Intuit and the connection form open it by that key. The page
has no copy of this list.
"""

from frappe import _

STEPS = ("start", "environment", "app", "connect", "company", "sync", "accounts", "history", "taxes", "fields", "review", "migrate")
# The big steps of the rail, as on the TaxJar setup: each holds one or more screens, and the rail
# moves only when the flow enters the next big step.
PHASES = (
	("start", ("start",)),
	("connect", ("environment", "app", "connect")),
	("company", ("company", "sync")),
	# The review of the chart of accounts (design of 20 Dec 2026, OI-19): before any account is made.
	("accounts", ("accounts",)),
	("history", ("history",)),
	("taxes", ("taxes", "fields")),
	("move", ("review", "migrate")),
)


def phase_labels() -> dict:
	return {
		"start": _("Before You Start"),
		"connect": _("Connect"),
		"company": _("Company"),
		"accounts": _("Accounts"),
		"history": _("Migration"),
		"taxes": _("Taxes & Fields"),
		"move": _("Move Data"),
	}


def step_list() -> list[dict]:
	"""Each screen: its key, its phase, its caption, its question, one sentence, and the label of its
	button."""
	# Less is more: a short question, and a sentence under it only where the screen needs one.
	meta = {
		"start": (_("Welcome"), _("Move from QuickBooks to ERPNext"), "", _("Get Started")),
		"environment": (_("Books"), _("Which Books Are We Connecting?"), "", _("Continue")),
		"app": (_("Intuit App"), _("Link Your Intuit App"), "", _("Continue")),
		"connect": (_("Sign In"), _("Sign In to QuickBooks"), "", _("Continue")),
		"company": (_("Company"), _("Where Should Your Books Live?"), "", _("Continue")),
		"sync": (_("After the Move"), _("Where Will Your Team Work After the Move?"), "", _("Continue")),
		"accounts": (_("Accounts"), _("Review Your Chart of Accounts"), "", _("Review Structure")),
		"history": (_("History"), _("How Much History Should Come Over?"), "", _("Continue")),
		"taxes": (_("Taxes"), _("Review Tax Templates"), "", _("Continue")),
		"fields": (_("Custom Fields"), _("Bring Your Custom Fields Along"), "", _("Continue")),
		"review": (_("Review"), _("Move Your Data to ERPNext"), "", _("Start Migration")),
		"migrate": (_("Moving Data"), _("Moving Your Books…"), _("You can leave this page."), _("Continue")),
	}
	phase_of = {key: phase for phase, keys in PHASES for key in keys}
	return [
		{
			"key": key,
			"phase": phase_of[key],
			"label": label,
			"title": title,
			"description": description,
			"next_label": next_label,
		}
		for key, (label, title, description, next_label) in ((k, meta[k]) for k in STEPS)
	]
