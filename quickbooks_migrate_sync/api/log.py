"""Write one QuickBooks API Log row for each call, with every secret removed."""

import json
import re
from dataclasses import dataclass, field

import frappe
from frappe.deferred_insert import deferred_insert
from frappe.query_builder.functions import Count
from frappe.utils import add_days, cint, nowdate

from quickbooks_migrate_sync.api.constants import SECRET_HEADERS

REDACTED = "[REDACTED]"
MAX_BODY_CHARS = 20000

# Token-like values in a JSON body or a header, whatever the surrounding text is.
SECRET_PATTERNS = [
	re.compile(r"(?i)(bearer|basic)\s+[A-Za-z0-9._~+/=-]+"),
	re.compile(r'(?i)("?(access_token|refresh_token|client_secret|id_token)"?\s*[:=]\s*"?)[^"&\s,}]+'),
	# The signed query of an Intuit document link (an Attachable download or thumbnail, phase 9).
	re.compile(r'(https?://[^\s"?]*intuit\.com[^\s"?]*\?)[^\s"]*'),
]


@dataclass
class LogEntry:
	connection: str | None
	method: str
	endpoint: str
	entity: str | None = None
	http_status: int | None = None
	duration_ms: int = 0
	intuit_tid: str | None = None
	request_id: str | None = None
	metered: bool = False
	request: str | None = None
	response: str | None = None
	error: str | None = None
	reference_doctype: str | None = None
	reference_name: str | None = None
	secrets: list[str] = field(default_factory=list)

	@property
	def ok(self) -> bool:
		return self.http_status is not None and 200 <= self.http_status < 300 and not self.error


def redact(text: str | None, secrets: list[str] | None = None) -> str | None:
	"""Remove tokens, the client secret, and known secret values from a text."""
	if not text:
		return text
	for secret in secrets or []:
		if secret and len(secret) >= 4:
			text = text.replace(secret, REDACTED)
	for pattern in SECRET_PATTERNS:
		text = pattern.sub(
			lambda m: (m.group(1) + REDACTED) if m.lastindex and m.lastindex >= 1 else REDACTED, text
		)
	return text


def redact_headers(headers: dict | None) -> dict:
	clean = {}
	for key, value in (headers or {}).items():
		clean[key] = REDACTED if key.lower() in SECRET_HEADERS else value
	return clean


def log_call(entry: LogEntry) -> None:
	"""Store the entry. Error rows survive a rollback through deferred insert."""
	from quickbooks_migrate_sync.quickbooks_migrate_sync.doctype.quickbooks_settings.quickbooks_settings import (
		get_settings,
	)

	if entry.ok and not cint(get_settings().enable_api_log):
		return
	row = _build_row(entry)
	if entry.ok:
		frappe.get_doc(row).insert(ignore_permissions=True)
	else:
		deferred_insert("QuickBooks API Log", [row])


def _build_row(entry: LogEntry) -> dict:
	return {
		"doctype": "QuickBooks API Log",
		"connection": entry.connection,
		"method": entry.method,
		"endpoint": redact(entry.endpoint, entry.secrets)[:500],
		"entity": entry.entity,
		"http_status": entry.http_status,
		"status": "Success" if entry.ok else "Error",
		"duration_ms": cint(entry.duration_ms),
		"metered": 1 if entry.metered else 0,
		"intuit_tid": entry.intuit_tid,
		"request_id": entry.request_id,
		"reference_doctype": entry.reference_doctype,
		"reference_name": entry.reference_name,
		"request": _clip(redact(entry.request, entry.secrets)),
		"response": _clip(redact(entry.response, entry.secrets)),
		"error": _clip(redact(entry.error, entry.secrets)),
	}


def _clip(text: str | None) -> str | None:
	if text and len(text) > MAX_BODY_CHARS:
		return text[:MAX_BODY_CHARS] + "..."
	return text


def describe_request(
	method: str, url: str, params: dict | None, headers: dict | None, body: str | None
) -> str:
	return json.dumps(
		{
			"method": method,
			"url": url,
			"params": params or {},
			"headers": redact_headers(headers),
			"body": body,
		},
		default=str,
	)


def cleanup_old_logs() -> int:
	"""Daily job. Delete API Log rows older than the retention days. Return the count."""
	from quickbooks_migrate_sync.quickbooks_migrate_sync.doctype.quickbooks_settings.quickbooks_settings import (
		get_settings,
	)

	days = cint(get_settings().log_retention_days) or 30
	cutoff = add_days(nowdate(), -days)
	table = frappe.qb.DocType("QuickBooks API Log")
	# In parts, so one large delete does not lock the table (phase 10 review).
	total = 0
	while True:
		names = frappe.get_all(
			"QuickBooks API Log", filters={"creation": ("<", cutoff)}, pluck="name", limit=5000
		)
		if not names:
			return total
		frappe.qb.from_(table).delete().where(table.name.isin(names)).run()
		total += len(names)
