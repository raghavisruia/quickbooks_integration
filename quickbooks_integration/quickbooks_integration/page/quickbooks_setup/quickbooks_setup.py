"""Whitelisted methods of the QuickBooks Setup page (six steps and the company list).

The steps are Before you start, Connect, Company, History, Map taxes, and Move data. Move data ends
with Finish, which turns on the sync that the Company step chose. The work of each step is in
setup/wizard.py, setup/migration.py, and setup/finish.py.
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
	new_tab: bool = False,
) -> dict:
	"""Save the keys on the screen, then give the Intuit authorize URL (P11-S02). Intuit uses the
	saved keys, so a changed secret is saved first. With `new_tab`, Intuit opens in a new tab."""
	from quickbooks_integration.api.oauth import start_connect

	frappe.has_permission("QuickBooks Connection", "write", throw=True)
	saved = wizard.save_connect(connection, environment, client_id, client_secret, None)
	return {
		"connection": saved["connection"],
		"url": start_connect(_connection(saved["connection"]), "setup", new_tab=new_tab),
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
	sync: dict | str | None = None,
) -> dict:
	"""The company, and where the team works after the move (the sync choice)."""
	return wizard.save_company(
		_connection(connection),
		path,
		company,
		company_name,
		abbr,
		cutover_date,
		history_start_date,
		sync=_json(sync, None),
	)


@frappe.whitelist(methods=["POST"])
def save_sync(connection: str, sync: dict | str) -> dict:
	"""The screen "Where will your team work after the move?": the direction, the speed, the rules."""
	from quickbooks_integration.setup.finish import save_sync as save

	doc = _connection(connection)
	values = _json(sync, {})
	save(doc, values.get("direction"), values.get("speed"), values.get("rules"), values.get("webhook_verifier_token"))
	doc.save()
	return {"saved": True}


@frappe.whitelist(methods=["POST"])
def copy_to_production(connection: str, company_name: str | None = None) -> dict:
	"""Set up production: a new Production connection with the settings of this test company."""
	from quickbooks_integration.setup.finish import copy_to_production as copy

	frappe.has_permission("QuickBooks Connection", "create", throw=True)
	return copy(_connection(connection, "read"), company_name)


# ------------------------------------------------------------ Accounts (design of 20 Dec 2026, OI-19)


def _company_connection(name: str):
	connection = _connection(name)
	if not connection.company:
		frappe.throw(
			frappe._("The connection has no company yet, so finish the Company step first."),
			title=frappe._("Company Missing"),
		)
	return connection


@frappe.whitelist(methods=["POST"])
def open_accounts(connection: str, refresh: int | str = 0) -> dict:
	"""The Accounts step: read the QuickBooks accounts once (again on refresh) and give the review.
	Reads only from QuickBooks."""
	from quickbooks_integration.setup.chart.review import load_accounts

	return load_accounts(_company_connection(connection), bool(frappe.utils.cint(refresh)))


@frappe.whitelist(methods=["POST"])
def decide_chart(
	connection: str, finding: str, pick: str, value: str | None = None, values: dict | str | None = None
) -> dict:
	"""A choice on one finding: "suggested" (Accept) or "other" (Use This Instead)."""
	from quickbooks_integration.setup.chart.review import decide

	if pick not in ("suggested", "other"):
		frappe.throw(frappe._("The choice must be suggested or other."), title=frappe._("Choice Not Valid"))
	# A request sends an empty value as "", which is no JSON.
	return decide(_company_connection(connection), finding, pick, value, _json(values or None, None))


@frappe.whitelist(methods=["POST"])
def undo_chart_decision(connection: str, finding: str) -> dict:
	"""Change: the finding is open again."""
	from quickbooks_integration.setup.chart.review import undo

	return undo(_company_connection(connection), finding)


@frappe.whitelist(methods=["POST"])
def move_chart_account(connection: str, account: str, group: str) -> dict:
	from quickbooks_integration.setup.chart.review import move

	return move(_company_connection(connection), account, group)


@frappe.whitelist(methods=["POST"])
def add_chart_group(connection: str, parent: str, label: str) -> dict:
	from quickbooks_integration.setup.chart.review import add_group

	return add_group(_company_connection(connection), parent, label)


@frappe.whitelist(methods=["POST"])
def save_accounts(connection: str) -> dict:
	"""Apply Structure: store the plan. The accounts follow it when they come in (Taxes step)."""
	from quickbooks_integration.setup.chart.review import apply_structure

	return apply_structure(_company_connection(connection))


# ------------------------------------------------------------ History


@frappe.whitelist(methods=["POST"])
def save_history(connection: str, history_start_date: str | None = None, cutover_date: str | None = None) -> dict:
	return wizard.save_history(_connection(connection), history_start_date, cutover_date)


@frappe.whitelist(methods=["POST"])
def get_first_transaction(connection: str) -> dict:
	"""The date of the first transaction in QuickBooks, read once a day (setup/first_transaction.py)."""
	from quickbooks_integration.setup.first_transaction import first_transaction

	return first_transaction(_connection(connection, "read"))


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


@frappe.whitelist(methods=["POST"])
def decide_tax_item(connection: str, key: str, choice: str, value: dict | str | None = None) -> dict:
	"""A choice on an item of the Taxes step (Repeated Names, Agency Accounts, Older Tax Accounts).
	Returns the step view again. Nothing goes to QuickBooks."""
	from quickbooks_integration.setup.tax_decisions import decide

	return decide(_connection(connection), key, choice, _json(value, {}))


@frappe.whitelist(methods=["POST"])
def change_tax_item(connection: str, key: str) -> dict:
	""""Change" on a done item: undo the choice, so the item asks again."""
	from quickbooks_integration.setup.tax_decisions import change

	return change(_connection(connection), key)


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
def accept_rate_precision(connection: str) -> dict:
	"""Accept on "Unit Prices With More Decimals": the rates of the item tables keep the decimals
	that the QuickBooks prices need (OI-9). It is a step of the setup, so it needs write."""
	from quickbooks_integration.setup.rate_precision import accept

	return accept(_connection(connection))


@frappe.whitelist(methods=["POST"])
def get_stock_fix_options(connection: str) -> dict:
	"""The accounts and suppliers of the Fix dialog, read from QuickBooks."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.setup.stock_fix import fix_options

	doc = _connection(connection)
	return fix_options(doc, QuickBooksClient(doc.name))


