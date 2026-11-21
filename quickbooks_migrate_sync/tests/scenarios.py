"""Recorder scenarios. Each step takes the client and a context dict.

A scenario is a list of steps. The recorder runs them in sequence against a live
sandbox and stores every request and response (tests/record.py).
"""

from quickbooks_migrate_sync.api.query import query_all, query_one

# The list entities of SPEC 6.1 that a query can read, in dependency order.
MASTER_ENTITIES = (
	"Account",
	"TaxAgency",
	"TaxRate",
	"TaxCode",
	"Term",
	"PaymentMethod",
	"Class",
	"Department",
	"CustomerType",
	"Customer",
	"Vendor",
	"Employee",
	"Item",
	"CompanyCurrency",
)


def read_company_info(client, context):
	context["company_info"] = client.get("CompanyInfo", context["realm_id"])


def read_preferences(client, context):
	context["preferences"] = query_one(client, "Preferences")


def read_all(entity: str):
	def step(client, context):
		context.setdefault("masters", {})[entity] = query_all(client, entity)

	step.__name__ = f"read_all_{entity}"
	return step


# The opening date of the recorded opening data. Test connections use the same dates, so a
# replay matches the recorded report and query statements.
RECORDED_OPENING_DATE = "2026-10-31"
RECORDED_YEAR_START = "2026-01-01"


def read_opening_data(client, context):
	from quickbooks_migrate_sync.migrate.opening_data import read_opening

	context["opening"] = read_opening(client, RECORDED_OPENING_DATE, RECORDED_YEAR_START)


def read_cash_basis_trial_balance(client, context):
	"""A real cash basis response for the SPEC 5.7 test. QuickBooksClient.report always sends
	Accrual, so this step uses the low-level request with accounting_method=Cash."""
	params = {
		"start_date": RECORDED_YEAR_START,
		"end_date": RECORDED_OPENING_DATE,
		"accounting_method": "Cash",
	}
	context["cash_basis"] = client.request(
		"GET", "reports/TrialBalance", params=params, metered=True, entity="TrialBalance"
	)


# The history records are in the US sandbox (tests/seed_history.py). The day of the recording is
# "today" for the checks as of today, so a replay matches the recorded reports.
RECORDED_TODAY = "2026-11-21"


def read_history_data(client, context):
	from quickbooks_migrate_sync.migrate.history_data import read_history

	context["history"] = read_history(client, RECORDED_OPENING_DATE, RECORDED_TODAY, RECORDED_YEAR_START)


SCENARIOS = {
	"company_info": [read_company_info],
	"company": [read_company_info, read_preferences],
	"masters": [read_all(entity) for entity in MASTER_ENTITIES],
	"opening": [read_opening_data],
	"report_cash_basis": [read_cash_basis_trial_balance],
	"history": [read_history_data],
}
