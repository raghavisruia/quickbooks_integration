"""Scheduled jobs. Each function is one line in hooks.py."""

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from quickbooks_migrate_sync.api.log import cleanup_old_logs


def daily_log_cleanup():
	cleanup_old_logs()


def daily_token_refresh() -> None:
	"""SPEC section 9: a refresh token expires after 100 days with no use. Each connected connection
	with no refresh in the last day gets one, in its own short job (phase 10)."""
	from quickbooks_migrate_sync.api.token_store import TokenStore

	day_ago = add_to_date(now_datetime(), days=-1)
	for name in frappe.get_all("QuickBooks Connection", filters={"realm_id": ("is", "set")}, pluck="name"):
		state = TokenStore(name).read()
		expires = state.get("access_token_expires_at")
		if state.get("status") != "Connected" or (expires and get_datetime(expires) > day_ago):
			continue
		frappe.enqueue(
			"quickbooks_migrate_sync.tasks.refresh_connection",
			queue="short",
			job_id=f"qbo-token-refresh::{name}",
			deduplicate=True,
			enqueue_after_commit=True,
			connection_name=name,
		)


def refresh_connection(connection_name: str) -> None:
	"""Job: one refresh. A refusal marks the connection "Reconnect Needed" (api/client.py)."""
	from quickbooks_migrate_sync.api.client import QuickBooksAuthError, QuickBooksClient
	from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
	from quickbooks_migrate_sync.api.transport import TransportError

	try:
		QuickBooksClient(connection_name).refresh_now()
	except QuickBooksAuthError, QuickBooksAPIError, TransportError:
		frappe.log_error(title=f"QuickBooks token refresh of {connection_name} failed")
