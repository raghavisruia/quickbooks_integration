"""The steps of the QuickBooks Setup page, in order, with their captions (Phase 11, W0)."""

from frappe import _

STEPS = ("start", "connect", "company", "taxes", "migrate", "go_live")


def step_list() -> list[dict]:
	"""The steps of the page with their captions and titles. The page has no copy of this list."""
	meta = {
		"start": (
			_("Before you start"),
			_("Move your books from QuickBooks to ERPNext"),
			_("Do these four things before you connect."),
			_("Continue"),
		),
		"connect": (
			_("Connect"),
			_("Connect your QuickBooks account"),
			_("ERPNext reads your QuickBooks company through your Intuit app."),
			_("Save & continue"),
		),
		"company": (
			_("Company"),
			_("Set up your company"),
			_("Your QuickBooks books go into one ERPNext company."),
			_("Save & continue"),
		),
		"taxes": (
			_("Map taxes"),
			_("Map your taxes"),
			_("Each QuickBooks tax code becomes an ERPNext tax template."),
			_("Save & continue"),
		),
		"migrate": (
			_("Move data"),
			_("Move your data to ERPNext"),
			_("ERPNext copies your records and balances, then checks that the books match."),
			_("Start migration"),
		),
		"go_live": (
			_("Go live"),
			_("Choose how you work after the move"),
			_("Keep QuickBooks in sync, or work in ERPNext only."),
			_("Activate"),
		),
	}
	return [
		{"key": key, "label": label, "title": title, "description": description, "next_label": next_label}
		for key, (label, title, description, next_label) in ((k, meta[k]) for k in STEPS)
	]
