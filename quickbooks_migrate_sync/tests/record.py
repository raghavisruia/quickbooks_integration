"""Recorder: run a scenario against a live sandbox and store the redacted responses.

Command:
  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.record.run \
      --kwargs "{'region': 'US', 'scenario': 'company_info'}"
"""

import json
from pathlib import Path
from urllib.parse import urlsplit

import frappe
from frappe.installer import update_site_config
from frappe.utils import now_datetime

from quickbooks_migrate_sync.api.client import QuickBooksClient
from quickbooks_migrate_sync.api.token_store import TokenStore
from quickbooks_migrate_sync.api.transport import RequestsTransport, set_transport
from quickbooks_migrate_sync.tests import redaction
from quickbooks_migrate_sync.tests.replay import body_digest, fixture_path
from quickbooks_migrate_sync.tests.scenarios import SCENARIOS

RESPONSE_HEADERS_KEPT = ("content-type", "intuit_tid", "retry-after")


class SandboxTokenMissing(Exception):
	def __init__(self, region: str):
		super().__init__(f"BLOCKED: no sandbox token for {region}")
		self.region = region


class RecordingTransport:
	"""Wraps the live transport and keeps a redacted copy of each interaction."""

	def __init__(self, inner, secrets: list[str]):
		self.inner = inner
		self.secrets = [s for s in secrets if s]
		self.interactions: list[dict] = []

	def send(self, request):
		response = self.inner.send(request)
		self.interactions.append(self._interaction(request, response))
		return response

	def _interaction(self, request, response) -> dict:
		path = urlsplit(request.url).path.lstrip("/")
		secret_body = redaction.has_secret_body(path)
		try:
			body = json.loads(response.text) if response.text else None
			body = (
				json.loads(redaction.redact_text(json.dumps(body), self.secrets))
				if body is not None
				else None
			)
		except ValueError:
			body = redaction.redact_text(response.text, self.secrets)
		return {
			"request": {
				"method": request.method.upper(),
				"path": path,
				"query": {k: str(v) for k, v in (request.params or {}).items() if k != "requestid"},
				"body_hash": None if secret_body else body_digest(request.body),
				"body": None
				if secret_body
				else _json_or_text(redaction.redact_text(request.body, self.secrets)),
			},
			"response": {
				"status": response.status,
				"headers": {k: v for k, v in response.headers.items() if k.lower() in RESPONSE_HEADERS_KEPT},
				"body": body,
			},
		}


def run(region: str, scenario: str) -> dict:
	"""Record one scenario for one region. Return the fixture path and the interaction count."""
	steps = SCENARIOS[scenario]
	connection = get_sandbox_connection(region)
	recording = RecordingTransport(RequestsTransport(), secrets=[connection.get_secret("client_secret")])
	set_transport(recording)
	try:
		client = QuickBooksClient(connection)
		context = {"region": region, "realm_id": connection.realm_id}
		for step in steps:
			step(client, context)
	finally:
		set_transport(None)
		write_back_refresh_token(region, connection)
	path = write_fixture(region, scenario, recording.interactions)
	return {"fixture": path, "interactions": len(recording.interactions)}


def get_sandbox_connection(region: str):
	"""Find or make the connection for one sandbox realm. Load the newest refresh token."""
	realms = frappe.conf.get("qbo_sandbox_realms") or {}
	tokens = frappe.conf.get("qbo_sandbox_refresh_tokens") or {}
	if not realms.get(region) or not tokens.get(region):
		raise SandboxTokenMissing(region)
	name = frappe.db.get_value(
		"QuickBooks Connection", {"environment": "Sandbox", "realm_id": realms[region]}
	)
	if not name:
		doc = frappe.get_doc(
			{
				"doctype": "QuickBooks Connection",
				"environment": "Sandbox",
				"company": "",
				"realm_id": realms[region],
				"client_id": frappe.conf.get("qbo_sandbox_client_id"),
				"client_secret": frappe.conf.get("qbo_sandbox_client_secret"),
				"qbo_company_name": f"Sandbox {region}",
				"country": region,
				"region_module": region if region in ("US", "GB", "CA", "AU") else "Generic",
			}
		)
		# The recorder stands in for the connect flow, which sets the realm and the profile.
		doc.flags.qbo_step = True
		doc.insert(ignore_permissions=True)
		# The insert holds gap locks on the token rows until it commits. The side path writes
		# them next, so this command-line tool commits here. It never runs inside a request.
		frappe.db.commit()  # nosemgrep: frappe-manual-commit
		name = doc.name
	connection = frappe.get_doc("QuickBooks Connection", name)
	if TokenStore(name).read().get("refresh_token") != tokens[region]:
		# Through the side path, so the refresh lock sees it and the write never waits on this transaction.
		TokenStore(name).set_refresh_token(tokens[region])
		connection.reload_token_state()
	return connection


def write_back_refresh_token(region: str, connection) -> None:
	"""The refresh token rotates. Keep the newest value in the site config."""
	current = TokenStore(connection.name).read().get("refresh_token")
	tokens = dict(frappe.conf.get("qbo_sandbox_refresh_tokens") or {})
	if current and tokens.get(region) != current:
		tokens[region] = current
		update_site_config("qbo_sandbox_refresh_tokens", tokens, validate=False)


def write_fixture(region: str, scenario: str, interactions: list[dict]) -> str:
	path = Path(fixture_path(region, scenario))
	path.parent.mkdir(parents=True, exist_ok=True)
	payload = {
		"scenario": scenario,
		"region": region,
		"synthetic": False,
		"recorded_on": str(now_datetime())[:19],
		"interactions": interactions,
	}
	path.write_text(json.dumps(payload, indent=1) + "\n")
	return str(path)


def _json_or_text(text):
	if not text:
		return None
	try:
		return json.loads(text)
	except ValueError:
		return text
