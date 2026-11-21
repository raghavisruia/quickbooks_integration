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
def load_tax_codes(connection: str) -> list:
	return wizard.load_tax_codes(_connection(connection))


@frappe.whitelist(methods=["POST"])
def save_mapping(
	connection: str, values: dict | str | None = None, tax_maps: list | str | None = None
) -> dict:
	values = json.loads(values) if isinstance(values, str) else (values or {})
	tax_maps = json.loads(tax_maps) if isinstance(tax_maps, str) else (tax_maps or [])
	return wizard.save_mapping(_connection(connection), values, tax_maps)
