"""The health of the sync of a connection (14 Dec 2026): when to check QuickBooks, and when to stop.

The app learns about QuickBooks changes from webhooks first. The poll is a safety net:
- With working webhooks it runs every SAFETY_NET_MINUTES.
- With no webhooks (no verifier token), or with webhooks that miss changes, it runs at the
  interval of the connection (15 minutes).
- After a failed poll the wait doubles, up to MAX_BACKOFF_MINUTES.
- A connection whose sign-in QuickBooks refused runs nothing until a new sign-in.
"""

import frappe
from frappe import _
from frappe.utils import cint

SAFETY_NET_MINUTES = 360
MAX_BACKOFF_MINUTES = 360
# The doubling stops after this many failed polls in a row.
MAX_BACKOFF_STEPS = 5
STOPPED_STATUSES = ("Reconnect Needed", "Disconnected")


def sign_in_status(connection_name: str) -> str | None:
	"""The live status of the sign-in, from the state row."""
	return frappe.db.get_value("QuickBooks Connection State", connection_name, "status")


def sign_in_stopped(connection_name: str) -> str | None:
	"""The reason that nothing runs for the connection now, or None. A refused sign-in does not get
	better by itself, so the app stops its jobs until the user signs in again."""
	if sign_in_status(connection_name) in STOPPED_STATUSES:
		return _("QuickBooks refused the sign-in, so connect to QuickBooks again.")
	return None


# ------------------------------------------------------------ failed polls


def failures_key(connection_name: str) -> str:
	return f"qbo_poll_failures:{connection_name}"


def poll_failures(connection_name: str) -> int:
	return cint(frappe.cache.get_value(failures_key(connection_name)))


def poll_failed(connection_name: str) -> None:
	frappe.cache.set_value(failures_key(connection_name), poll_failures(connection_name) + 1)


def poll_worked(connection_name: str) -> None:
	frappe.cache.delete_value(failures_key(connection_name))


def backoff(minutes: int, failures: int) -> int:
	"""The wait after `failures` failed polls in a row: doubled for each, up to a limit."""
	if not failures:
		return minutes
	return min(max(minutes, MAX_BACKOFF_MINUTES), minutes * 2 ** min(failures, MAX_BACKOFF_STEPS))


# ------------------------------------------------------------ webhooks


def late_key(connection_name: str) -> str:
	return f"qbo_webhooks_late:{connection_name}"


def expects_webhooks(connection) -> bool:
	"""A connection with the verifier token gets webhooks: the sync speed is Instantly."""
	return connection.get("sync_speed") == "Instantly"


def webhooks_late(connection_name: str) -> bool:
	return bool(cint(frappe.db.get_default(late_key(connection_name))))


def webhooks_work(connection) -> bool:
	return expects_webhooks(connection) and not webhooks_late(connection.name)


def judge_webhooks(connection, changes: dict, since) -> None:
	"""Self-healing: a poll that finds a change that no webhook announced shows that the webhooks of
	the connection miss changes. Then the poll runs at the interval of the connection, and the
	Activity page says so. A poll whose changes were all announced ends that state."""
	if not expects_webhooks(connection):
		return
	found = {
		(entity.lower(), str(record.get("Id")))
		for entity, records in changes.items()
		for record in records or []
		if record.get("Id")
	}
	if not found:
		return
	announced = {
		((row.entity or "").lower(), str(row.qbo_id))
		for row in frappe.get_all(
			"QuickBooks Webhook Event",
			filters={"connection": connection.name, "event_time": (">=", since)},
			fields=["entity", "qbo_id"],
		)
	}
	late = bool(found - announced)
	if late != webhooks_late(connection.name):
		frappe.db.set_default(late_key(connection.name), 1 if late else 0)
