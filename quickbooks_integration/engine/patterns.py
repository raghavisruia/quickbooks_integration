"""Data patterns of the Exceptions page (design of 20 Dec 2026).

A pattern is one cause that many review items share, with one fix for all of them. ERPNext finds a
pattern from the shape of the item only: its category and the cause the sync wrote, or the scope of
an import. It never reads a customer, a supplier or an account name, so the same patterns work for
every company. An item that fits no pattern is an individual record.

Each pattern has the fixes the user can choose. A pattern with a safe fix that the app can run by
itself has a suggestion: it shows on the Auto-Resolved tab, and its records wait until the user
approves it once (owner decision of 20 Dec 2026). The other patterns wait on the Manual Review tab
for the user's choice.
"""

import re
from dataclasses import dataclass, field

import frappe
from frappe import _, _lt

# The kinds of fix. engine/pattern_rules.py runs them.
SKIP, KEEP, RETRY, DISCOUNT = "skip", "keep", "retry", "discount_accounting"
UNSUPPORTED = "Unsupported Structure"

# The groups of the Data Patterns section, in the order of the design.
GROUPS = (
	("lines", _lt("Accounts and Lines"), _lt("Lines that ERPNext cannot hold as they are, because of their account, sign or amount.")),
	("amounts", _lt("Prices and Discounts"), _lt("Prices and discounts that need a setting or a rule in ERPNext.")),
	("sales", _lt("Invoices and Payments"), _lt("How payments and deposits apply to invoices.")),
	("files", _lt("Attachments and Templates"), _lt("Schedules and plans that come with the records.")),
)


@dataclass(frozen=True)
class Option:
	id: str
	kind: str
	label: str
	description: str


@dataclass(frozen=True)
class Pattern:
	id: str
	group: str
	title: str
	why: str
	rule: str
	intro: str
	question: str
	options: tuple
	causes: tuple = ()
	scope: str | None = None
	category: str = UNSUPPORTED
	suggestion: str | None = None
	compiled: list = field(default_factory=list, compare=False)

	def option(self, option_id: str | None) -> Option | None:
		return next((o for o in self.options if o.id == option_id), None)


def keep() -> Option:
	return Option("keep", KEEP, _lt("Keep Them Here"), _lt("The records stay on this page. Post them by hand."))


def skip(reason: str) -> Option:
	return Option("skip", SKIP, _lt("Skip Them"), reason)


def retry(label: str, description: str) -> Option:
	return Option("retry", RETRY, label, description)


