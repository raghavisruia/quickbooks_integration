"""The placement rules of the chart review (design of 20 Dec 2026, OI-19).

Each QuickBooks account type and detail type always gives the same ERPNext group. No rule reads
an account name. A sub-account stays under its QuickBooks parent, which becomes a group.

ERPNext makes its chart from one of several templates ("Standard", "United States - Chart of
Accounts", and others), so a target names the groups that hold the same accounts in each template.
A target marked "new" is made only when an account goes into it.
"""

from frappe import _

# (QuickBooks AccountType, detail types or None for any other, target key). The first match wins.
RULES = (
	("Bank", None, "bank"),
	("Accounts Receivable", None, "receivable"),
	("Other Current Asset", ("CashOnHand", "UndepositedFunds"), "cash"),
	("Other Current Asset", ("Inventory",), "stock"),
	("Other Current Asset", ("PrepaidExpenses",), "prepaid"),
	("Other Current Asset", ("AllowanceForBadDebts",), "receivable"),
	(
		"Other Current Asset",
		("LoansToOfficers", "LoansToOthers", "LoansToStockholders", "EmployeeCashAdvances"),
		"loans_assets",
	),
	("Other Current Asset", None, "other_current_assets"),
	("Fixed Asset", ("AccumulatedDepreciation", "AccumulatedAmortization"), "accumulated_depreciation"),
	("Fixed Asset", None, "fixed_assets"),
	("Other Asset", ("SecurityDeposits",), "deposits"),
	("Other Asset", None, "investments"),
	("Accounts Payable", None, "payable"),
	("Credit Card", None, "credit_cards"),
	("Other Current Liability", ("SalesTaxPayable", "GlobalTaxPayable", "GlobalTaxSuspense"), "taxes"),
	("Other Current Liability", ("PayrollTaxPayable", "PayrollClearing"), "payroll"),
	(
		"Other Current Liability",
		("LoanPayable", "LineOfCredit", "ShortTermBorrowings", "NotesPayable"),
		"loans",
	),
	("Other Current Liability", None, "other_current_liabilities"),
	("Long Term Liability", None, "non_current_liabilities"),
	("Equity", None, "equity"),
	("Income", None, "direct_income"),
	("Other Income", None, "indirect_income"),
	("Cost of Goods Sold", None, "cogs"),
	("Expense", None, "indirect_expenses"),
	("Other Expense", None, "other_expenses"),
)

# key: (label, root type, ERPNext account type of the group or None, names in the chart templates,
# new: the parent target of a group that ERPNext makes when an account goes in, else None).
TARGETS = {
	"bank": (_("Bank Accounts"), "Asset", "Bank", ("Bank Accounts",), None),
	"receivable": (
		_("Accounts Receivable"),
		"Asset",
		"Receivable",
		("Accounts Receivable", "Trade Receivables"),
		None,
	),
	"cash": (_("Cash In Hand"), "Asset", "Cash", ("Cash In Hand", "Cash Accounts"), None),
	"stock": (_("Stock Assets"), "Asset", "Stock", ("Stock Assets", "Inventory"), None),
	"prepaid": (_("Prepaid Expenses"), "Asset", None, ("Prepaid Expenses",), "current_assets"),
	"loans_assets": (
		_("Loans and Advances (Assets)"),
		"Asset",
		None,
		("Loans and Advances (Assets)", "Other Receivables"),
		None,
	),
	"other_current_assets": (
		_("Other Current Assets"),
		"Asset",
		None,
		("Other Current Assets",),
		"current_assets",
	),
	"accumulated_depreciation": (
		_("Accumulated Depreciation"),
		"Asset",
		None,
		("Accumulated Depreciation",),
		"fixed_assets",
	),
	"fixed_assets": (_("Fixed Assets"), "Asset", "Fixed Asset", ("Fixed Assets",), None),
	"deposits": (
		_("Securities and Deposits"),
		"Asset",
		None,
		("Securities and Deposits", "Other Non-current Assets"),
		None,
	),
	"investments": (
		_("Investments"),
		"Asset",
		None,
		("Investments", "Short-term Investments", "Other Non-current Assets"),
		None,
	),
	"payable": (_("Accounts Payable"), "Liability", "Payable", ("Accounts Payable", "Trade Payables"), None),
	"credit_cards": (_("Credit Cards"), "Liability", None, ("Credit Cards",), "current_liabilities"),
	"taxes": (_("Duties and Taxes"), "Liability", "Tax", ("Duties and Taxes", "Sales Tax Liabilities"), None),
	"payroll": (_("Payroll Liabilities"), "Liability", None, ("Payroll Liabilities",), "current_liabilities"),
	"loans": (
		_("Loans (Liabilities)"),
		"Liability",
		None,
		("Loans (Liabilities)", "Short-term Borrowings"),
		None,
	),
	"other_current_liabilities": (
		_("Other Current Liabilities"),
		"Liability",
		None,
		("Other Current Liabilities",),
		"current_liabilities",
	),
	"non_current_liabilities": (
		_("Non-Current Liabilities"),
		"Liability",
		None,
		("Non-Current Liabilities", "Long-term Borrowings"),
		None,
	),
	"equity": (_("Equity"), "Equity", None, (), None),
	"direct_income": (_("Direct Income"), "Income", None, ("Direct Income", "Sales Revenue"), None),
	"indirect_income": (_("Indirect Income"), "Income", None, ("Indirect Income", "Other Income"), None),
	"cogs": (
		_("Cost of Goods Sold"),
		"Expense",
		None,
		("Cost of Goods Sold", "Cost of Sales"),
		"direct_expenses",
	),
	"indirect_expenses": (
		_("Indirect Expenses"),
		"Expense",
		None,
		("Indirect Expenses", "Operating Expenses"),
		None,
	),
	"other_expenses": (_("Other Expenses"), "Expense", None, ("Other Expenses",), "expenses"),
	# Parents of the new groups only.
	"current_assets": (_("Current Assets"), "Asset", None, ("Current Assets",), None),
	"current_liabilities": (_("Current Liabilities"), "Liability", None, ("Current Liabilities",), None),
	"direct_expenses": (_("Direct Expenses"), "Expense", None, ("Direct Expenses",), None),
	"expenses": (_("Expenses"), "Expense", None, (), None),
}

