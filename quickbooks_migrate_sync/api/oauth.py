"""OAuth 2.0 connect flow. The state value binds the callback to one connection and one user."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_migrate_sync.api.constants import OAUTH_STATE_TTL_SECONDS
from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
from quickbooks_migrate_sync.api.transport import TransportError
from quickbooks_migrate_sync.auth.base import get_provider

STATE_CACHE_PREFIX = "qbo_oauth_state"


def start_connect(connection) -> str:
	"""Store a state value for ten minutes and return the Intuit authorize URL."""
	if not connection.client_id or not connection.get_secret("client_secret"):
		frappe.throw(
			_("The connection has no client ID or client secret, so enter the Intuit app keys first."),
			title=_("Intuit App Keys Missing"),
		)
	state = frappe.generate_hash(length=32)
	frappe.cache.set_value(
		f"{STATE_CACHE_PREFIX}:{state}",
		{"connection": connection.name, "user": frappe.session.user},
		expires_in_sec=OAUTH_STATE_TTL_SECONDS,
	)
	return get_provider(connection).authorize_url(connection, state)


def pop_state(state: str | None) -> str:
	"""Return the connection name for a state value, once. Refuse a wrong or used state."""
	entry = frappe.cache.get_value(f"{STATE_CACHE_PREFIX}:{state}", expires=True) if state else None
	if not entry or entry.get("user") != frappe.session.user:
		frappe.throw(
			_("The state value of this callback is unknown, so start the connection again from the form."),
			frappe.PermissionError,
			title=_("Invalid OAuth State"),
		)
	frappe.cache.delete_value(f"{STATE_CACHE_PREFIX}:{state}")
	return entry["connection"]


@frappe.whitelist(methods=["GET"])
def callback(
	code: str | None = None, state: str | None = None, realmId: str | None = None, error: str | None = None
):
	"""Intuit redirects here. Exchange the code, store the tokens, and open the connection form."""
	connection_name = pop_state(state)
	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	connection.check_permission("write")
	if error or not code:
		connection.set_last_error(_("Intuit returned {0} instead of a code.").format(error or "no code"))
	else:
		_finish_connect(connection, code, realmId)
	# A GET does not commit on its own. The tokens must survive this request.
	frappe.local.flags.commit = True
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = f"/desk/quickbooks-connection/{connection.name}"


def _finish_connect(connection, code: str, realm_id: str | None) -> None:
	try:
		tokens = get_provider(connection).exchange_code(connection, code)
	except (QuickBooksAPIError, TransportError) as e:
		message = e.info.message if isinstance(e, QuickBooksAPIError) else str(e)
		connection.set_last_error(message)
		return
	mirror = {}
	if realm_id:
		other = frappe.db.get_value(
			"QuickBooks Connection",
			{"environment": connection.environment, "realm_id": realm_id, "name": ("!=", connection.name)},
		)
		if other:
			connection.set_last_error(
				_("Realm {0} is already linked to connection {1}, so disconnect it there first.").format(
					realm_id, other
				)
			)
			return
		mirror = {"realm_id": realm_id, "connected_on": now_datetime()}
	connection.store_tokens(
		tokens.access_token, tokens.refresh_token, tokens.expires_in, tokens.refresh_expires_in
	)
	# This is a short request, so the row copy of the state is written here (see token_store.py).
	mirror.update(connection.mirror_values())
	mirror.update(dict.fromkeys(("access_token", "refresh_token"), connection.access_token))
	connection.db_set(mirror, update_modified=False)
