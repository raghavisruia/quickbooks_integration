"""Own-app provider: the customer's Intuit client keys live on the connection."""

import base64
import json
import time
from urllib.parse import urlencode

from frappe import _

from quickbooks_migrate_sync.api import log
from quickbooks_migrate_sync.api.constants import (
	AUTHORIZE_URL,
	REVOKE_URL,
	SCOPE,
	TOKEN_REQUEST_TIMEOUT_SECONDS,
	TOKEN_URL,
)
from quickbooks_migrate_sync.api.errors import QuickBooksAPIError, parse_json_body
from quickbooks_migrate_sync.api.transport import Request, TransportError, get_transport
from quickbooks_migrate_sync.auth.base import AuthProvider, TokenSet


class OwnAppProvider(AuthProvider):
	def __init__(self, client_id: str | None = None, client_secret: str | None = None):
		# Overrides let the connection test use keys from the form before they are saved.
		self.client_id = client_id
		self.client_secret = client_secret

	def keys(self, connection) -> tuple[str, str]:
		return (
			self.client_id or connection.client_id or "",
			self.client_secret or connection.get_secret("client_secret") or "",
		)

	def authorize_url(self, connection, state: str) -> str:
		query = {
			"client_id": self.keys(connection)[0],
			"response_type": "code",
			"scope": SCOPE,
			"redirect_uri": connection.redirect_uri,
			"state": state,
		}
		return f"{AUTHORIZE_URL}?{urlencode(query)}"

	def exchange_code(self, connection, code: str) -> TokenSet:
		body = {"grant_type": "authorization_code", "code": code, "redirect_uri": connection.redirect_uri}
		return self._token_call(connection, TOKEN_URL, body, "oauth.exchange")

	def refresh(self, connection, refresh_token: str | None = None) -> TokenSet:
		refresh_token = refresh_token or connection.get_secret("refresh_token")
		body = {"grant_type": "refresh_token", "refresh_token": refresh_token}
		return self._token_call(connection, TOKEN_URL, body, "oauth.refresh", extra_secrets=[refresh_token])

	def revoke(self, connection, token: str | None = None) -> None:
		token = token or connection.get_secret("refresh_token") or connection.get_secret("access_token")
		if not token:
			return
		self._send(
			connection, REVOKE_URL, {"token": token}, "oauth.revoke", extra_secrets=[token], as_json=True
		)

	def _token_call(self, connection, url: str, body: dict, entity: str, extra_secrets=None) -> TokenSet:
		response = self._send(connection, url, body, entity, extra_secrets)
		data = parse_json_body(response, f"POST {url}")
		if not data.get("access_token"):
			raise QuickBooksAPIError(response, f"POST {url}")
		return TokenSet(
			access_token=data["access_token"],
			refresh_token=data.get("refresh_token") or body.get("refresh_token"),
			expires_in=int(data.get("expires_in") or 3600),
			refresh_expires_in=int(data.get("x_refresh_token_expires_in") or 0),
		)

	def _send(self, connection, url: str, body: dict, entity: str, extra_secrets=None, as_json: bool = False):
		# The token endpoint takes a form body. The revoke endpoint takes a JSON body.
		client_id, client_secret = self.keys(connection)
		credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
		headers = {
			"Authorization": f"Basic {credentials}",
			"Accept": "application/json",
			"Content-Type": "application/json" if as_json else "application/x-www-form-urlencoded",
		}
		request = Request(
			"POST",
			url,
			headers=headers,
			body=json.dumps(body) if as_json else urlencode(body),
			timeout=TOKEN_REQUEST_TIMEOUT_SECONDS,
		)
		secrets = [client_secret, credentials, *(extra_secrets or [])]
		entry = log.LogEntry(connection.name, "POST", url, entity=entity, secrets=secrets)
		entry.request = log.describe_request(
			"POST", url, None, headers, "grant_type=" + str(body.get("grant_type") or "revoke")
		)
		started = time.monotonic()
		try:
			response = get_transport().send(request)
		except TransportError as e:
			entry.error = str(e)
			entry.duration_ms = int((time.monotonic() - started) * 1000)
			log.log_call(entry)
			raise
		entry.duration_ms = int((time.monotonic() - started) * 1000)
		entry.http_status = response.status
		entry.intuit_tid = response.header("intuit_tid")
		entry.response = response.text
		if response.ok:
			entry.secrets.extend(_tokens_in(response))
		else:
			entry.error = _("Token call failed with HTTP {0}.").format(response.status)
		log.log_call(entry)
		if not response.ok:
			raise QuickBooksAPIError(response, f"POST {url}")
		return response


def _tokens_in(response) -> list[str]:
	try:
		data = response.json() or {}
	except ValueError:
		return []
	return [value for key, value in data.items() if key.endswith("token") and isinstance(value, str)]
