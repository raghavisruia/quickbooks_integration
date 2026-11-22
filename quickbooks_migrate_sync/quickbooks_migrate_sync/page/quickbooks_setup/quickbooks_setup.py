"""Whitelisted methods of the QuickBooks Setup page. Each step is in setup/wizard.py."""

import json

import frappe
from frappe.utils import flt

from quickbooks_migrate_sync.setup import wizard


def _connection(name: str, permtype: str = "write"):
	connection = frappe.get_doc("QuickBooks Connection", name)
	connection.check_permission(permtype)
	return connection


@frappe.whitelist(methods=["GET", "POST"])
def get_setup_state(connection: str | None = None) -> dict:
	"""The state of the wizard. Reads only, so GET and the POST that frappe.call sends are both fine."""
	frappe.has_permission("QuickBooks Connection", "read", throw=True)
	return wizard.setup_state(connection)


@frappe.whitelist(methods=["POST"])
def save_connect(
	connection: str | None = None,
	environment: str | None = None,
	client_id: str | None = None,
	client_secret: str | None = None,
	webhook_verifier_token: str | None = None,
) -> dict:
	frappe.has_permission("QuickBooks Connection", "write", throw=True)
	return wizard.save_connect(connection, environment, client_id, client_secret, webhook_verifier_token)


@frappe.whitelist(methods=["POST"])
def test_connection(connection: str, client_id: str | None = None, client_secret: str | None = None) -> dict:
	"""The connection test with the keys from the form. Nothing is saved."""
	from quickbooks_migrate_sync.setup.connection_test import run_connection_test

	return run_connection_test(_connection(connection), client_id, client_secret)


@frappe.whitelist(methods=["POST"])
def connect_url(connection: str) -> str:
	"""The Intuit authorize URL for the Connect action of the wizard."""
	from quickbooks_migrate_sync.api.oauth import start_connect

	return start_connect(_connection(connection), return_to="setup")


@frappe.whitelist(methods=["POST"])
def read_profile(connection: str) -> dict:
	return wizard.read_profile(_connection(connection))


@frappe.whitelist(methods=["POST"])
def save_company(
	connection: str,
	path: str,
	company: str | None = None,
	company_name: str | None = None,
	abbr: str | None = None,
) -> dict:
	return wizard.save_company(_connection(connection), path, company, company_name, abbr)


@frappe.whitelist(methods=["POST"])
def save_dates(connection: str, cutover_date: str, history_start_date: str | None = None) -> dict:
	return wizard.save_dates(_connection(connection), cutover_date, history_start_date)


@frappe.whitelist(methods=["POST"])
def run_readiness(connection: str) -> dict:
	"""Queue the readiness check. The page polls the state until the report is stored."""
	return wizard.queue_readiness(_connection(connection))


@frappe.whitelist(methods=["POST"])
def accept_readiness(connection: str, stock_value_tolerance: float | str | None = 0) -> dict:
	return wizard.accept_readiness(_connection(connection), flt(stock_value_tolerance))


@frappe.whitelist(methods=["POST"])
def load_tax_codes(connection: str) -> dict:
	"""Queue the tax mapping step. The page polls the state until the job ends."""
	from quickbooks_migrate_sync.migrate.jobs import queue_tax_codes

	connection = _connection(connection)
	if not connection.company:
		frappe.throw(
			frappe._("The connection has no company yet, so finish the Company step first."),
			title=frappe._("Company Missing"),
		)
	return queue_tax_codes(connection)


@frappe.whitelist(methods=["POST"])
def save_mapping(
	connection: str, values: dict | str | None = None, tax_maps: list | str | None = None
) -> dict:
	values = json.loads(values) if isinstance(values, str) else (values or {})
	tax_maps = json.loads(tax_maps) if isinstance(tax_maps, str) else (tax_maps or [])
	return wizard.save_mapping(_connection(connection), values, tax_maps)


# ------------------------------------------------------------ Migrate step (phase 3)


@frappe.whitelist(methods=["GET", "POST"])
def get_migrate_state(connection: str) -> dict:
	"""The masters progress, the match pairs, and the last check R1. Reads only."""
	from quickbooks_migrate_sync.migrate.steps import migrate_state

	return migrate_state(_connection(connection, "read"))


@frappe.whitelist(methods=["POST"])
def find_matches(connection: str) -> dict:
	from quickbooks_migrate_sync.migrate.jobs import queue_match

	return queue_match(_connection(connection))


@frappe.whitelist(methods=["POST"])
def accept_matches(connection: str, keys: list | str | None = None) -> dict:
	from quickbooks_migrate_sync.migrate.steps import accept_matches as accept

	keys = json.loads(keys) if isinstance(keys, str) else (keys or [])
	return accept(_connection(connection), keys)


@frappe.whitelist(methods=["POST"])
def migrate_masters(connection: str) -> dict:
	from quickbooks_migrate_sync.migrate.steps import queue_masters

	return queue_masters(_connection(connection))


# ------------------------------------------------------------ Opening and Reconcile (phase 4)


@frappe.whitelist(methods=["POST"])
def migrate_opening(connection: str) -> dict:
	from quickbooks_migrate_sync.migrate.opening_jobs import queue_opening

	return queue_opening(_connection(connection))


@frappe.whitelist(methods=["POST"])
def run_reconciliation(connection: str) -> dict:
	from quickbooks_migrate_sync.migrate.opening_jobs import queue_reconciliation

	return queue_reconciliation(_connection(connection))


@frappe.whitelist(methods=["GET", "POST"])
def get_reconcile_state(connection: str) -> dict:
	"""The last reconciliation and the opening runs. Reads only."""
	from quickbooks_migrate_sync.migrate.opening_jobs import reconcile_state

	return reconcile_state(_connection(connection, "read"))


# ------------------------------------------------------------ Final Move (phase 9)


@frappe.whitelist(methods=["GET", "POST"])
def get_final_state(connection: str) -> dict:
	"""The Auto Repeat records of the recurring templates (D29). Reads only."""
	from quickbooks_migrate_sync.setup.final_move import final_state

	return final_state(_connection(connection, "read"))


@frappe.whitelist(methods=["POST"])
def enable_auto_repeats(connection: str, names: list | str | None = None) -> dict:
	from quickbooks_migrate_sync.setup.final_move import enable

	names = json.loads(names) if isinstance(names, str) else (names or [])
	return enable(_connection(connection), names)
