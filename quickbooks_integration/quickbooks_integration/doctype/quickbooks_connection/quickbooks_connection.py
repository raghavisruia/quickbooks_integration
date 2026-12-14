from datetime import timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime
from frappe.utils.password import get_decrypted_password

from quickbooks_integration.api.constants import OAUTH_CALLBACK_PATH, TOKEN_REFRESH_MARGIN_SECONDS, WEBHOOK_PATH
from quickbooks_integration.api.token_store import (
	DUMMY,
	STATUS_CONNECTED,
	STATUS_DISCONNECTED,
	STATUS_NOT_CONNECTED,
	STATUS_RECONNECT_NEEDED,
	TOKEN_FIELDS,
	TokenStore,
)
from quickbooks_integration.setup.connection_rules import (
	check_dates_fixed,
	check_mapping_links,
	check_region_module,
	check_step_fields,
	keep_sync_state,
)

# The defaults of a new connection (until 14 Dec 2026 in the single QuickBooks Settings).
DEFAULT_CALL_BUDGET = 400000
DEFAULT_LOG_RETENTION_DAYS = 30

SECRET_FIELDS = ("client_secret", "access_token", "refresh_token", "webhook_verifier_token")
SYNC_MODES = ("One-way Sync", "Two-way Sync")
# The state values that the connection row mirrors for the list view and the form. The call counter
# changes with each call, so its two fields are virtual on the connection: the form shows them from
# the state row, and a save never stores them, so no counter change lands in the timeline.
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
		from quickbooks_integration.integrations import taxjar

		# The Tax tab holds the TaxJar rules, so it shows only where TaxJar is installed (SPEC 7.2).
		self.set_onload("taxjar_installed", taxjar.installed())

	def validate(self):
		# An empty Data value must be NULL, so the unique index ignores it.
		self.realm_id = self.realm_id or None
		self.company = self.company or None
		self.redirect_uri = get_redirect_uri()
		self.keep_mirrored_state()
		self.set_budget_default()
		# Only api/side_db.py writes the token rows. A document save never touches them.
		self.flags.ignore_save_passwords = list(TOKEN_FIELDS)
		self.set_opening_date()
		# Before the mode check, so the two-way date of a new Two-way Sync stays.
		keep_sync_state(self)
		self.validate_mode_change()
		check_step_fields(self)
		check_dates_fixed(self)
		check_region_module(self)
		check_mapping_links(self)

	def on_trash(self):
		# A delete is a short request, so the state row goes in the same transaction as the
		# connection row. hooks.py ignores the links from the state row and the API log.
		frappe.db.delete("QuickBooks Connection State", {"connection": self.name})

	def keep_mirrored_state(self):
		"""The state copies on the row come from the committed token state, never from the browser.

		A new row starts Not Connected, so the form title never shows an empty status.
		"""
		if self.is_new():
			self.update(dict.fromkeys(MIRRORED_FIELDS))
		else:
			self.update(self.mirror_values())
		self.status = self.status or STATUS_NOT_CONNECTED

	def set_budget_default(self):
		"""The call budget and the log retention of this connection: each at least 1."""
		if cint(self.monthly_call_budget) < 1:
			self.monthly_call_budget = DEFAULT_CALL_BUDGET
		if cint(self.log_retention_days) < 1:
			self.log_retention_days = DEFAULT_LOG_RETENTION_DAYS

	def set_opening_date(self):
		"""D5: the opening date is the day before the history start date, or the cutover date."""
		if self.history_start_date and self.cutover_date:
			if getdate(self.history_start_date) > getdate(self.cutover_date):
				frappe.throw(
					_(
						"The history start date is after the cutover date, so move it to the cutover date or before."
					),
					title=_("Invalid History Start Date"),
				)
		if self.history_start_date:
			self.opening_date = add_days(getdate(self.history_start_date), -1)
		else:
			self.opening_date = self.cutover_date

	def validate_mode_change(self):
		"""D2: sync cannot start before the migration is complete and reconciled."""
		if self.mode in SYNC_MODES and not (cint(self.migration_complete) and cint(self.reconciled)):
			frappe.throw(
				_(
					"The migration is not complete and reconciled, so the mode cannot change to {0} yet."
				).format(_(self.mode)),
				title=_("Sync Not Available"),
			)
		# D23: only documents made after this time go to QBO. A change away and back starts again.
		if self.mode == "Two-way Sync" and (self.is_new() or self.has_value_changed("mode")):
			self.two_way_enabled_on = now_datetime()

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

	def stored(self):
		"""The saved row. A doc method gets the browser's copy, which can hold unsaved edits."""
		return frappe.get_doc(self.doctype, self.name)

	@frappe.whitelist(methods=["GET", "POST"])
	def get_secret_hints(self) -> dict:
		"""Return the last four characters of each stored secret for the form.

		Only a user who can change the secrets sees their hints; a reader gets none. POST is allowed
		because frm.call sends a doc method as POST. The method writes nothing.
		"""
		self.check_permission("read")
		if not self.has_permission("write"):
			return {}
		hints = {}
		for fieldname in ("client_secret", "webhook_verifier_token"):
			value = self.get_secret(fieldname)
			hints[fieldname] = ("****" + value[-4:]) if value else None
		hints["has_refresh_token"] = bool(self.get_secret("refresh_token"))
		return hints

	@frappe.whitelist(methods=["POST"])
	def test_connection(self, client_id: str | None = None, client_secret: str | None = None) -> dict:
		"""Check the keys and the token against QuickBooks. Nothing on the form is saved."""
		self.check_permission("write")
		from quickbooks_integration.setup.connection_test import run_connection_test

		return run_connection_test(self.stored(), client_id, client_secret)

	@frappe.whitelist(methods=["POST"])
	def sync_now(self) -> dict:
		"""Queue a poll now (SPEC 8). A connection that does not poll gives the reason."""
		from quickbooks_integration.engine.poll import not_polling, queue_poll

		self.check_permission("write")
		reason = not_polling(self)
		if reason:
			return {"reason": reason}
		queue_poll(self.name)
		return {"queued": True}

	@frappe.whitelist(methods=["POST"])
	def set_paused(self, paused: int) -> dict:
		"""Pause or resume the jobs of this connection."""
		self.check_permission("write")
		stored = self.stored()
		stored.db_set("paused", 1 if cint(paused) else 0)
		return {"paused": cint(stored.paused)}

	@frappe.whitelist(methods=["POST"])
	def disconnect(self) -> dict:
		"""Revoke the token at Intuit and remove the stored tokens."""
		self.check_permission("write")
		from quickbooks_integration.setup.connection_test import revoke_connection

		return revoke_connection(self.stored())

	@frappe.whitelist(methods=["POST"])
	def get_connect_url(self, new_tab: bool = False) -> str:
		"""Start the OAuth flow. Return the Intuit authorize URL for this connection. With
		`new_tab`, Intuit opens in a new tab."""
		self.check_permission("write")
		from quickbooks_integration.api.oauth import start_connect

		return start_connect(self.stored(), new_tab=new_tab)


def get_redirect_uri() -> str:
	return frappe.utils.get_url(OAUTH_CALLBACK_PATH)


def get_webhook_url() -> str:
	return frappe.utils.get_url(WEBHOOK_PATH)


def on_doctype_update():
	frappe.db.add_unique(
		"QuickBooks Connection", ["environment", "realm_id"], constraint_name="unique_realm_environment"
	)


__all__ = ["STATUS_CONNECTED", "STATUS_DISCONNECTED", "STATUS_NOT_CONNECTED", "STATUS_RECONNECT_NEEDED"]
