"""The connection test and the disconnect action of a connection."""

import frappe
from frappe import _
from frappe.utils.synchronization import filelock

from quickbooks_integration.api.client import QuickBooksAuthError, QuickBooksClient
from quickbooks_integration.api.errors import KIND_AUTH, QuickBooksAPIError, action_message
from quickbooks_integration.api.token_store import TokenStore
from quickbooks_integration.api.transport import TransportError
from quickbooks_integration.auth.base import get_provider
from quickbooks_integration.auth.own_app import OwnAppProvider

KIND_NOT_CONNECTED = "not connected"
KIND_WRONG_KEYS = "wrong keys"
KIND_NO_NETWORK = "no network"
KIND_TOKEN_REFUSED = "token refused"


def run_connection_test(connection, client_id: str | None = None, client_secret: str | None = None) -> dict:
	"""Refresh the token with the given keys and read the company. Return a result for the form.

	The result kinds: ok, not connected, wrong keys, no network, error. The form values are
	not saved. The rotated refresh token is stored, because Intuit would otherwise lose it.
	"""
	if not TokenStore(connection.name).read().get("refresh_token"):
		return _result(
			False,
			KIND_NOT_CONNECTED,
			_("The connection has no token yet, so use Connect to QuickBooks first."),
		)
	# Strip once: the same values decide form_keys and go to Intuit.
	client_id = (client_id or "").strip() or None
	client_secret = (client_secret or "").strip() or None
	provider = OwnAppProvider(client_id=client_id, client_secret=client_secret)
	# Keys typed into the form must not mark a healthy connection. A test of the stored keys
	# that finds a refused grant marks it, so the wizard does not show a dead connection as done.
	# The wizard sends the stored client ID back, so only a changed value counts as form keys.
	form_keys = bool(client_secret) or bool(client_id and client_id != connection.client_id)
	client = QuickBooksClient(connection, provider=provider, mark_auth_failure=not form_keys)
	try:
		client.refresh_now()
		info = client.get("CompanyInfo", connection.realm_id).get("CompanyInfo") or {}
	except QuickBooksAuthError as e:
		frappe.log_error(title="QuickBooks connection test refused", message=str(e))
		# marked: the refusal changed the stored status, so the page reads the state again.
		return {**refused_result(e), "marked": not form_keys}
	except TransportError as e:
		frappe.log_error(title="QuickBooks connection test failed", message=str(e))
		return _result(False, KIND_NO_NETWORK, _("QuickBooks is not reachable, so check the network."))
	except QuickBooksAPIError as e:
		kind = KIND_WRONG_KEYS if e.info.kind == KIND_AUTH else "error"
		return _result(False, kind, action_message(e))
	return _result(
		True,
		"ok",
		_("Connected to {0}.").format(info.get("CompanyName") or connection.realm_id),
		company_name=info.get("CompanyName"),
		country=info.get("Country"),
	)


def revoke_connection(connection) -> dict:
	"""Revoke at Intuit when a token exists, then clear the stored tokens."""
	# None: no grant to revoke. False: Intuit did not confirm the revoke.
	revoked = None
	# The refresh lock of the client: a refresh that runs now would store tokens after the clear.
	with filelock(f"qbo_refresh_{connection.name}", timeout=120):
		# The committed token, not the request snapshot: a worker may have rotated it since.
		token = TokenStore(connection.name).read().get("refresh_token")
		if token:
			try:
				get_provider(connection).revoke(connection, token)
				revoked = True
			except (QuickBooksAPIError, TransportError) as e:
				revoked = False
				frappe.log_error(title="QuickBooks revoke failed", message=str(e))
		connection.clear_tokens()
	connection.db_set(
		{"status": connection.status, "access_token": None, "refresh_token": None}, update_modified=False
	)
	return {"revoked": revoked, "status": connection.status}


def refused_result(error: QuickBooksAuthError) -> dict:
	"""invalid_client means wrong keys. Any other refusal means the stored grant is gone."""
	cause = error.__cause__
	code = cause.info.code if isinstance(cause, QuickBooksAPIError) else None
	if code == "invalid_client":
		return _result(
			False, KIND_WRONG_KEYS, _("QuickBooks refused the keys, so check the client ID and secret.")
		)
	return _result(
		False,
		KIND_TOKEN_REFUSED,
		_("QuickBooks refused the stored sign-in, so connect to QuickBooks again."),
	)


def _result(ok: bool, kind: str, message: str, **extra) -> dict:
	return {"ok": ok, "kind": kind, "message": message, **extra}
