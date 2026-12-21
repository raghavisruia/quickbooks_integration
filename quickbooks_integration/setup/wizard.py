"""The guided setup: step order, step state, and the step actions (SPEC section 8)."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.migrate.jobs import last_failure, masters_job_running
from quickbooks_integration.setup.company import set_company
from quickbooks_integration.setup.connection_rules import migration_started
from quickbooks_integration.setup.chart.status import accounts_reviewed
from quickbooks_integration.setup.failures import plain_failure, tax_failure
from quickbooks_integration.setup.profile import PROFILE_FIELDS, read_company_profile
from quickbooks_integration.setup.readiness import CHECK_FAILED, run_readiness_check
from quickbooks_integration.setup.step_errors import quickbooks_errors
from quickbooks_integration.setup.step_list import STEPS, phase_labels, step_list
from quickbooks_integration.setup.taxes import load_and_map, tax_codes_loaded, tax_map_rows

MAPPING_FIELDS = (
	"default_warehouse",
	"temporary_opening_account",
	"class_target",
	"location_target",
	"default_item_group",
	"default_customer_group",
	"default_supplier_group",
	"stock_value_tolerance",
)


def step_status(connection) -> dict:
	"""Which steps are complete. Computed from data, so a step can run again safely."""
	status = connection.token_store().read().get("status") or connection.status
	tax_maps = frappe.get_all("QuickBooks Tax Map", filters={"connection": connection.name}, pluck="status")
	company = bool(connection.company)
	taxes = (
		bool(connection.temporary_opening_account)
		and bool(tax_codes_loaded(connection))
		and all(s != "Needs Mapping" for s in tax_maps)
	)
	return {
		# The welcome and the choice of books are complete once the connection exists.
		"start": True,
		"environment": True,
		"app": bool(connection.client_id) and bool(connection.get_secret("client_secret")),
		# The sign-in is complete when QuickBooks gave access and ERPNext read the company.
		"connect": status == "Connected" and bool(connection.home_currency),
		"company": company,
		# The sync choice has a default on each field, so it is complete with the company.
		"sync": company,
		# The review of the chart of accounts (OI-19): the structure is applied.
		"accounts": company and accounts_reviewed(connection),
		"history": bool(connection.cutover_date),
		"taxes": taxes,
		# The custom fields are optional: the screen is complete when the user can reach it.
		"fields": taxes,
		"review": migration_started(connection),
		# The move is the last screen: it is complete when its Finish button ran.
		"migrate": bool(cint(connection.setup_complete)),
	}


def first_incomplete_step(status: dict) -> str:
	for step in STEPS:
		if not status.get(step):
			return step
	return STEPS[-1]


def setup_state(connection_name: str | None = None, with_companies: bool = True) -> dict:
	"""Everything the wizard page needs to render."""
	from quickbooks_integration.quickbooks_integration.doctype.quickbooks_connection.quickbooks_connection import (
		get_redirect_uri,
		get_webhook_url,
	)

	connections = frappe.get_list(
		"QuickBooks Connection",
		fields=["name", "company", "environment", "status", "qbo_company_name", "mode", "setup_complete"],
		order_by="creation asc",
	)
	# An unknown or unreadable name falls back to the first connection the user can read.
	readable = {c["name"] for c in connections}
	if connection_name not in readable:
		connection_name = connections[0]["name"] if connections else None
	state = {
		"connections": connections,
		"steps": step_list(),
		"phases": phase_labels(),
		"connection": None,
		# A new connection shows the redirect URI on the first step, before any save (P11-S01).
		"redirect_uri": get_redirect_uri(),
		"webhook_url": get_webhook_url(),
		"setup_complete": False,
	}
	from quickbooks_integration.setup.finish import company_cards, direction_of, sync_options, taxjar_values

	# One card for each QuickBooks company on the summary.
	# The cards cost queries for each connection, so a poll of one step leaves them out.
	state["companies"] = company_cards(connections) if with_companies else None
	state["any_complete"] = any(c["setup_complete"] for c in connections)
	if not connection_name or not frappe.db.exists("QuickBooks Connection", connection_name):
		return state
	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	connection.check_permission("read")
	status = step_status(connection)
	doc = connection.as_dict()
	for secret in ("client_secret", "access_token", "refresh_token", "webhook_verifier_token"):
		doc.pop(secret, None)
	doc.update(connection.mirror_values())
	# Only a user who can change the secrets gets their last four characters. For a reader, no
	# secret is decrypted.
	doc["secret_hints"] = connection.get_secret_hints() if connection.has_permission("write") else {}
	doc["tax_codes_loaded_on"] = tax_codes_loaded(connection)
	# The company and the dates are fixed once the migration wrote a document (connection_rules).
	doc["migration_started"] = migration_started(connection)
	# The sync choice of the Company step, in the words of its cards.
	doc["direction"] = direction_of(connection)
	# The country name for the screen; an unknown code shows as it is.
	doc["country_name"] = (
		frappe.db.get_value("Country", {"code": (connection.country or "").lower()}, "name")
		if connection.country
		else None
	)
	state.update(
		{
			"connection": doc,
			"step_status": status,
			"current_step": first_incomplete_step(status),
			"setup_complete": bool(cint(connection.setup_complete)),
			"tax_maps": tax_map_rows(connection.name),
			"tax_templates": tax_templates(connection.company),
			"default_cutover_date": default_cutover_date(connection.company),
			"default_temporary_opening_account": default_temporary_opening_account(connection.company),
			"job_running": masters_job_running(connection.name),
			"last_failure": plain_failure(last_failure(connection.name)),
			# Only a later load of the tax codes clears a failure of the tax job.
			"tax_failure": tax_failure(connection.name),
			"sync_options": sync_options(connection),
			# Empty when TaxJar is not installed: Map taxes then shows no TaxJar options.
			"taxjar": taxjar_values(connection),
			# The Taxes step (design of 20 Dec 2026): the items to review and the codes by state.
			"tax_review": tax_review_of(connection),
		}
	)
	return state


def tax_review_of(connection) -> dict | None:
	"""The Taxes step view, once the codes are loaded (setup/tax_issues.py)."""
	from quickbooks_integration.setup.tax_issues import tax_review

	if not connection.company or not tax_codes_loaded(connection):
		return None
	return tax_review(connection)


def tax_templates(company: str | None) -> dict:
	"""The tax templates of the company that the user can read, for the selects of the Taxes step."""
	if not company:
		return {"sales": [], "purchase": []}
	filters = {"company": company, "disabled": 0}
	return {
		"sales": frappe.get_list(
			"Sales Taxes and Charges Template", filters=filters, pluck="name", order_by="name asc"
		),
		"purchase": frappe.get_list(
			"Purchase Taxes and Charges Template", filters=filters, pluck="name", order_by="name asc"
		),
	}


def default_temporary_opening_account(company: str | None) -> str | None:
	"""The ledger account of type Temporary that ERPNext makes for each company chart."""
	if not company:
		return None
	return frappe.db.get_value(
		"Account",
		{"company": company, "account_type": "Temporary", "is_group": 0, "disabled": 0},
		"name",
		order_by="lft asc",
	)


def default_cutover_date(company: str | None) -> str | None:
	"""D4: the last day of the last closed fiscal year of the company.

	A fiscal year with no company rows applies to every company.
	"""
	rows = frappe.get_all(
		"Fiscal Year",
		filters={"year_end_date": ("<", nowdate()), "disabled": 0},
		fields=["name", "year_end_date"],
		order_by="year_end_date desc",
	)
	companies: dict[str, set] = {}
	for link in frappe.get_all(
		"Fiscal Year Company",
		filters={"parent": ("in", [r.name for r in rows] or [""])},
		fields=["parent", "company"],
	):
		companies.setdefault(link.parent, set()).add(link.company)
	for row in rows:
		linked = companies.get(row.name)
		if not linked or not company or company in linked:
			return str(row.year_end_date)
	return None


# ------------------------------------------------------------ step actions


def save_connect(
	connection_name, environment, client_id, client_secret, webhook_verifier_token, live_updates=None
) -> dict:
	"""Create or update the connection row with the Intuit app keys. An empty secret keeps the stored
	one. "Live updates" off clears the webhook verifier token, so QuickBooks webhooks are refused."""
	if connection_name:
		if not frappe.db.exists("QuickBooks Connection", connection_name):
			frappe.throw(
				_("Connection {0} does not exist, so open the setup again.").format(connection_name),
				title=_("Connection Not Found"),
			)
		connection = frappe.get_doc("QuickBooks Connection", connection_name)
		connection.check_permission("write")
	else:
		connection = frappe.new_doc("QuickBooks Connection")
		connection.company = ""
		connection.environment = environment or "Sandbox"
	if client_id:
		connection.client_id = client_id.strip()
	# A pasted key can carry spaces. The connection test strips them, so the save does too.
	if client_secret and client_secret.strip():
		connection.client_secret = client_secret.strip()
	if live_updates is not None and not cint(live_updates):
		connection.webhook_verifier_token = None
	elif webhook_verifier_token and webhook_verifier_token.strip():
		connection.webhook_verifier_token = webhook_verifier_token.strip()
	# The token is on this screen, so the speed follows it here too.
	from quickbooks_integration.setup.finish import apply_speed

	apply_speed(connection)
	connection.save()
	return {"connection": connection.name}


def read_profile(connection) -> dict:
	with quickbooks_errors():
		values = read_company_profile(connection, QuickBooksClient(connection))
	return {field: values.get(field) for field in PROFILE_FIELDS}


def queue_profile(connection) -> None:
	"""After the OAuth return, read the QuickBooks company profile in a short job (P11-S03)."""
	frappe.enqueue(
		"quickbooks_integration.setup.wizard.profile_job",
		queue="short",
		# A new id for each return from Intuit: a job that is still ending must not swallow it.
		job_id=f"qbo-profile::{connection.name}::{frappe.generate_hash(length=8)}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
		user=frappe.session.user,
	)


def profile_job(connection_name: str, user: str | None = None) -> None:
	"""Worker: read the profile. A failure stays on the connection as its last error."""
	from quickbooks_integration.setup.migration import publish_progress

	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	try:
		read_company_profile(connection, QuickBooksClient(connection))
	except Exception as e:
		frappe.db.rollback()
		connection.set_last_error(frappe.utils.strip_html(str(e))[:500])
		frappe.log_error(
			title="QuickBooks profile read failed",
			reference_doctype="QuickBooks Connection",
			reference_name=connection_name,
		)
	publish_progress(connection_name, "connect", user)


def save_company(
	connection,
	path,
	company,
	company_name,
	abbr,
	cutover_date=None,
	history_start_date=None,
	with_dates: bool = False,
	sync: dict | None = None,
) -> dict:
	"""The company and the sync choice of the Company step. The dates are on the History step;
	an old caller can still send them here (P11-S05)."""
	from quickbooks_integration.setup.finish import save_sync

	# After the migration starts, the company stays fixed: only the sync choice can change.
	result = {} if migration_started(connection) else set_company(connection, path, company, company_name, abbr)
	connection.reload()
	if sync is not None:
		save_sync(
			connection,
			sync.get("direction"),
			sync.get("speed"),
			sync.get("rules"),
			sync.get("webhook_verifier_token"),
		)
		connection.save()
	if with_dates or cutover_date:
		connection.reload()
		result.update(save_dates(connection, cutover_date, history_start_date))
	return result


def save_history(connection, history_start_date, cutover_date) -> dict:
	"""The History step: copy QuickBooks transactions from one date, and go live on another. The
	QuickBooks totals of the day before the first date become the opening balances. The same date
	twice copies no transactions: the opening balances are of the day before the go-live date."""
	if history_start_date and cutover_date and getdate(history_start_date) > getdate(cutover_date):
		frappe.throw(
			_("The copy date is after the go-live date, so select an earlier copy date."),
			title=_("Dates in the Wrong Order"),
		)
	if history_start_date and cutover_date and getdate(history_start_date) == getdate(cutover_date):
		history_start_date = None
	return save_dates(connection, cutover_date, history_start_date)


def save_dates(connection, cutover_date, history_start_date) -> dict:
	connection.cutover_date = getdate(cutover_date) if cutover_date else None
	connection.history_start_date = getdate(history_start_date) if history_start_date else None
	if not connection.cutover_date:
		frappe.throw(_("The start date is empty, so select one."), title=_("Start Date Missing"))
	if connection.mode == "Not Started":
		connection.mode = "Migrate"
	connection.save()
	return {"opening_date": str(connection.opening_date), "mode": connection.mode}


def run_readiness(connection) -> list[dict]:
	return run_readiness_check(connection, QuickBooksClient(connection))


def queue_readiness(connection) -> dict:
	from quickbooks_integration.setup.migration import queue_readiness as queue

	return queue(connection)


def accept_readiness(connection, stock_value_tolerance) -> dict:
	report = json.loads(connection.readiness_report or "[]")
	if not report:
		frappe.throw(
			_("Your data is not checked yet, so click Check again on the Move data step."),
			title=_("Data Not Checked"),
		)
	if any(item.get("key") == CHECK_FAILED for item in report):
		frappe.throw(
			_("The check of your data failed, so click Check again on the Move data step."),
			title=_("Data Check Failed"),
		)
	connection.db_set({"readiness_accepted": 1, "stock_value_tolerance": flt(stock_value_tolerance)})
	return {"readiness_accepted": 1}


def load_tax_codes(connection) -> list[dict]:
	if not connection.company:
		frappe.throw(
			_("The connection has no company yet, so finish the Company step first."),
			title=_("Company Missing"),
		)
	if masters_job_running(connection.name):
		# The masters job writes the same Sync Runs and Tax Map rows.
		frappe.throw(
			_("The migration is running, so load the tax codes after it ends."),
			title=_("Migration Running"),
		)
	with quickbooks_errors():
		load_and_map(connection, QuickBooksClient(connection))
	return tax_map_rows(connection.name)


def save_mapping(connection, values: dict, tax_maps: list[dict]) -> dict:
	from quickbooks_integration.setup.finish import taxjar_values

	clean = {field: values.get(field) for field in MAPPING_FIELDS if field in values}
	# The TaxJar options of "More options", only where TaxJar is installed.
	for field in taxjar_values(connection):
		if values.get(field) is not None:
			connection.set(field, cint(values[field]))
	for field in (
		"default_warehouse",
		"temporary_opening_account",
		"default_item_group",
		"default_customer_group",
		"default_supplier_group",
	):
		if clean.get(field) is not None:
			connection.set(field, clean[field] or None)
	for field in ("class_target", "location_target"):
		if clean.get(field):
			connection.set(field, clean[field])
	if "stock_value_tolerance" in clean:
		connection.stock_value_tolerance = flt(clean["stock_value_tolerance"])
	connection.save()
	for row in tax_maps or []:
		save_tax_map_row(connection.name, row)
	return {"step_status": step_status(connection)}


def open_taxes(connection) -> dict:
	"""The Taxes step opened: load the tax codes once, when none are loaded, no job runs, and the
	last load did not fail (P11-S06). A failure waits for the user's "Try again"."""
	from quickbooks_integration.migrate.jobs import queue_tax_codes

	if not connection.company:
		frappe.throw(
			_("The connection has no company yet, so finish the Company step first."),
			title=_("Company Missing"),
		)
	failed = last_failure(connection.name, ("tax",), ("masters:TaxCode",))
	if tax_codes_loaded(connection) or masters_job_running(connection.name) or failed:
		return {"queued": False}
	return queue_tax_codes(connection)


