"""The QuickBooks Online client. One instance serves one connection."""

import hashlib
import json
import time

import frappe
from frappe import _
from frappe.utils.synchronization import filelock

from quickbooks_integration.api import budget, log
from quickbooks_integration.api.constants import BASE_URLS, MAX_REQUEST_ID_LENGTH, MINOR_VERSION
from quickbooks_integration.api.errors import (
	KIND_AUTH,
	QuickBooksAPIError,
	QuickBooksReportBasisError,
	parse_json_body,
)
from quickbooks_integration.api.throttle import Throttle
from quickbooks_integration.api.transport import Request, TransportError, get_transport
from quickbooks_integration.auth.base import get_provider

ACCOUNTING_METHOD = "Accrual"
# These reports have no cash or accrual basis, so QBO sends no ReportBasis for them (SPEC 5.7).
REPORTS_WITHOUT_BASIS = frozenset(
	{"InventoryValuationSummary", "InventoryValuationDetail", "AgedReceivableDetail", "AgedPayableDetail"}
)


def check_report_basis(report_name: str, body: dict) -> None:
	"""Raise QuickBooksReportBasisError when the report is not on the accrual basis."""
	basis = (body.get("Header") or {}).get("ReportBasis")
	if basis is None and report_name in REPORTS_WITHOUT_BASIS:
		return
	if basis != ACCOUNTING_METHOD:
		raise QuickBooksReportBasisError(
			_(
				"The QuickBooks report {0} came back on the basis {1}, not {2}, so the app cannot use it."
			).format(report_name, basis or _("(none)"), ACCOUNTING_METHOD)
		)


class QuickBooksAuthError(Exception):
	"""The refresh token is no longer valid. The connection needs a new consent."""