PATTERNS = (
	Pattern(
		"no_lines",
		"lines",
		_lt("Documents with No Lines"),
		_lt("QuickBooks has the document with only a subtotal and tax, and no product or account line."),
		_lt("the sync stopped because the document has no product or account line"),
		_lt("ERPNext cannot post a document with no line. Skip these documents, or keep them here and post them by hand."),
		_lt("What to Do with These Documents"),
		(skip(_lt("Each document stays out of ERPNext, and its item closes with the reason.")), keep()),
		causes=("The document has no product or account lines in QuickBooks, so post it by hand.",),
	),
	Pattern(
		"other_lines",
		"lines",
		_lt("Lines the App Does Not Post"),
		_lt("A line of these documents is of a kind that ERPNext cannot post by itself."),
		_lt("the sync stopped at a line of a kind that the app does not post"),
		_lt("Each document has a line that ERPNext cannot post as it is: a tax line on a journal or a deposit, or a line of a kind that the app does not know."),
		_lt("What to Do with These Documents"),
		(keep(), skip(_lt("Each document stays out of ERPNext, and its item closes with the reason."))),
		causes=(
			"The document has a line of a kind that the app does not post, so post it by hand.",
			"The journal has tax lines, so post it by hand.",
			"A deposit line has tax, which the app does not post, so post the deposit by hand.",
			"A payment line applies to a {0}, which the app does not post, so post the payment by hand.",
		),
	),
	Pattern(
		"bad_debt_lines",
		"sales",
		_lt("Bad Debt Lines on Invoices"),
		_lt("An invoice has a line on a Bad Debt account: QuickBooks wrote part of the invoice off on the invoice itself."),
		_lt("the sync stopped at an invoice with a line on a Bad Debt account"),
		_lt("ERPNext keeps a write-off as its own document. The invoice keeps its sale amount, and a Journal Entry against it posts the write-off on the invoice date."),
		_lt("How to Keep These Write-Offs"),
		(
			Option(
				"retry",
				RETRY,
				_lt("Journal Entry Against the Invoice"),
				_lt("The invoice keeps its sale amount. A Journal Entry on the invoice date posts the line to the Bad Debt account and lowers the amount due."),
			),
			Option(
				"deduct",
				RETRY,
				_lt("Deduct Row on the Bad Debt Account"),
				_lt("The line stays on the invoice as a row of the taxes table on the Bad Debt account. The invoice shows the amount after the write-off."),
			),
			keep(),
		),
		causes=("An invoice has a line on a Bad Debt account, so choose how ERPNext keeps the write-off.",),
		suggestion="retry",
	),
	Pattern(
		"negative_amounts",
		"lines",
		_lt("Negative Lines on Invoices and Bills"),
		_lt("An invoice or a bill has a line with an amount below zero, which an ERPNext item row cannot hold."),
		_lt("the sync stopped at a line with a negative amount"),
		_lt("QuickBooks lets a line take away from the total: a price cut, a credit or a discount. ERPNext keeps it as a Deduct row on the account of the line, so the total and the ledger stay the same."),
		_lt("What to Do with These Lines"),
		(
			retry(
				_lt("Deduct Row on the Line Account"),
				_lt("The line moves to the taxes table with the same account and amount, so the total and the ledger stay the same as in QuickBooks."),
			),
			keep(),
		),
		causes=(
			"A line has a negative amount, which an ERPNext item row cannot hold, so choose a fix for negative lines.",
		),
		suggestion="retry",
	),
	Pattern(
		"negative_lines",
		"lines",
		_lt("Lines with a Negative Quantity"),
		_lt("An invoice has a line with a quantity below zero, which an ERPNext invoice cannot hold."),
		_lt("the sync stopped at an invoice line with a negative quantity"),
		_lt("QuickBooks lets an invoice line take away from the total. ERPNext needs a credit note or a discount for it. Post these invoices by hand, or skip them."),
		_lt("What to Do with These Invoices"),
		(keep(), skip(_lt("Each invoice stays out of ERPNext, and its item closes with the reason."))),
		causes=(
			"A line has a negative quantity, which an ERPNext invoice cannot hold, so post the document by hand.",
			# The words of an older version of the app, on items it made then.
			"A line has a negative quantity, which an ERPNext invoice cannot hold.",
		),
	),
	Pattern(
		"stock_quantity",
		"lines",
		_lt("Stock Lines with No Quantity"),
		_lt("A stock line has no quantity, or an adjustment changes no quantity."),
		_lt("the sync stopped at a stock line with no quantity"),
		_lt("ERPNext moves stock only by a quantity. Fix the lines in QuickBooks, then try again, or keep the documents here."),
		_lt("What to Do with These Documents"),
		(
			retry(_lt("Try Them Again"), _lt("Fix the lines in QuickBooks first. ERPNext then reads each document again.")),
			keep(),
		),
		causes=(
			"A stock item line has no quantity, so post the document by hand.",
			"The adjustment changes no quantity, so check it in QuickBooks.",
		),
	),
	Pattern(
		"bundles",
		"lines",
		_lt("Bundles Not in ERPNext"),
		_lt("A bundle line has no matching Product Bundle in ERPNext."),
		_lt("the sync stopped at a bundle line with no Product Bundle"),
		_lt("Make the Product Bundles in ERPNext first. Then ERPNext reads each document again."),
		_lt("What to Do with These Documents"),
		(
			retry(_lt("Try Them Again"), _lt("Make the Product Bundles first. ERPNext then reads each document again.")),
			keep(),
		),
		causes=(
			"A bundle line has no matching Product Bundle in ERPNext, so make the Product Bundle, then try again.",
		),
	),
	Pattern(
		"discount_accounting",
		"amounts",
		_lt("Discount Lines Need Discount Accounting"),
		_lt("These invoices have a discount line. ERPNext posts a discount line only with discount accounting."),
		_lt("the sync stopped at a discount line while discount accounting is off"),
		_lt("ERPNext can turn on discount accounting in Selling Settings, then post each invoice with its discount line on the discount account."),
		_lt("How to Post the Discount Lines"),
		(
			Option(DISCOUNT, DISCOUNT, _lt("Turn On Discount Accounting"), _lt("ERPNext turns it on in Selling Settings, then posts each invoice again.")),
			keep(),
		),
		causes=("A discount line needs discount accounting, so turn it on in Selling Settings and try again.",),
		suggestion=DISCOUNT,
	),
	Pattern(
		"shipping",
		"amounts",
		_lt("Shipping Lines with No Item"),
		_lt("A shipping line has no ERPNext item."),
		_lt("the sync stopped at a shipping line"),
		_lt("QuickBooks keeps shipping as a line with no product. ERPNext needs an item for it."),
		_lt("What to Do with These Documents"),
		(keep(), skip(_lt("Each document stays out of ERPNext, and its item closes with the reason."))),
		causes=("A shipping line has no ERPNext item, so post the document by hand.",),
	),
	Pattern(
		"deposits",
		"sales",
		_lt("Invoices with a Deposit"),
		_lt("The invoice has a deposit, and ERPNext posts the invoice and its payment apart."),
		_lt("the sync stopped at an invoice with a deposit"),
		_lt("Post each invoice and its payment by hand, or skip them."),
		_lt("What to Do with These Invoices"),
		(keep(), skip(_lt("Each invoice stays out of ERPNext, and its item closes with the reason."))),
		causes=("The invoice has a deposit, so post the invoice and its payment by hand.",),
	),
	Pattern(
		"payments_wait",
		"sales",
		_lt("Payments That Wait for Another Record"),
		_lt("A payment applies to a record that is still in review, or to two receivable or payable accounts."),
		_lt("the sync stopped at a payment that waits for another record"),
		_lt("Resolve the records that these payments apply to first. Then ERPNext reads each payment again."),
		_lt("What to Do with These Payments"),
		(
			retry(_lt("Try Them Again"), _lt("Resolve the other records first. ERPNext then reads each payment again.")),
			keep(),
		),
		causes=(
			"{0} {1} of this payment is in review, so resolve that item first, then try again.",
			"The payment pays invoices on two A/R or A/P accounts, so post it by hand.",
			"The payment has a zero total, but its lines do not add up to zero, so post it by hand.",
			"The bill payment has no bank or card account, so add one in QuickBooks, then try again.",
		),
	),
	Pattern(
		"recurring",
		"files",
		_lt("Recurring Templates"),
		_lt("QuickBooks schedules these documents. ERPNext keeps a schedule as Auto Repeat on a document."),
		_lt("the record is a recurring template of QuickBooks"),
		_lt("Make an Auto Repeat in ERPNext for each schedule you still need, or skip the templates."),
		_lt("What to Do with These Templates"),
		(skip(_lt("Each template stays in QuickBooks only, and its item closes with the reason.")), keep()),
		scope="recurring",
		category=None,
	),
	Pattern(
		"budgets",
		"files",
		_lt("Budgets"),
		_lt("QuickBooks keeps these budgets. ERPNext keeps a budget for each account and cost center."),
		_lt("the record is a budget of QuickBooks"),
		_lt("Make the budgets in ERPNext that you still need, or skip them."),
		_lt("What to Do with These Budgets"),
		(skip(_lt("Each budget stays in QuickBooks only, and its item closes with the reason.")), keep()),
		scope="budget",
		category=None,
	),
)
BY_ID = {p.id: p for p in PATTERNS}


def cause_regex(text: str) -> re.Pattern:
	"""A cause with its placeholders ({0}) as a match of any text."""
	parts = re.split(r"\{\d+\}", text)
	return re.compile("^" + "(.+?)".join(re.escape(p) for p in parts) + "$")


def regexes(pattern: Pattern) -> list:
	"""The causes in English and in the language of the site, which the summary uses."""
	if not pattern.compiled:
		texts = {*pattern.causes, *(_(c) for c in pattern.causes)}
		pattern.compiled.extend(cause_regex(t) for t in texts)
	return pattern.compiled


def pattern_of(item) -> Pattern | None:
	"""The pattern of one review item (a row with category, summary and detail), or None."""
	detail = item.get("detail") or {}
	if isinstance(detail, str):
		detail = frappe.parse_json(detail or "{}")
	scope = detail.get("scope")
	summary = (item.get("summary") or "").strip()
	for pattern in PATTERNS:
		if pattern.scope:
			if scope == pattern.scope:
				return pattern
			continue
		if item.get("category") != pattern.category:
			continue
		if any(r.match(summary) for r in regexes(pattern)):
			return pattern
	return None
