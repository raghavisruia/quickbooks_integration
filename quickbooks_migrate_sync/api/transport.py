"""HTTP transport. All traffic to Intuit goes through one object, so tests can replace it."""

import json
from dataclasses import dataclass, field

import requests

from quickbooks_migrate_sync.api.constants import REQUEST_TIMEOUT_SECONDS


@dataclass
class Request:
	method: str
	url: str
	headers: dict = field(default_factory=dict)
	params: dict = field(default_factory=dict)
	# A JSON text, or the bytes of a multipart upload (phase 9).
	body: str | bytes | None = None
	timeout: int = REQUEST_TIMEOUT_SECONDS

	@property
	def path(self) -> str:
		return self.url.split("://", 1)[-1].split("/", 1)[-1].split("?", 1)[0]


@dataclass
class Response:
	status: int
	headers: dict = field(default_factory=dict)
	text: str = ""
	# The raw bytes: an attachment download is a binary file (phase 9).
	content: bytes = b""

	def json(self):
		return json.loads(self.text) if self.text else None

	def header(self, name: str) -> str | None:
		for key, value in self.headers.items():
			if key.lower() == name.lower():
				return value
		return None

	@property
	def ok(self) -> bool:
		return 200 <= self.status < 300


class TransportError(Exception):
	"""The request did not reach Intuit or did not come back."""

	def __init__(self, kind: str, message: str):
		super().__init__(message)
		self.kind = kind


class RequestsTransport:
	"""The live transport. It uses one requests session."""

	def __init__(self):
		self.session = requests.Session()

	def send(self, request: Request) -> Response:
		try:
			raw = self.session.request(
				request.method,
				request.url,
				headers=request.headers,
				params=request.params or None,
				data=request.body,
				timeout=request.timeout,
			)
		except requests.Timeout as e:
			raise TransportError("timeout", str(e)) from e
		except requests.ConnectionError as e:
			raise TransportError("connection", str(e)) from e
		except requests.RequestException as e:
			# A socket closed mid-body or a bad encoding is also a transport fault.
			raise TransportError("connection", str(e)) from e
		return Response(status=raw.status_code, headers=dict(raw.headers), text=raw.text, content=raw.content)


_override = None
_live = None


def get_transport():
	global _live
	if _override is not None:
		return _override
	if _live is None:
		_live = RequestsTransport()
	return _live


def set_transport(transport) -> None:
	"""Replace the transport for tests and the recorder. Pass None to restore the live one."""
	global _override
	_override = transport