@frappe.whitelist(methods=["POST"])
def fix_stock_shortages(
	connection: str, rows: list | str, method: str, account: str | None = None, vendor: str | None = None
) -> dict:
	"""Add the missing stock in QuickBooks for each row, then check the data again."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.setup.stock_fix import fix

	doc = _connection(connection)
	return fix(doc, QuickBooksClient(doc.name), _json(rows, []), method, account, vendor)


@frappe.whitelist(methods=["POST"])
def undo_stock_fix(connection: str) -> dict:
	"""Delete the documents of the last fix in QuickBooks, then check the data again."""
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.setup.stock_fix import undo

	doc = _connection(connection)
	return undo(doc, QuickBooksClient(doc.name))


@frappe.whitelist(methods=["POST"])
def skip_tax_ids(connection: str) -> dict:
	"""End the tax ID row of the last screen without an import."""
	from quickbooks_integration.setup.tax_ids import set_step

	set_step(_connection(connection).name, "skipped")
	return {"state": "skipped"}


@frappe.whitelist(methods=["POST"])
def find_matches(connection: str) -> dict:
	from quickbooks_integration.migrate.jobs import queue_match

	return queue_match(_connection(connection))


@frappe.whitelist(methods=["POST"])
def accept_matches(connection: str, keys: list | str | None = None) -> dict:
	from quickbooks_integration.migrate.steps import accept_matches as accept

	return accept(_connection(connection), _json(keys, []))


@frappe.whitelist(methods=["POST"])
def start_migration(connection: str, options: dict | str | None = None) -> dict:
	"""Start the chain, or resume it from the step that stopped (P11-S09, P11-S10). `options` are
	the attachment settings of "More options": the migration copies attachments."""
	from quickbooks_integration.setup.finish import ATTACHMENT_FIELDS
	from quickbooks_integration.setup.migration import start_migration as start

	doc = _connection(connection)
	values = {k: v for k, v in _json(options, {}).items() if k in ATTACHMENT_FIELDS and v is not None}
	if values:
		doc.update(values)
		doc.save()
	return start(doc)


@frappe.whitelist(methods=["GET", "POST"])
def get_finish_state(connection: str) -> dict:
	"""What Finish does: the mode it sets, and the recurring documents that wait. Reads only."""
	from quickbooks_integration.setup.finish import finish_state

	return finish_state(_connection(connection, "read"))


@frappe.whitelist(methods=["POST"])
def accept_differences(connection: str) -> dict:
	"""Start the sync with the rows that still differ. Needs the right to change the connection."""
	from quickbooks_integration.setup.finish import accept_differences as accept

	return accept(_connection(connection))


@frappe.whitelist(methods=["POST"])
def finish_setup(connection: str, auto_repeats: list | str | None = None) -> dict:
	from quickbooks_integration.setup.finish import finish_setup as finish

	return finish(_connection(connection), _json(auto_repeats, []))


# ------------------------------------------------------------ custom fields (Company step)


@frappe.whitelist(methods=["GET", "POST"])
def get_field_maps(connection: str) -> dict:
	"""The custom fields section: the maps, and the fields on either side with no map."""
	from quickbooks_integration.setup.field_maps import field_state

	return field_state(_connection(connection, "read"))


@frappe.whitelist(methods=["GET", "POST"])
def get_field_options(connection: str, document_type: str) -> list:
	"""The fields of one ERPNext document that a map can fill."""
	from quickbooks_integration.setup.field_maps import field_options

	_connection(connection, "read")
	return field_options(document_type)


@frappe.whitelist(methods=["POST"])
def save_field_map(connection: str, values: dict | str, field_map: str | None = None) -> dict:
	from quickbooks_integration.setup.field_maps import save_field_map as save

	return save(_connection(connection), _json(values, {}), field_map)


@frappe.whitelist(methods=["POST"])
def remove_field_map(connection: str, field_map: str) -> dict:
	from quickbooks_integration.setup.field_maps import remove_field_map as remove

	remove(_connection(connection), field_map)
	return {"removed": field_map}
