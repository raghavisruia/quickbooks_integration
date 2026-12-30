"""OAuth 2.0 connect flow. The state value binds the callback to one connection and one user."""

import json
import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.api.constants import OAUTH_STATE_TTL_SECONDS
from quickbooks_integration.api.errors import QuickBooksAPIError, action_message
from quickbooks_integration.api.token_store import DUMMY
from quickbooks_integration.api.transport import TransportError
from quickbooks_integration.auth.base import get_provider

STATE_CACHE_PREFIX = "qbo_oauth_state"
# The setup page in the QuickBooks sidebar (Phase 11).
SETUP_ROUTE = "/desk/quickbooks/quickbooks-setup"
# The browser channel that tells the setup page and the form that a sign-in in another tab ended.
# The same name is in steps_setup.js and quickbooks_connection.js.
SIGNIN_CHANNEL = "quickbooks_signin"


def start_connect(connection, return_to: str | None = None, new_tab: bool = False) -> str:
	"""Store a state value for ten minutes and return the Intuit authorize URL.

	`return_to` is "setup" when the wizard starts the flow, so the callback opens the wizard again.
	`new_tab` is true when Intuit opens in a new tab: the callback then tells the first tab and
	closes the new one.
	"""
	if not connection.client_id or not connection.get_secret("client_secret"):
		frappe.throw(
			_("The connection has no client ID or client secret, so enter the Intuit app keys first."),
			title=_("Intuit App Keys Missing"),
		)
	state = frappe.generate_hash(length=32)
	frappe.cache.set_value(
		f"{STATE_CACHE_PREFIX}:{state}",
		{
			"connection": connection.name,
			"user": frappe.session.user,
			"return_to": return_to,
			"new_tab": bool(new_tab),
		},
		expires_in_sec=OAUTH_STATE_TTL_SECONDS,
	)
	return get_provider(connection).authorize_url(connection, state)


def pop_state(state: str | None) -> dict:
	"""Return the cache entry for a state value, once. Refuse a wrong or used state."""
	key = f"{STATE_CACHE_PREFIX}:{state}"
	entry = frappe.cache.get_value(key, expires=True) if state else None
	# The delete answers how many keys it removed: of two callbacks at once, only one removes the
	# state (phase 10 review).
	removed = frappe.cache.delete(frappe.cache.make_key(key)) if entry else 0
	if not entry or not removed or entry.get("user") != frappe.session.user:
		frappe.throw(state_refusal(), frappe.PermissionError, title=_("Sign-in Link Expired"))
	return entry


def state_refusal() -> str:
	"""One sentence for an old, used, or foreign sign-in link. The form and the setup page both
	have Connect to QuickBooks, so the fix fits either start."""
	return _("This sign-in link is old or was used already, so click Connect to QuickBooks again.")


@frappe.whitelist(methods=["GET"])
def callback(
	code: str | None = None, state: str | None = None, realmId: str | None = None, error: str | None = None
):
	"""Intuit redirects here. Exchange the code, store the tokens, and open the connection form."""
	try:
		entry = pop_state(state)
	except frappe.PermissionError:
		# A plain page in place of the raw error page of a refused request (the browser came here
		# from Intuit). Nothing is stored.
		frappe.clear_messages()
		frappe.respond_as_web_page(
			_("Sign-in Link Expired"),
			frappe.utils.escape_html(state_refusal()),
			http_status_code=403,
			indicator_color="orange",
			primary_action=SETUP_ROUTE,
			primary_label=_("Open Connections"),
		)
		return
	connection = frappe.get_doc("QuickBooks Connection", entry["connection"])
	connection.check_permission("write")
	connected = False
	# The URL values go into a stored text: only the forms that Intuit sends (phase 10 review).
	error = re.sub(r"[^a-z_]", "", (error or "").lower())[:64]
	realmId = realmId if (realmId or "").isdigit() else None
	if error or not code:
		# Plain words, with no Intuit error code on the screen (UX round 7 of phase 13).
		message = (
			_("You did not allow ERPNext to use QuickBooks. Click Connect to QuickBooks, then click Connect.")
			if error == "access_denied"
			else _(
				"QuickBooks did not finish the sign-in. Check the Client ID and the Client Secret, then click Connect to QuickBooks."
			)
		)
		connection.set_last_error(message)
		# The Intuit code stays in the Error Log for support (round 8 of phase 13). A refusal by the
		# user is not a fault, so it gets no entry.
		if error != "access_denied":
			frappe.log_error(
				title="QuickBooks sign-in did not finish",
				message=f"Connection {connection.name}: Intuit returned {error or 'no code'}.",
			)
	else:
		connected = _finish_connect(connection, code, realmId)
	if connected:
		from quickbooks_integration.setup.wizard import queue_profile

		# The profile read calls QuickBooks, so it runs in a short job, not in the redirect (P11-S03).
		queue_profile(connection)
	# A GET does not commit on its own. The tokens must survive this request.
	frappe.local.flags.commit = True
	setup = entry.get("return_to") == "setup"
	# Both answers open the Connect step: it shows "Connected" or the reason of the failure.
	route = (
		f"{SETUP_ROUTE}?connection={quote(connection.name)}&step=connect"
		if setup
		else f"/desk/quickbooks-connection/{quote(connection.name)}"
	)
	if entry.get("new_tab"):
		_close_signin_tab(connection.name, connected, route, setup)
		return
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = route