# The rule cards of "How ERPNext Places Each Account": QuickBooks type, detail type, target.
RULE_CARDS = (
	(
		_("Assets"),
		(
			("Bank", "", "bank"),
			("Accounts Receivable", "", "receivable"),
			("Other Current Asset", "Cash on Hand, Undeposited Funds", "cash"),
			("Other Current Asset", "Inventory", "stock"),
			("Other Current Asset", "Prepaid Expenses", "prepaid"),
			("Other Current Asset", "Allowance for Bad Debts", "receivable"),
			("Other Current Asset", "Loans, Employee Cash Advances", "loans_assets"),
			("Other Current Asset", _("any other"), "other_current_assets"),
			("Fixed Asset", "Accumulated Depreciation", "accumulated_depreciation"),
			("Fixed Asset", _("any other"), "fixed_assets"),
			("Other Asset", "Security Deposits", "deposits"),
			("Other Asset", _("any other"), "investments"),
		),
	),
	(
		_("Liabilities"),
		(
			("Accounts Payable", "", "payable"),
			("Credit Card", "", "credit_cards"),
			("Other Current Liability", "Sales Tax Payable", "taxes"),
			("Other Current Liability", "Payroll Tax Payable, Payroll Clearing", "payroll"),
			("Other Current Liability", "Loans, Line of Credit, Notes", "loans"),
			("Other Current Liability", _("any other"), "other_current_liabilities"),
			("Long Term Liability", "", "non_current_liabilities"),
		),
	),
	(_("Equity"), (("Equity", "", "equity"),)),
	(_("Income"), (("Income", "", "direct_income"), ("Other Income", "", "indirect_income"))),
	(
		_("Expenses"),
		(
			("Cost of Goods Sold", "", "cogs"),
			("Expense", "", "indirect_expenses"),
			("Other Expense", "", "other_expenses"),
		),
	),
)

ROOT_OF_CLASSIFICATION = {
	"Asset": "Asset",
	"Liability": "Liability",
	"Equity": "Equity",
	"Revenue": "Income",
	"Expense": "Expense",
}


def target_of(record: dict) -> str | None:
	"""The target key of a top-level QuickBooks account, from its type and detail type only."""
	kind, detail = record.get("AccountType"), record.get("AccountSubType")
	for rule_kind, details, target in RULES:
		if rule_kind == kind and (details is None or detail in details):
			return target
	return None


def type_text(record: dict) -> str:
	"""The QuickBooks type and detail type, as the account keeps them ("Bank \u203a Checking")."""
	kind, detail = record.get("AccountType") or "", record.get("AccountSubType") or ""
	return f"{kind} \u203a {detail}" if kind and detail else kind or detail


def rule_cards() -> list[dict]:
	return [
		{
			"root": root,
			"rules": [
				{"type": kind, "detail": detail, "group": TARGETS[key][0], "is_new": bool(TARGETS[key][4])}
				for kind, detail, key in rules
			],
		}
		for root, rules in RULE_CARDS
	]
