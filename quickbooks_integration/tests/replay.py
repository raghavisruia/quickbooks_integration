"""Replay transport: returns recorded responses and never reaches the network."""

import base64
import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from quickbooks_integration.api.transport import Request, Response

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")

# Query keys that change between a recording and a replay without changing the meaning.
IGNORED_QUERY_KEYS = ("requestid",)
FIXTURE_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


class ReplayMiss(AssertionError):
	"""A request has no recorded response. The test fails."""


def fixture_path(region: str, scenario: str) -> str:
	"""The fixture file for a region and a scenario. Both names are plain identifiers."""
	for value in (region, scenario):
		if not FIXTURE_NAME.match(value or ""):
			raise ValueError(f"{value!r} is not a valid fixture name.")
	return os.path.join(FIXTURES_DIR, region, f"{scenario}.json")


def load_fixture(region: str, scenario: str) -> dict:
	return json.loads(Path(fixture_path(region, scenario)).read_text())


def request_key(
	method: str, url: str, params: dict | None, body: str | None, with_body: bool = True
) -> tuple:
	parts = urlsplit(url)
	query = dict(parse_qsl(parts.query))
	query.update({k: str(v) for k, v in (params or {}).items()})
	canonical = tuple(sorted((k, v) for k, v in query.items() if k not in IGNORED_QUERY_KEYS))
	body_hash = body_digest(body) if (with_body and body) else None
	return (method.upper(), parts.path.lstrip("/"), canonical, body_hash)


def body_digest(body: str | bytes | None) -> str | None:
	if not body:
		return None
	return hashlib.sha256(body if isinstance(body, bytes) else body.encode()).hexdigest()