def save_taxes(connection, values: dict, tax_maps: list[dict]) -> dict:
	"""Save the tax map and the defaults. A code that is still "To map" stops the step (P11-S07)."""
	result = save_mapping(connection, values, tax_maps)
	open_code = frappe.db.get_value(
		"QuickBooks Tax Map",
		{"connection": connection.name, "status": "Needs Mapping"},
		["qbo_tax_code_name", "qbo_tax_code_id"],
		as_dict=True,
	)
	if open_code:
		frappe.throw(
			_("Select a template for {0}, or select Do not map.").format(
				open_code.qbo_tax_code_name or open_code.qbo_tax_code_id
			),
			title=_("Tax Code Not Mapped"),
		)
	if not connection.temporary_opening_account:
		frappe.throw(_("Select the opening balance account."), title=_("Opening Balance Account Missing"))
	return result


def save_tax_map_row(connection_name: str, row: dict) -> None:
	name = row.get("name")
	if not name or frappe.db.get_value("QuickBooks Tax Map", name, "connection") != connection_name:
		frappe.throw(
			_("Tax map row {0} belongs to another connection, so load the tax codes again.").format(name),
			title=_("Invalid Row"),
		)
	doc = frappe.get_doc("QuickBooks Tax Map", name)
	for field in ("sales_template", "purchase_template", "item_tax_template", "tax_account"):
		if field in row:
			doc.set(field, row.get(field) or None)
	if row.get("status") in ("Ignored", "Needs Mapping", "Mapped"):
		doc.status = row["status"]
	elif doc.templates_complete():
		doc.status = "Mapped"
	else:
		doc.status = "Needs Mapping"
	doc.save()
