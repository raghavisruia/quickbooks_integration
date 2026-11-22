"""Whitelisted methods of the QuickBooks Setup page (Phase 11: six steps and a summary).

The steps are Before you start, Connect, Company, Map taxes, Move data, and Go live. The work of
each step is in setup/wizard.py, setup/migration.py, and setup/go_live.py.
"""

import json

import frappe

from quickbooks_integration.setup import wizard


def _connection(name: str, permtype: str = "write"):
	connection = frappe.get_doc("QuickBooks Connection", name)
	connection.check_permission(permtype)
	return connection


def _json(value, default):
	return json.loads(value) if isinstance(value, str) else (value if value is not None else default)


@frappe.whitelist(methods=["GET", "POST"])
def get_setup_state(connection: str | None = None, companies: int | str = 1) -> dict:
	"""The state of the wizard. Reads only, so GET and the POST that frappe.call sends are both fine.
	A poll of one step sends `companies=0`: the summary cards are left out."""
	frappe.has_permission("QuickBooks Connection", "read", throw=True)
	return wizard.setup_state(connection, bool(frappe.utils.cint(companies)))


@frappe.whitelist(methods=["GET", "POST"])
def get_setup_status() -> dict:
	"""For the alert of the workspace (P13-S03): can the user open the setup page, and is a
	connection that the user can read set up? A user who cannot open the setup page gets no alert."""
	can_setup = frappe.get_doc("Page", "quickbooks-setup").is_permitted()
	if not can_setup or not frappe.has_permission("QuickBooks Connection", "read"):
		return {"can_setup": bool(can_setup), "any_complete": False}
	done = frappe.get_list("QuickBooks Connection", filters={"setup_complete": 1}, pluck="name", limit=1)
	return {"can_setup": True, "any_complete": bool(done)}


# ------------------------------------------------------------ Connect


@frappe.whitelist(methods=["POST"])
def save_connect(
	connection: str | None = None,
	environment: str | None = None,
	client_id: str | None = None,
	client_secret: str | None = None,
	webhook_verifier_token: str | None = None,
	live_updates: int | str | None = None,
) -> dict:
	frappe.has_permission("QuickBooks Connection", "write", throw=True)
	return wizard.save_connect(
		connection, environment, client_id, client_secret, webhook_verifier_token, live_updates
	)


@frappe.whitelist(methods=["POST"])
def connect_url(
	connection: str | None = None,
	environment: str | None = None,
	client_id: str | None = None,
	client_secret: str | None = None,
) -> dict:
	"""Save the keys on the screen, then give the Intuit authorize URL (P11-S02). Intuit uses the
	saved keys, so a changed secret is saved first."""
	from quickbooks_integration.api.oauth import start_connect

	frappe.has_permission("QuickBooks Connection", "write", throw=True)
	saved = wizard.save_connect(connection, environment, client_id, client_secret, None)
	return {
		"connection": saved["connection"],
		"url": start_connect(_connection(saved["connection"]), "setup"),
	}


@frappe.whitelist(methods=["POST"])
def test_connection(connection: str, client_id: str | None = None, client_secret: str | None = None) -> dict:
	"""The connection test with the keys from the form. Nothing is saved."""
	from quickbooks_integration.setup.connection_test import run_connection_test

	return run_connection_test(_connection(connection), client_id, client_secret)


@frappe.whitelist(methods=["POST"])
def read_profile(connection: str) -> dict:
	return wizard.read_profile(_connection(connection))


# ------------------------------------------------------------ Company


@frappe.whitelist(methods=["POST"])
def save_company(
	connection: str,
	path: str,
	company: str | None = None,
	company_name: str | None = None,
	abbr: str | None = None,
	cutover_date: str | None = None,
	history_start_date: str | None = None,
) -> dict:
	return wizard.save_company(
		_connection(connection),
		path,
		company,
		company_name,
		abbr,
		cutover_date,
		history_start_date,
		with_dates=True,
	)


# ------------------------------------------------------------ Map taxes


@frappe.whitelist(methods=["POST"])
def open_taxes(connection: str) -> dict:
	"""The step opened: load the tax codes once, in a job (P11-S06)."""
	return wizard.open_taxes(_connection(connection))


@frappe.whitelist(methods=["POST"])
def load_tax_codes(connection: str) -> dict:
	"""Load the tax codes again ("Reload" and "Try again"). The page waits for the job's event."""
	from quickbooks_integration.migrate.jobs import queue_tax_codes

	connection = _connection(connection)
	if not connection.company:
		frappe.throw(
			frappe._("The connection has no company yet, so finish the Company step first."),
			title=frappe._("Company Missing"),
		)
	return queue_tax_codes(connection)


@frappe.whitelist(methods=["POST"])
def save_taxes(connection: str, values: dict | str | None = None, tax_maps: list | str | None = None) -> dict:
	return wizard.save_taxes(_connection(connection), _json(values, {}), _json(tax_maps, []))


# ------------------------------------------------------------ Move data


@frappe.whitelist(methods=["POST"])
def open_migrate(connection: str) -> dict:
	"""The step opened: queue the check of the data once (P11-S08), and give the view. A reader
	gets the view only (round 1 of phase 11)."""
	from quickbooks_integration.setup.migration import migrate_view
	from quickbooks_integration.setup.migration import open_migrate as open_step

	doc = _connection(connection, "read")
	if not doc.has_permission("write"):
		return {"queued": False, **migrate_view(doc)}
	return open_step(doc)


@frappe.whitelist(methods=["GET", "POST"])
def get_migrate_state(connection: str) -> dict:
	"""The data check, the matches, the checklist, and the result. Reads only."""
	from quickbooks_integration.setup.migration import migrate_view

	return migrate_view(_connection(connection, "read"))


@frappe.whitelist(methods=["POST"])
def run_readiness(connection: str) -> dict:
	"""Run the check of the data again (the refresh icon)."""
	return wizard.queue_readiness(_connection(connection))


@frappe.whitelist(methods=["POST"])
def find_matches(connection: str) -> dict:
	from quickbooks_integration.migrate.jobs import queue_match

	return queue_match(_connection(connection))


@frappe.whitelist(methods=["POST"])
def accept_matches(connection: str, keys: list | str | None = None) -> dict:
	from quickbooks_integration.migrate.steps import accept_matches as accept

	return accept(_connection(connection), _json(keys, []))


@frappe.whitelist(methods=["POST"])
def start_migration(connection: str) -> dict:
	"""Start the chain, or resume it from the step that stopped (P11-S09, P11-S10)."""
	from quickbooks_integration.setup.migration import start_migration as start

	return start(_connection(connection))


# ------------------------------------------------------------ Go live


@frappe.whitelist(methods=["GET", "POST"])
def get_go_live_state(connection: str) -> dict:
	"""The sync rules and the recurring documents that wait. Reads only."""
	from quickbooks_integration.setup.go_live import go_live_state

	return go_live_state(_connection(connection, "read"))


@frappe.whitelist(methods=["POST"])
def save_go_live(
	connection: str,
	sync_on: int | str = 0,
	direction: str | None = None,
	rules: dict | str | None = None,
	auto_repeats: list | str | None = None,
) -> dict:
	from quickbooks_integration.setup.go_live import save_go_live as save

	return save(_connection(connection), sync_on, direction, _json(rules, {}), _json(auto_repeats, []))