class QuickBooksClient:
	def __init__(
		self, connection, throttle: Throttle | None = None, provider=None, mark_auth_failure: bool = True
	):
		if isinstance(connection, str):
			connection = frappe.get_doc("QuickBooks Connection", connection)
		self.connection = connection
		self.provider = provider or get_provider(connection)
		# A connection test with keys from the form must not mark a healthy connection.
		self.mark_auth_failure = mark_auth_failure
		self.throttle = throttle or Throttle(connection.realm_id)
		self.base_url = BASE_URLS[connection.environment or "Sandbox"]
		# The token in use. It never comes from the job's own transaction snapshot after a refresh.
		self._access_token: str | None = None

	# ------------------------------------------------------------ public calls

	def get(self, entity: str, qbo_id: str, reference=None) -> dict:
		return self.request(
			"GET", f"{entity.lower()}/{qbo_id}", metered=True, entity=entity, reference=reference
		)

	def query(self, statement: str) -> dict:
		return self.request("GET", "query", params={"query": statement}, metered=True, entity="query")

	def cdc(self, entities: list[str], changed_since: str) -> dict:
		"""Change data capture: the records of these entities changed since a time (SPEC 5.3)."""
		params = {"entities": ",".join(entities), "changedSince": changed_since}
		return self.request("GET", "cdc", params=params, metered=True, entity="cdc")

	def report(self, report_name: str, params: dict | None = None) -> dict:
		"""Read a report on the accrual basis (SPEC 5.7). Any other basis raises an error."""
		params = {**(params or {}), "accounting_method": ACCOUNTING_METHOD}
		body = self.request("GET", f"reports/{report_name}", params=params, metered=True, entity=report_name)
		check_report_basis(report_name, body)
		return body

	def write(
		self, entity: str, payload: dict, request_id: str | None = None, reference=None, params=None
	) -> dict:
		"""Create or update. QBO uses POST for both. The request id makes a replay safe.

		Pass a request id from the record map row. The default id is a hash of the payload,
		so two equal payloads with no id would get one QBO record.
		"""
		return self.request(
			"POST",
			entity.lower(),
			params=params,
			payload=payload,
			entity=entity,
			request_id=request_id,
			reference=reference,
		)

	# ------------------------------------------------------------ core

	def request(
		self,
		method: str,
		path: str,
		params: dict | None = None,
		payload: dict | None = None,
		metered: bool = False,
		entity: str | None = None,
		request_id: str | None = None,
		reference=None,
		raw_body: bytes | None = None,
		content_type: str | None = None,
		idempotent: bool = True,
	) -> dict:
		"""`raw_body` and `content_type`: a multipart upload (api/attachments.py), with a request id."""
		url = f"{self.base_url}/v3/company/{self.connection.realm_id}/{path}"
		params = {**(params or {}), "minorversion": MINOR_VERSION}
		body = raw_body if raw_body is not None else json.dumps(payload) if payload is not None else None
		is_write = method.upper() != "GET"
		if is_write and idempotent:
			params["requestid"] = request_id or make_request_id(self.connection.name, method, path, body)
		# A batch read is a POST, not a write: a fixed request id would let QBO answer a second run
		# with the first, old answer (phase 10 review round 1), so it sends none.
		refreshed = waited = False
		token = self.ensure_access_token()
		while True:
			response = self._send_once(
				method,
				url,
				params,
				body,
				token,
				metered,
				entity,
				params.get("requestid"),
				reference,
				content_type,
			)
			if response.status == 401 and not refreshed:
				refreshed = True
				token = self.ensure_access_token(used_token=token)
				continue
			if response.status == 429 and not waited:
				waited = True
				self.throttle.wait_after_throttled(response.header("Retry-After"))
				continue
			if metered and response.status != 429:
				budget.record_metered_call(self.connection.name)
			if not response.ok:
				raise QuickBooksAPIError(response, f"{method} {path}")
			return parse_json_body(response, f"{method} {path}")

	def _send_once(
		self, method, url, params, body, token, metered, entity, request_id, reference, content_type=None
	):
		headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
		if body is not None:
			headers["Content-Type"] = content_type or "application/json"
		entry = log.LogEntry(
			self.connection.name,
			method,
			url,
			entity=entity,
			metered=metered,
			request_id=request_id,
			secrets=[token],
			reference_doctype=getattr(reference, "doctype", None),
			reference_name=getattr(reference, "name", None),
		)
		# The bytes of an upload are not text: the log keeps their size only.
		logged = body if not isinstance(body, bytes) else f"<{len(body)} bytes>"
		entry.request = log.describe_request(method, url, params, headers, logged)
		self.throttle.wait_for_slot()
		started = time.monotonic()
		try:
			response = get_transport().send(Request(method, url, headers=headers, params=params, body=body))
		except TransportError as e:
			entry.duration_ms = int((time.monotonic() - started) * 1000)
			entry.error = str(e)
			log.log_call(entry)
			raise
		entry.duration_ms = int((time.monotonic() - started) * 1000)
		entry.http_status = response.status
		entry.intuit_tid = response.header("intuit_tid")
		entry.response = response.text
		if not response.ok:
			entry.error = _("HTTP {0} from QuickBooks.").format(response.status)
		log.log_call(entry)
		return response

	# ------------------------------------------------------------ tokens

	def ensure_access_token(self, used_token: str | None = None) -> str:
		"""Return a valid access token. Refresh under a lock for the realm when needed.

		Two workers that both see an expired token make one refresh call: the second
		one reads the committed token state after it gets the lock and finds a fresh token.
		"""
		connection = self.connection
		if used_token is None and self._access_token and connection.access_token_is_valid():
			return self._access_token
		with filelock(f"qbo_refresh_{connection.name}", timeout=120):
			committed = connection.reload_token_state()
			current = committed.get("access_token")
			if (
				current
				and connection.access_token_is_valid()
				and (used_token is None or current != used_token)
			):
				self._access_token = current
				return current
			self._refresh(committed.get("refresh_token"))
		return self._access_token

	def refresh_now(self) -> str:
		"""Refresh under the lock whatever the expiry says. The connection test uses it."""
		connection = self.connection
		with filelock(f"qbo_refresh_{connection.name}", timeout=120):
			committed = connection.reload_token_state()
			self._refresh(committed.get("refresh_token"))
		return self._access_token

	def _refresh(self, refresh_token: str | None) -> None:
		connection = self.connection
		if not refresh_token:
			message = _("The connection has no stored sign-in, so connect to QuickBooks again.")
			if self.mark_auth_failure:
				connection.mark_reconnect_needed(message)
			raise QuickBooksAuthError(message)
		try:
			tokens = self.provider.refresh(connection, refresh_token)
		except QuickBooksAPIError as e:
			if e.info.kind == KIND_AUTH:
				if self.mark_auth_failure:
					connection.mark_reconnect_needed(e.info.message)
				raise QuickBooksAuthError(e.info.message) from e
			raise
		connection.store_tokens(
			tokens.access_token, tokens.refresh_token, tokens.expires_in, tokens.refresh_expires_in
		)
		self._access_token = tokens.access_token


def make_request_id(connection_name: str, method: str, path: str, body: str | None) -> str:
	"""A deterministic id, so the same write sent two times creates one QBO record."""
	digest = hashlib.sha256(f"{connection_name}|{method}|{path}|{body or ''}".encode()).hexdigest()
	return digest[:MAX_REQUEST_ID_LENGTH]
