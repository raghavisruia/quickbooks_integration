"""Remove secrets and personal data from a recorded interaction."""

import re

from quickbooks_migrate_sync.api.log import REDACTED, redact

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_VALUE = re.compile(r'("FreeFormNumber"\s*:\s*")[^"]*(")')
PLACEHOLDER_EMAIL = "user@example.com"
PLACEHOLDER_PHONE = "(555) 555-0100"

# Requests to these paths carry a secret in the body. The body is never stored.
SECRET_BODY_PATHS = ("oauth2/v1/tokens/bearer", "v2/oauth2/tokens/revoke")


def redact_text(text: str | None, secrets: list[str]) -> str | None:
	if not text:
		return text
	text = redact(text, secrets)
	text = PHONE_VALUE.sub(lambda m: m.group(1) + PLACEHOLDER_PHONE + m.group(2), text)
	return EMAIL.sub(PLACEHOLDER_EMAIL, text)


def redact_headers(headers: dict) -> dict:
	return {k: (REDACTED if k.lower() == "authorization" else v) for k, v in headers.items()}


def has_secret_body(path: str) -> bool:
	return any(path.endswith(secret_path) for secret_path in SECRET_BODY_PATHS)


# Intuit document links: their query holds a signature or a user token (SPEC 1 rule 8).
SIGNED_LINK = re.compile(r"(https?://[^\s\"?]*intuit\.com[^\s\"?]*)\?[^\s\"]*")
SECRET_MARKERS = ("user-auth-info", "intuit_apikey", "X-Amz-", "Signature=")


def strip_download_queries(body):
	"""An Attachable has signed links (`TempDownloadUri`, `ThumbnailTempDownloadUri`, valid for 15
	minutes). Their query holds the signature or a user token, so the fixture keeps each link of
	a `...Uri` key, and each Intuit link, with no query (phase 9)."""
	if isinstance(body, dict):
		return {
			k: (v.split("?", 1)[0] if k.endswith("Uri") and isinstance(v, str) else strip_download_queries(v))
			for k, v in body.items()
		}
	if isinstance(body, list):
		return [strip_download_queries(v) for v in body]
	if isinstance(body, str):
		return SIGNED_LINK.sub(r"\1", body)
	return body
