"""The auth provider interface (decision D36).

A provider gets and refreshes tokens for one connection. The sync engine only
calls these methods, so a central OAuth service can replace the own-app provider later.
"""

from dataclasses import dataclass


@dataclass
class TokenSet:
	access_token: str
	refresh_token: str
	expires_in: int
	refresh_expires_in: int
	realm_id: str | None = None


class AuthProvider:
	def authorize_url(self, connection, state: str) -> str:
		raise NotImplementedError

	def exchange_code(self, connection, code: str) -> TokenSet:
		raise NotImplementedError

	def refresh(self, connection, refresh_token: str | None = None) -> TokenSet:
		raise NotImplementedError

	def revoke(self, connection, token: str | None = None) -> None:
		"""Revoke the grant at Intuit. `token` is the committed refresh token, when the caller has it."""
		raise NotImplementedError


def get_provider(connection) -> AuthProvider:
	from quickbooks_migrate_sync.auth.own_app import OwnAppProvider

	providers = {"Own App": OwnAppProvider}
	return providers.get(connection.auth_provider or "Own App", OwnAppProvider)()