class ReplayTransport:
	"""Answers each request from a queue of recorded responses for its key.

	A key with more than one response gives them in sequence. The last one repeats.
	"""

	def __init__(self, interactions: list[dict] | None = None):
		self._queues: dict[tuple, list[dict]] = defaultdict(list)
		self._batch_items: dict[str, list[dict]] = defaultdict(list)
		self.requests: list[Request] = []
		for interaction in interactions or []:
			self.add_interaction(interaction)

	@classmethod
	def from_fixtures(cls, *region_scenarios: tuple[str, str]) -> "ReplayTransport":
		transport = cls()
		for region, scenario in region_scenarios:
			for interaction in load_fixture(region, scenario)["interactions"]:
				transport.add_interaction(interaction)
		return transport

	def add_interaction(self, interaction: dict) -> None:
		request = interaction["request"]
		query = tuple(
			sorted(
				(k, str(v)) for k, v in (request.get("query") or {}).items() if k not in IGNORED_QUERY_KEYS
			)
		)
		key = (request["method"].upper(), request["path"].lstrip("/"), query, request.get("body_hash"))
		self._queues[key].append(interaction["response"])
		if request.get("body_hash") and request.get("body") is None and request["path"].endswith("/upload"):
			# A byte body (an upload) keeps only its digest; the bytes hold the file name, which a
			# test cannot fix, so the answer also serves a request with other bytes (phase 10).
			self._queues[(*key[:3], None)].append(interaction["response"])
		self.add_batch_items(request, interaction["response"])

	def add_batch_items(self, request: dict, response: dict) -> None:
		"""A recorded batch answer, kept by the query text of each operation, so a batch of other
		queries, or of the same queries in another order, gets the right list (phase 10)."""
		body = request.get("body")
		answers = (
			(response.get("body") or {}).get("BatchItemResponse")
			if isinstance(response.get("body"), dict)
			else None
		)
		if not request["path"].endswith("/batch") or not isinstance(body, dict) or not answers:
			return
		by_id = {a.get("bId"): a for a in answers}
		for item in body.get("BatchItemRequest") or []:
			answer = by_id.get(item.get("bId"))
			if answer is not None:
				self._batch_items[item["Query"]].append({k: v for k, v in answer.items() if k != "bId"})

	def add(
		self,
		method: str,
		path: str,
		status: int,
		body=None,
		headers: dict | None = None,
		query: dict | None = None,
		body_hash: str | None = None,
	) -> None:
		"""Add one hand-made response."""
		self.add_interaction(
			{
				"request": {"method": method, "path": path, "query": query or {}, "body_hash": body_hash},
				"response": {"status": status, "headers": headers or {}, "body": body},
			}
		)

	def send(self, request: Request) -> Response:
		self.requests.append(request)
		if request.method.upper() == "POST" and request.path.endswith("/batch"):
			# Each operation by its query text; a batch never takes the answer of another batch
			# body, whose operations could be other lists (phase 10).
			recorded = self.batch_from_queries(request) or self._pop(
				request_key(request.method, request.url, request.params, request.body)
			)
		else:
			recorded = self._pop(request_key(request.method, request.url, request.params, request.body))
			if recorded is None:
				recorded = self._pop(
					request_key(request.method, request.url, request.params, request.body, with_body=False)
				)
		if recorded is None:
			raise ReplayMiss(
				f"No recorded response for {request.method} {request.path} with params {request.params}."
			)
		body = recorded.get("body")
		text = body if isinstance(body, str) or body is None else json.dumps(body)
		# A binary file is stored as base64 (tests/record.py).
		content = (
			base64.b64decode(recorded["content_b64"])
			if recorded.get("content_b64")
			else (text or "").encode()
		)
		return Response(
			status=int(recorded["status"]),
			headers=dict(recorded.get("headers") or {}),
			text=text or "",
			content=content,
		)

	def batch_from_queries(self, request: Request) -> dict | None:
		"""The answer of a batch, built for each operation from the recorded answer of its query
		text: an operation of a recorded batch answer, else a recorded single query (a fixture of
		an earlier phase). Each operation must have its recorded answer, or the batch misses."""
		items = []
		base = request.url.rsplit("/batch", 1)[0] + "/query"
		for item in json.loads(request.body or "{}").get("BatchItemRequest") or []:
			key = request_key(
				"GET",
				base,
				{"query": item["Query"], "minorversion": request.params.get("minorversion")},
				None,
			)
			kept = self._batch_items.get(item["Query"])
			if kept:
				items.append({"bId": item["bId"], **(kept.pop(0) if len(kept) > 1 else kept[0])})
				continue
			answer = self._pop(key)
			if answer is None or not isinstance(answer.get("body"), dict):
				return None
			if int(answer.get("status") or 200) != 200 or answer["body"].get("Fault"):
				# A recorded fault stays a fault of its item, as a batch answer gives it.
				items.append({"bId": item["bId"], "Fault": answer["body"].get("Fault") or {}})
				continue
			items.append({"bId": item["bId"], "QueryResponse": answer["body"].get("QueryResponse") or {}})
		return {
			"status": 200,
			"headers": {"Content-Type": "application/json"},
			"body": {"BatchItemResponse": items},
		}

	def _pop(self, key: tuple) -> dict | None:
		queue = self._queues.get(key)
		if not queue:
			return None
		return queue.pop(0) if len(queue) > 1 else queue[0]

	def count(self, method: str | None = None, path_contains: str | None = None) -> int:
		return sum(
			1
			for r in self.requests
			if (method is None or r.method.upper() == method.upper())
			and (path_contains is None or path_contains in r.url)
		)


def recorded_realm(interactions: list[dict]) -> str:
	"""The company ID of a recording, from the path of its first company request."""
	for interaction in interactions:
		match = re.search(r"company/(\d+)/", interaction["request"]["path"])
		if match:
			return match.group(1)
	raise ValueError("The recording has no company request.")


def recorded_rows(interactions: list[dict], entity: str) -> list[dict]:
	"""The records of an entity in recorded query answers, plain or in a batch answer (P10-S01)."""
	rows = []
	for interaction in interactions:
		body = interaction["response"].get("body") or {}
		if not isinstance(body, dict):
			continue
		answers = body.get("BatchItemResponse") or [body]
		for answer in answers:
			rows += (answer.get("QueryResponse") or {}).get(entity) or []
	return rows
