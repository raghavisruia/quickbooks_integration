from datetime import timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime, now_datetime
from frappe.utils.password import get_decrypted_password

from quickbooks_migrate_sync.api.constants import OAUTH_CALLBACK_PATH, TOKEN_REFRESH_MARGIN_SECONDS
from quickbooks_migrate_sync.api.token_store import (
	DUMMY,
	STATUS_CONNECTED,
	STATUS_DISCONNECTED,
	STATUS_NOT_CONNECTED,
	STATUS_RECONNECT_NEEDED,
	TOKEN_FIELDS,
	TokenStore,
)

SECRET_FIELDS = ("client_secret", "access_token", "refresh_token", "webhook_verifier_token")
# The state values that the connection row mirrors for the list view and the form.
MIRRORED_FIELDS = (
	"status",
	"last_error",
	"access_token_expires_at",
	"refresh_token_expires_at",
	"calls_month",
	"calls_used_this_month",
)


class QuickBooksConnection(Document):
	def onload(self):
		# The form shows the committed state, not the copy on the row.
		self.update(self.mirror_values())

	def validate(self):
		# An empty Data value must be NULL, so the unique index ignores it.
		self.realm_id = self.realm_id or None
		self.company = self.company or None
		self.redirect_uri = get_redirect_uri()
		self.set_budget_default()
		self.keep_stored_tokens()

	def on_trash(self):
		# A delete is a short request, so the state row goes in the same transaction as the
		# connection row. hooks.py ignores the links from the state row and the API log.
		frappe.db.delete("QuickBooks Connection State", {"connection": self.name})

	def set_budget_default(self):
		if cint(self.monthly_call_budget) > 0:
			return
		from quickbooks_migrate_sync.quickbooks_migrate_sync.doctype.quickbooks_settings.quickbooks_settings import (
			get_settings,
		)

		self.monthly_call_budget = cint(get_settings().default_call_budget) or 400000

	def keep_stored_tokens(self):
		"""A save with an empty Password field deletes the stored value. Keep a dummy instead."""
		if self.is_new():
			return
		for fieldname in TOKEN_FIELDS:
			if not self.get(fieldname) and self.get_secret(fieldname):
				self.set(fieldname, DUMMY)

	# ------------------------------------------------------------ secrets and state

	def get_secret(self, fieldname: str) -> str | None:
		"""Decrypt one Password field. The value never goes to the client."""
		if fieldname not in SECRET_FIELDS:
			frappe.throw(
				_("{0} is not a secret field, so it cannot be read here.").format(fieldname),
				title=_("Not A Secret"),
			)
		if self.is_new():
			return self.get(fieldname)
		return get_decrypted_password(self.doctype, self.name, fieldname, raise_exception=False)

	def token_store(self) -> TokenStore:
		return TokenStore(self.name)

	def store_tokens(
		self, access_token: str, refresh_token: str, expires_in: int, refresh_expires_in: int
	) -> None:
		"""Save a token set through the token store. The document keeps only dummy values."""
		self.update(self.token_store().write(access_token, refresh_token, expires_in, refresh_expires_in))
		self.update(dict.fromkeys(TOKEN_FIELDS, DUMMY))

	def clear_tokens(self) -> None:
		self.update(self.token_store().clear())
		self.update(dict.fromkeys(TOKEN_FIELDS))

	def mirror_values(self) -> dict:
		"""The committed state values that the row keeps a copy of."""
		state = self.token_store().read()
		return {field: state.get(field) for field in MIRRORED_FIELDS if field in state}

	def access_token_is_valid(self, now=None) -> bool:
		expires_at = get_datetime(self.access_token_expires_at) if self.access_token_expires_at else None
		if not expires_at:
			return False
		now = now or now_datetime()
		return now + timedelta(seconds=TOKEN_REFRESH_MARGIN_SECONDS) < expires_at

	def reload_token_state(self) -> dict:
		"""Re-read the committed token state that another worker may have written under the lock."""
		state = self.token_store().read()
		self.update({k: v for k, v in state.items() if k not in TOKEN_FIELDS})
		return state

	def mark_reconnect_needed(self, reason: str) -> None:
		"""Stop the jobs of this connection. The write commits alone, so a failed job keeps it."""
		self.update(self.token_store().set_status(STATUS_RECONNECT_NEEDED, reason))

	def set_last_error(self, reason: str | None) -> None:
		self.token_store().set_last_error(reason)
		self.last_error = reason

	def can_run_jobs(self) -> bool:
		"""Jobs run only for a connected connection that is not paused. The status comes from the state."""
		status = self.token_store().read().get("status") or self.status
		return status == STATUS_CONNECTED and not cint(self.paused)

	# ------------------------------------------------------------ whitelisted

	@frappe.whitelist(methods=["GET", "POST"])
	def get_secret_hints(self) -> dict:
		"""Return the last four characters of each stored secret for the form.

		POST is allowed because frm.call sends a doc method as POST. The method writes nothing.
		"""
		self.check_permission("read")
		hints = {}
		for fieldname in ("client_secret", "webhook_verifier_token"):
			value = self.get_secret(fieldname)
			hints[fieldname] = ("****" + value[-4:]) if value else None
		hints["has_refresh_token"] = bool(self.get_secret("refresh_token"))
		return hints

	@frappe.whitelist(methods=["POST"])
	def get_connect_url(self) -> str:
		"""Start the OAuth flow. Return the Intuit authorize URL for this connection."""
		self.check_permission("write")
		from quickbooks_migrate_sync.api.oauth import start_connect

		return start_connect(self)


def get_redirect_uri() -> str:
	return frappe.utils.get_url(OAUTH_CALLBACK_PATH)


def on_doctype_update():
	frappe.db.add_unique(
		"QuickBooks Connection", ["environment", "realm_id"], constraint_name="unique_realm_environment"
	)


__all__ = ["STATUS_CONNECTED", "STATUS_DISCONNECTED", "STATUS_NOT_CONNECTED", "STATUS_RECONNECT_NEEDED"]
