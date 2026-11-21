"""The guided setup: step order, step state, and the step actions (SPEC section 8)."""

import json
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from quickbooks_migrate_sync.api.client import QuickBooksAuthError, QuickBooksClient
from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
from quickbooks_migrate_sync.api.transport import TransportError
from quickbooks_migrate_sync.setup.company import set_company
from quickbooks_migrate_sync.setup.profile import PROFILE_FIELDS, read_company_profile
from quickbooks_migrate_sync.setup.readiness import CHECK_FAILED, run_readiness_check
from quickbooks_migrate_sync.setup.taxes import sync_tax_maps

STEPS = ("connect", "company", "dates", "readiness", "mapping", "migrate", "reconcile", "sync_mode", "final")
# Steps that later phases build. The wizard shows them locked.
LOCKED_STEPS = ("migrate", "reconcile", "sync_mode", "final")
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
	return {
		"connect": status == "Connected",
		"company": bool(connection.company),
		"dates": bool(connection.cutover_date),
		"readiness": bool(cint(connection.readiness_accepted)),
		"mapping": bool(connection.temporary_opening_account)
		and bool(connection.tax_codes_loaded_on)
		and all(s != "Needs Mapping" for s in tax_maps),
		"migrate": bool(cint(connection.migration_complete)),
		"reconcile": bool(cint(connection.reconciled)),
		"sync_mode": connection.mode in ("One-way Sync", "Two-way Sync"),
		"final": False,
	}


def first_incomplete_step(status: dict) -> str:
	for step in STEPS:
		if not status.get(step):
			return step
	return STEPS[-1]


def setup_state(connection_name: str | None = None) -> dict:
	"""Everything the wizard page needs to render."""
	connections = frappe.get_list(
		"QuickBooks Connection",
		fields=["name", "company", "environment", "status", "qbo_company_name", "mode"],
		order_by="creation asc",
	)
	# An unknown or unreadable name falls back to the first connection the user can read.
	readable = {c["name"] for c in connections}
	if connection_name not in readable:
		connection_name = connections[0]["name"] if connections else None
	state = {
		"connections": connections,
		"steps": list(STEPS),
		"locked_steps": list(LOCKED_STEPS),
		"connection": None,
	}
	if not connection_name or not frappe.db.exists("QuickBooks Connection", connection_name):
		return state
	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	connection.check_permission("read")
	status = step_status(connection)
	doc = connection.as_dict()
	for secret in ("client_secret", "access_token", "refresh_token", "webhook_verifier_token"):
		doc.pop(secret, None)
	doc.update(connection.mirror_values())
	doc["secret_hints"] = connection.get_secret_hints()
	state.update(
		{
			"connection": doc,
			"step_status": status,
			"current_step": first_incomplete_step(status),
			"readiness": json.loads(connection.readiness_report or "[]"),
			"tax_maps": tax_map_rows(connection.name),
			"default_cutover_date": default_cutover_date(connection.company),
			"default_temporary_opening_account": default_temporary_opening_account(connection.company),
		}
	)
	return state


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


def tax_map_rows(connection_name: str) -> list[dict]:
	return frappe.get_all(
		"QuickBooks Tax Map",
		filters={"connection": connection_name},
		fields=[
			"name",
			"qbo_tax_code_id",
			"qbo_tax_code_name",
			"rate_percent",
			"tax_type",
			"status",
			"sales_template",
			"purchase_template",
			"item_tax_template",
			"tax_account",
		],
		order_by="qbo_tax_code_name asc",
	)


# ------------------------------------------------------------ step actions


def save_connect(connection_name, environment, client_id, client_secret, webhook_verifier_token) -> dict:
	"""Create or update the connection row with the Intuit app keys. An empty secret keeps the stored one."""
	if connection_name and frappe.db.exists("QuickBooks Connection", connection_name):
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
	if webhook_verifier_token and webhook_verifier_token.strip():
		connection.webhook_verifier_token = webhook_verifier_token.strip()
	connection.save()
	return {"connection": connection.name}


def read_profile(connection) -> dict:
	with quickbooks_errors():
		values = read_company_profile(connection, QuickBooksClient(connection))
	return {field: values.get(field) for field in PROFILE_FIELDS}


def save_company(connection, path, company, company_name, abbr) -> dict:
	return set_company(connection, path, company, company_name, abbr)


def save_dates(connection, cutover_date, history_start_date) -> dict:
	connection.cutover_date = getdate(cutover_date) if cutover_date else None
	connection.history_start_date = getdate(history_start_date) if history_start_date else None
	if not connection.cutover_date:
		frappe.throw(_("The cutover date is empty, so select one."), title=_("Cutover Date Missing"))
	if connection.mode == "Not Started":
		connection.mode = "Migrate"
	connection.save()
	return {"opening_date": str(connection.opening_date), "mode": connection.mode}


def run_readiness(connection) -> list[dict]:
	return run_readiness_check(connection, QuickBooksClient(connection))


def queue_readiness(connection) -> dict:
	"""The check pages through every list in QuickBooks, so it runs as a job, not in the request."""
	connection.db_set({"readiness_report": None, "readiness_accepted": 0})
	frappe.enqueue(
		"quickbooks_migrate_sync.setup.readiness.readiness_job",
		queue="long",
		job_id=f"qbo-readiness::{connection.name}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
	)
	return {"queued": True}


def accept_readiness(connection, stock_value_tolerance) -> dict:
	report = json.loads(connection.readiness_report or "[]")
	if not report:
		frappe.throw(
			_("No readiness report exists yet, so run the readiness check first."),
			title=_("Readiness Not Run"),
		)
	if any(item.get("key") == CHECK_FAILED for item in report):
		frappe.throw(_("The readiness check failed, so run it again."), title=_("Readiness Failed"))
	connection.db_set({"readiness_accepted": 1, "stock_value_tolerance": flt(stock_value_tolerance)})
	return {"readiness_accepted": 1}


def load_tax_codes(connection) -> list[dict]:
	with quickbooks_errors():
		return sync_tax_maps(connection, QuickBooksClient(connection))


@contextmanager
def quickbooks_errors():
	"""Turn a QuickBooks failure in a step action into one titled sentence for the user."""
	try:
		yield
	except QuickBooksAuthError as e:
		frappe.throw(str(e), title=_("Reconnect Needed"))
	except QuickBooksAPIError as e:
		frappe.throw(e.info.message, title=_("QuickBooks Error"))
	except TransportError:
		frappe.throw(
			_("QuickBooks is not reachable, so check the network."), title=_("QuickBooks Not Reachable")
		)


def save_mapping(connection, values: dict, tax_maps: list[dict]) -> dict:
	clean = {field: values.get(field) for field in MAPPING_FIELDS if field in values}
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
