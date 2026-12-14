"""The screens of the QuickBooks Setup flow, in order, in three phases (design "QuickBooks
Migration v2", 4 Dec 2026).

One screen asks one thing. The phases show in the head of the page: Connect (the welcome, the
books, the Intuit app, the sign-in), Set up (the company, the sync after the move, the history,
the taxes, the custom fields), and Move (the last look, then the move). The key "connect" stays on
the sign-in screen: the return from Intuit and the connection form open it by that key. The page
has no copy of this list.
"""

from frappe import _

STEPS = ("start", "environment", "app", "connect", "company", "sync", "history", "taxes", "fields", "review", "migrate")
# The big steps of the rail, as on the TaxJar setup: each holds one or more screens, and the rail
# moves only when the flow enters the next big step.
PHASES = (
	("start", ("start",)),
	("connect", ("environment", "app", "connect")),
	("company", ("company", "sync")),
	("history", ("history",)),
	("taxes", ("taxes", "fields")),
	("move", ("review", "migrate")),
)


def phase_labels() -> dict:
	return {
		"start": _("Before you start"),
		"connect": _("Connect"),
		"company": _("Company"),
		"history": _("Migration"),
		"taxes": _("Taxes & fields"),
		"move": _("Move data"),
	}


def step_list() -> list[dict]:
	"""Each screen: its key, its phase, its caption, its question, one sentence, and the label of its
	button."""
	# Less is more: a short question, and a sentence under it only where the screen needs one.
	meta = {
		"start": (_("Welcome"), _("Move from QuickBooks to ERPNext"), "", _("Get started")),
		"environment": (_("Books"), _("Which books are we connecting?"), "", _("Continue")),
		"app": (_("Intuit app"), _("Link your Intuit app"), "", _("Continue")),
		"connect": (_("Sign in"), _("Sign in to QuickBooks"), "", _("Continue")),
		"company": (_("Company"), _("Where should your books live?"), "", _("Continue")),
		"sync": (_("After the move"), _("Where will your team work after the move?"), "", _("Continue")),
		"history": (_("History"), _("How much history should come over?"), "", _("Continue")),
		"taxes": (_("Taxes"), _("Match your taxes"), "", _("Continue")),
		"fields": (_("Custom fields"), _("Bring your custom fields along"), "", _("Continue")),
		"review": (_("Review"), _("Review before migrating"), "", _("Move my data")),
		"migrate": (_("Moving data"), _("Moving your books…"), _("You can leave this page."), _("Continue")),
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