def _close_signin_tab(connection: str, connected: bool, route: str, setup: bool) -> None:
	"""The Intuit tab: tell the first tab that the sign-in ended, then close this tab.

	The first tab shows the result. When the browser keeps this tab open, the page says where the
	result is, and its button opens it.
	"""
	# The name goes into a script, so "</" cannot end the script early.
	name = json.dumps(connection).replace("</", "<\\/")
	channel = json.dumps(SIGNIN_CHANNEL)
	script = (
		"<script>(function () {"
		f"try {{ const c = new BroadcastChannel({channel}); c.postMessage({{ connection: {name} }}); c.close(); }} catch (e) {{}}"
		"window.close();"
		"})();</script>"
	)
	frappe.respond_as_web_page(
		_("Signed in to QuickBooks") if connected else _("QuickBooks Did Not Connect"),
		frappe.utils.escape_html(_("You can close this tab. The QuickBooks tab in ERPNext shows the result."))
		+ script,
		indicator_color="green" if connected else "orange",
		primary_action=route,
		primary_label=_("Open Connections") if setup else _("Open Connection"),
	)


def _finish_connect(connection, code: str, realm_id: str | None) -> bool:
	"""Store the tokens of the code. Return False when the attempt failed and was recorded."""
	# Check the realm before the code exchange, so a refused realm gets no grant at all.
	refusal = realm_refusal(connection, realm_id)
	if refusal:
		connection.set_last_error(refusal)
		return False
	try:
		tokens = get_provider(connection).exchange_code(connection, code)
	except (QuickBooksAPIError, TransportError) as e:
		connection.set_last_error(action_message(e))
		return False
	connection.store_tokens(
		tokens.access_token, tokens.refresh_token, tokens.expires_in, tokens.refresh_expires_in
	)
	if realm_id:
		# A step field: update modified, so a form open in another tab gets the normal stale refusal.
		connection.db_set({"realm_id": realm_id, "connected_on": now_datetime()})
	# This is a short request, so the row copy of the state is written here (see token_store.py).
	# The call counter fields are virtual on the connection and have no column, so they stay out.
	mirror = {
		field: value
		for field, value in connection.mirror_values().items()
		if not connection.meta.get_field(field).is_virtual
	}
	# The row keeps a dummy value; the tokens are in the token store (see token_store.py).
	mirror.update({"access_token": DUMMY, "refresh_token": DUMMY})
	connection.db_set(mirror, update_modified=False)
	return True


def realm_refusal(connection, realm_id: str | None) -> str | None:
	"""The reason to refuse the realm of a callback, or None."""
	if not realm_id:
		return None
	if connection.realm_id and realm_id != connection.realm_id and has_realm_setup(connection):
		# The profile, readiness, company, and tax maps describe the old realm.
		return _(
			"You picked another QuickBooks company. Sign in to {0}, or set up the other company."
		).format(connection.qbo_company_name or connection.realm_id)
	other = frappe.db.get_value(
		"QuickBooks Connection",
		{"environment": connection.environment, "realm_id": realm_id, "name": ("!=", connection.name)},
	)
	if other:
		return _(
			"The QuickBooks company {0} is linked to the connection {1} already, so disconnect it there first."
		).format(realm_id, other)
	return None


def has_realm_setup(connection) -> bool:
	"""True when the wizard stored data of the current realm: the profile or a linked company."""
	return bool(connection.qbo_company_name or connection.home_currency or connection.company)
