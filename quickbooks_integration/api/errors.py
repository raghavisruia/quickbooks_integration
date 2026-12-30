"""Classify an API failure into one kind with one plain message."""

import json
from dataclasses import dataclass

from frappe import _

from quickbooks_integration.api.retry_texts import now_message, retry_message
from quickbooks_integration.api.transport import Response, TransportError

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
		body = response.json() or {}
	except ValueError:
		raise QuickBooksAPIError(response, request_summary) from None
	# QBO can answer HTTP 200 with a fault in the body. Read as data, a failed change check looks
	# like "no changes", and the poll moves its cursor past the changes (F34).
	if fault := body_fault(body):
		raise QuickBooksAPIError(fault_response(fault), request_summary)
	return body


def body_fault(body) -> dict | None:
	"""The fault of a success answer: at the top, or in the block of one entity of a change check."""
	if not isinstance(body, dict):
		return None
	if body.get("Fault"):
		return body["Fault"]
	for block in body.get("CDCResponse") or []:
		for query in block.get("QueryResponse") or []:
			if query.get("Fault"):
				return query["Fault"]
	return None


# The fault codes that hold for the whole request (phase 10 review round 1).
AUTH_CODES = ("3100", "3200", "003100", "003200")
THROTTLE_CODES = ("3001", "003001")


def fault_response(fault: dict) -> Response:
	"""A fault in a success answer as the error response that it stands for, by its code."""
	code = str(((fault.get("Error") or [{}])[0]).get("code") or "")
	status = 401 if code in AUTH_CODES else 429 if code in THROTTLE_CODES else 400
	return Response(status=status, text=json.dumps({"Fault": fault}))


def classify_error(error) -> ErrorInfo:
	"""Return kind, retryable flag, one-sentence message, and log detail for an error.

	The message is for any screen: it names the cause, then a fix that holds on that screen too. A
	retryable message says that the app tries again; a caller that does not try again (a setup step,
	a job the user started) words its own sentence. The QuickBooks text goes to `detail`, which the
	QuickBooks API Log keeps."""
	if isinstance(error, TransportError):
		return _classify_transport(error)
	if isinstance(error, QuickBooksAPIError):
		return _classify_response(error.response)
	if isinstance(error, Response):
		return _classify_response(error)
	return ErrorInfo(
		KIND_UNKNOWN, None, False, _("The call to QuickBooks did not finish, so try again."), str(error)
	)


def _classify_transport(error: TransportError) -> ErrorInfo:
	message = retry_message("timeout" if error.kind == "timeout" else "unreachable")
	return ErrorInfo(KIND_CONNECTION, None, True, message, str(error))


def _classify_response(response: Response) -> ErrorInfo:
	body = _read_body(response)
	code, fault_detail = _first_fault(body)
	detail = fault_detail or (response.text or "")[:2000]

	oauth_error = body.get("error") if isinstance(body, dict) else None
	if oauth_error == "invalid_client":
		# Wrong app keys and a lapsed consent look alike but need different fixes.
		message = _("QuickBooks refused the Intuit app keys, so check the Client ID and the Client Secret.")
		return ErrorInfo(KIND_AUTH, response.status, False, message, detail, oauth_error)
	if response.status == 401 or oauth_error == "invalid_grant":
		return ErrorInfo(
			KIND_AUTH, response.status, False, _code_message(KIND_AUTH), detail, code or oauth_error
		)
	if response.status == 429:
		return ErrorInfo(KIND_THROTTLE, response.status, True, retry_message("throttle"), detail, code)
	if code in CODE_KINDS:
		return ErrorInfo(
			CODE_KINDS[code], response.status, False, _code_message(CODE_KINDS[code]), detail, code
		)
	if body is None:
		retryable = response.status >= 500
		message = retry_message("unreadable") if retryable else now_message(retry_message("unreadable"))
		return ErrorInfo(KIND_UNKNOWN, response.status, retryable, message, detail, code)
	if response.status >= 500:
		return ErrorInfo(KIND_CONNECTION, response.status, True, retry_message("server"), detail, code)
	if code or response.status == 400:
		return ErrorInfo(
			KIND_VALIDATION, response.status, False, _validation_message(code, body), detail, code
		)
	message = _(
		"QuickBooks gave an answer that the app does not know (HTTP {0}), so try again later."
	).format(response.status)
	return ErrorInfo(KIND_UNKNOWN, response.status, False, message, detail, code)


