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
