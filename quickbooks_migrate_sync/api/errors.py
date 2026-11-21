"""Classify an API failure into one kind with one plain message."""

import json
from dataclasses import dataclass

from frappe import _

from quickbooks_migrate_sync.api.transport import Response, TransportError

KIND_AUTH = "auth"
KIND_THROTTLE = "throttle"
KIND_VALIDATION = "validation"
KIND_STALE_TOKEN = "stale token"
KIND_CLOSED_PERIOD = "closed period"
KIND_DUPLICATE_NAME = "duplicate name"
KIND_NOT_FOUND = "not found"
KIND_CONNECTION = "connection"
KIND_UNKNOWN = "unknown"

# QBO fault codes that need their own kind. Other codes are validation faults.
CODE_KINDS = {
	"5010": KIND_STALE_TOKEN,
	"6210": KIND_CLOSED_PERIOD,
	"6240": KIND_DUPLICATE_NAME,
	"610": KIND_NOT_FOUND,
	"3200": KIND_AUTH,
	"3100": KIND_AUTH,
}

RETRYABLE_KINDS = {KIND_THROTTLE, KIND_CONNECTION}


@dataclass
class ErrorInfo:
	kind: str
	status: int | None
	retryable: bool
	message: str
	detail: str
	code: str | None = None


class QuickBooksReportBasisError(Exception):
	"""A report came back on a basis other than accrual (SPEC 5.7)."""


class QuickBooksAPIError(Exception):
	"""An HTTP response from Intuit that is not a success."""

	def __init__(self, response: Response, request_summary: str = ""):
		self.response = response
		self.request_summary = request_summary
		self.info = classify_error(self)
		super().__init__(self.info.message)


def parse_json_body(response: Response, request_summary: str) -> dict:
	"""Return the JSON body of a success response, or raise a classified error."""
	try:
		return response.json() or {}
	except ValueError:
		raise QuickBooksAPIError(response, request_summary) from None


def classify_error(error) -> ErrorInfo:
	"""Return kind, retryable flag, one-sentence message, and log detail for an error."""
	if isinstance(error, TransportError):
		return _classify_transport(error)
	if isinstance(error, QuickBooksAPIError):
		return _classify_response(error.response)
	if isinstance(error, Response):
		return _classify_response(error)
	return ErrorInfo(
		KIND_UNKNOWN, None, False, _("An unknown error stopped the call, so check the API log."), str(error)
	)


def _classify_transport(error: TransportError) -> ErrorInfo:
	if error.kind == "timeout":
		message = _("QuickBooks did not answer within the time limit, so the call will run again.")
	else:
		message = _("The connection to QuickBooks failed, so the call will run again.")
	return ErrorInfo(KIND_CONNECTION, None, True, message, str(error))


def _classify_response(response: Response) -> ErrorInfo:
	body = _read_body(response)
	code, fault_detail = _first_fault(body)
	detail = fault_detail or (response.text or "")[:2000]

	oauth_error = body.get("error") if isinstance(body, dict) else None
	if response.status == 401 or oauth_error in ("invalid_grant", "invalid_client"):
		return ErrorInfo(
			KIND_AUTH,
			response.status,
			False,
			_("QuickBooks refused the credentials, so reconnect the company."),
			detail,
			code or oauth_error,
		)
	if response.status == 429:
		return ErrorInfo(
			KIND_THROTTLE,
			response.status,
			True,
			_("QuickBooks limited the request rate, so the call waits and runs again."),
			detail,
			code,
		)
	if code in CODE_KINDS:
		return ErrorInfo(
			CODE_KINDS[code], response.status, False, _code_message(CODE_KINDS[code]), detail, code
		)
	if body is None:
		return ErrorInfo(
			KIND_UNKNOWN,
			response.status,
			response.status >= 500,
			_("QuickBooks returned an unreadable answer, so check the API log."),
			detail,
			code,
		)
	if response.status >= 500:
		return ErrorInfo(
			KIND_CONNECTION,
			response.status,
			True,
			_("QuickBooks had a server error, so the call will run again."),
			detail,
			code,
		)
	if code or response.status == 400:
		return ErrorInfo(
			KIND_VALIDATION,
			response.status,
			False,
			_("QuickBooks rejected the data, so correct it and try again."),
			detail,
			code,
		)
	return ErrorInfo(
		KIND_UNKNOWN,
		response.status,
		False,
		_("QuickBooks returned an unexpected answer, so check the API log."),
		detail,
		code,
	)


def _code_message(kind: str) -> str:
	return {
		KIND_STALE_TOKEN: _("The QuickBooks record changed since it was read, so the app reads it again."),
		KIND_CLOSED_PERIOD: _("The date is in a closed QuickBooks period, so the document goes to review."),
		KIND_DUPLICATE_NAME: _(
			"The name exists in QuickBooks for another party, so the record goes to review."
		),
		KIND_NOT_FOUND: _("The record does not exist in QuickBooks, so check the record map."),
		KIND_AUTH: _("QuickBooks refused the credentials, so reconnect the company."),
	}[kind]


def _read_body(response: Response):
	try:
		return response.json()
	except json.JSONDecodeError, TypeError, ValueError:
		return None


def _first_fault(body) -> tuple[str | None, str]:
	if not isinstance(body, dict):
		return None, ""
	errors = (body.get("Fault") or {}).get("Error") or []
	if not errors:
		if body.get("error"):
			return None, str(body.get("error_description") or body.get("error"))
		return None, ""
	first = errors[0] or {}
	detail = " ".join(part for part in (first.get("Message"), first.get("Detail")) if part)
	return str(first.get("code")) if first.get("code") is not None else None, detail
