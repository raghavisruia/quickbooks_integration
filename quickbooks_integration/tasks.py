"""Scheduled jobs. Each function is one line in hooks.py."""

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from quickbooks_integration.api.log import cleanup_old_logs


def daily_log_cleanup():
	cleanup_old_logs()


# A refresh token lasts 100 days with no use; a refresh after 30 idle days keeps it well inside.
IDLE_DAYS = 30


def daily_token_refresh() -> None:
	"""SPEC section 9: a refresh token expires after 100 days with no use. Each connected connection
	with no call for IDLE_DAYS gets one refresh, in its own short job (phase 10). A connection that
	syncs refreshes its token with its calls, so it needs none (14 Dec 2026)."""
	from quickbooks_integration.api.token_store import TokenStore

	day_ago = add_to_date(now_datetime(), days=-IDLE_DAYS)
	for name in frappe.get_all("QuickBooks Connection", filters={"realm_id": ("is", "set")}, pluck="name"):
		state = TokenStore(name).read()
		expires = state.get("access_token_expires_at")
		if state.get("status") != "Connected" or (expires and get_datetime(expires) > day_ago):
			continue
		frappe.enqueue(
			"quickbooks_integration.tasks.refresh_connection",
			queue="short",
			job_id=f"qbo-token-refresh::{name}",
			deduplicate=True,
			enqueue_after_commit=True,
			connection_name=name,
		)


def refresh_connection(connection_name: str) -> None:
	"""Job: one refresh. A refusal marks the connection "Reconnect Needed" (api/client.py)."""
	from quickbooks_integration.api.client import QuickBooksAuthError, QuickBooksClient
	from quickbooks_integration.api.errors import QuickBooksAPIError
	from quickbooks_integration.api.transport import TransportError

	try:
		QuickBooksClient(connection_name).refresh_now()
	except QuickBooksAuthError, QuickBooksAPIError, TransportError:
		frappe.log_error(title=f"QuickBooks token refresh of {connection_name} failed")
