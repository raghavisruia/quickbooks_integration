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


# Phase 6: the CDC read of the 20 changes of tests/seed_changes.py. CDC looks back 30 days, so the
# fixture is recorded once and is not in the live list (tests/live.py).
RECORDED_CHANGES_SINCE = "2026-11-21T06:56:01.761-08:00"
CHANGES_AS_OF = "2026-11-30"


def read_changes_data(client, context):
	from quickbooks_migrate_sync.api.cdc import read_changes
	from quickbooks_migrate_sync.api.reports import aging_detail, inventory_valuation, trial_balance
	from quickbooks_migrate_sync.engine.poll import poll_entities

	changes, server_time = read_changes(client, poll_entities(), RECORDED_CHANGES_SINCE)
	context["changes"] = {
		"changes": changes,
		"server_time": server_time,
		"trial_balance": trial_balance(client, RECORDED_YEAR_START, CHANGES_AS_OF),
		"inventory": inventory_valuation(client, CHANGES_AS_OF),
		"receivable": aging_detail(client, "AgedReceivableDetail", CHANGES_AS_OF),
		"payable": aging_detail(client, "AgedPayableDetail", CHANGES_AS_OF),
	}


def read_recent_changes(client, context):
	"""The live check of phase 6: one CDC read of the last day. No test replays it."""
	from frappe.utils import add_days, now_datetime

	from quickbooks_migrate_sync.api.cdc import read_changes
	from quickbooks_migrate_sync.engine.poll import poll_entities, qbo_time

	context["recent"] = read_changes(client, poll_entities(), qbo_time(add_days(now_datetime(), -1)))


def run_outbound(client, context):
	"""The live write check of phase 7 (tests/outbound_scenario.py)."""
	from quickbooks_migrate_sync.tests.outbound_scenario import run_all

	run_all(client, context)


def run_two_way(client, context):
	"""The 10 ERPNext-side changes of P7-S30 and the reports after them (tests/two_way_scenario.py)."""
	from quickbooks_migrate_sync.tests.two_way_scenario import run_all

	run_all(client, context)


def run_outbound_region(client, context):
	"""The live write check of phase 8 outside the US (tests/outbound_region_scenario.py)."""
	from quickbooks_migrate_sync.tests.outbound_region_scenario import run_all

	run_all(client, context)


def run_extras(client, context):
	"""The budgets, recurring templates, attachments, and custom field of phase 9 (tests/extras_scenario.py)."""
	from quickbooks_migrate_sync.tests.extras_scenario import run_all

	run_all(client, context)


SCENARIOS = {
	"company_info": [read_company_info],
	"company": [read_company_info, read_preferences],
	"masters": [read_all(entity) for entity in MASTER_ENTITIES],
	"opening": [read_opening_data],
	"report_cash_basis": [read_cash_basis_trial_balance],
	"history": [read_history_data],
	"changes": [read_changes_data],
	"cdc_recent": [read_recent_changes],
	"outbound": [run_outbound],
	"two_way": [run_two_way],
	"outbound_region": [run_outbound_region],
	"extras": [run_extras],
}
