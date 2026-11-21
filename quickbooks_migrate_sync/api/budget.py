"""Count the metered QuickBooks calls of a connection for the current month.

The live counter is on the connection state row and each increment commits on the
side connection, so no job holds a lock on it (see side_db.py).
"""

from frappe.utils import cint, nowdate

from quickbooks_migrate_sync.api.token_store import TokenStore


def current_month(date=None) -> str:
	return str(date or nowdate())[:7]


def record_metered_call(connection_name: str) -> None:
	"""Add one to the monthly count. The first call of a new month resets the count."""
	TokenStore(connection_name).add_metered_call(current_month())


def get_budget_state(connection) -> dict:
	"""Return the calls used, the budget, and the ratio for one connection document."""
	state = TokenStore(connection.name).read()
	used = cint(state.get("calls_used_this_month")) if state.get("calls_month") == current_month() else 0
	budget = cint(connection.monthly_call_budget)
	ratio = (used / budget) if budget else 0
	return {"used": used, "budget": budget, "ratio": ratio, "month": current_month()}