def _code_message(kind: str) -> str:
	return {
		KIND_STALE_TOKEN: _("The record changed in QuickBooks while the app wrote it, so try again."),
		KIND_CLOSED_PERIOD: _(
			"The date is in a closed QuickBooks period, so change the date or post the document by hand."
		),
		KIND_DUPLICATE_NAME: _(
			"QuickBooks has a customer, supplier, or employee with this name, so change one of the names."
		),
		KIND_NOT_FOUND: _("The record is no longer in QuickBooks, so check if someone deleted it there."),
		KIND_AUTH: _("QuickBooks refused the stored sign-in, so connect to QuickBooks again."),
	}[kind]


def _validation_message(code: str | None, body) -> str:
	"""Our own sentence for the common refusals (Intuit error codes). Other refusals keep the short
	QuickBooks name of the fault in brackets, as support needs it; the full fault is in `detail`."""
	fixed = {
		"2020": _("QuickBooks needs a value that the document does not have, so complete it and try again."),
		"2500": _(
			"The document refers to an account, item, tax code, or party that QuickBooks does not have, so check the mappings and try again."
		),
		"6140": _("QuickBooks has another document with this number, so change the number and try again."),
		"6190": _("The QuickBooks subscription of the company is not active, so renew it in QuickBooks."),
	}
	if code in fixed:
		return fixed[code]
	reason = _business_reason(body) if code == "6000" else None
	if reason:
		return _("QuickBooks refused the document: {0}").format(reason)
	name = _fault_name(body)
	if name:
		return _("QuickBooks refused the data ({0}), so correct it and try again.").format(name)
	return _("QuickBooks refused the data, so correct it and try again.")


def _business_reason(body) -> str | None:
	"""A business validation fault (6000) has a sentence that QuickBooks writes for its own users,
	after "Business Validation Error:"."""
	detail = (_first_error(body) or {}).get("Detail") or ""
	_head, mark, reason = detail.partition("Business Validation Error:")
	reason = reason.strip() if mark else ""
	if not reason:
		return None
	return reason if reason.endswith(".") else f"{reason}."


def _fault_name(body) -> str | None:
	message = ((_first_error(body) or {}).get("Message") or "").strip().rstrip(".")
	# An auth-style "message=...; errorCode=..." string is no name for a person.
	return message[:80] if message and "=" not in message else None


def _first_error(body) -> dict | None:
	if not isinstance(body, dict):
		return None
	errors = (body.get("Fault") or {}).get("Error") or []
	return (errors[0] or {}) if errors else None


def is_user_error(error: Exception) -> bool:
	"""True for an error whose text is a sentence written for the user."""
	import frappe

	from quickbooks_integration.api.client import QuickBooksAuthError

	user = (frappe.ValidationError, frappe.PermissionError, QuickBooksAuthError)
	return isinstance(error, (*user, QuickBooksAPIError, QuickBooksReportBasisError))


def failure_reason(error: Exception) -> str:
	"""The one sentence that a record keeps for a failed step: the message of a QuickBooks or
	network error, the sentence of a user error, or a plain fault sentence. A class name or a
	traceback never shows; the caller writes the fault to the Error Log."""
	import frappe

	if isinstance(error, TransportError | QuickBooksAPIError):
		return classify_error(error).message
	text = frappe.utils.strip_html(str(error)).strip()
	if is_user_error(error) and text:
		return text[:500]
	return fault_reason()


def fault_reason() -> str:
	return _("A fault in the app stopped this record, so check the Error Log.")


def action_message(error) -> str:
	"""The sentence for a step that the user started and waits for: no job tries it again, so a
	retryable cause asks the user to try again."""
	return now_message(classify_error(error).message)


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
