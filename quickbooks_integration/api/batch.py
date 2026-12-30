"""Batch reads (SPEC 5.4, P10-S01): many queries in one `POST /batch` request.

A migration reads one list of each entity. With one request for each list, a small company needs
about 12 requests for each 100 records. The batch endpoint takes 10 to 30 operations in one request
(the connection setting `batch_size`), so the masters, the opening records, and the history each
need one request or a few. A full page asks for the next page in the next batch.
"""

import json

from frappe import _
from frappe.utils import cint

from quickbooks_integration.api.constants import MAX_QUERY_RESULTS
from quickbooks_integration.api.errors import QuickBooksAPIError
from quickbooks_integration.api.transport import Response

MIN_SIZE, MAX_SIZE = 10, 30


def batch_size(connection) -> int:
	return min(max(cint(connection.get("batch_size")) or MAX_SIZE, MIN_SIZE), MAX_SIZE)


def query_many(client, specs: dict) -> dict:
	"""Read every page of each query. `specs` maps a key to (body key, statement of a start
	position). Return {key: records}, in the order of `specs`."""
	records = {key: [] for key in specs}
	pending = {key: 1 for key in specs}
	size = batch_size(client.connection)
	while pending:
		chunk = list(pending.items())[:size]
		items = [{"bId": str(n), "Query": specs[key][1](start)} for n, (key, start) in enumerate(chunk)]
		response = client.request(
			"POST",
			"batch",
			payload={"BatchItemRequest": items},
			metered=True,
			entity="batch",
			idempotent=False,
		)
		answers = {a.get("bId"): a for a in response.get("BatchItemResponse") or []}
		pages = {}
		for n, (key, _start) in enumerate(chunk):
			answer = answers.get(str(n)) or {}
			if answer.get("Fault") or "QueryResponse" not in answer:
				# A fault of one operation is a fault of the read: the step must not go on with part
				# of a list.
				raise fault_error(answer.get("Fault") or {})
			pages[key] = answer["QueryResponse"].get(specs[key][0]) or []
		# Intuit's Batch page: one response holds at most 1,000 objects. A response at that limit can
		# cut a later page short, so a short page in it is not the last page of its list (F32).
		capped = sum(len(page) for page in pages.values()) >= MAX_QUERY_RESULTS
		for key, page in pages.items():
			records[key].extend(page)
			if len(page) < MAX_QUERY_RESULTS and not capped:
				pending.pop(key)
			else:
				pending[key] += len(page)
	return records


# The fault codes of one operation that hold for the whole request (phase 10 review round 1).
AUTH_CODES = ("3100", "3200", "003100", "003200")
THROTTLE_CODES = ("3001", "003001")


def fault_error(fault: dict) -> QuickBooksAPIError:
	"""The error of one failed read operation, classified by its fault code like a response."""
	code = str(((fault.get("Error") or [{}])[0]).get("code") or "")
	status = 401 if code in AUTH_CODES else 429 if code in THROTTLE_CODES else 400
	error = QuickBooksAPIError(Response(status=status, text=json.dumps({"Fault": fault})), "POST batch")
	if status == 400:
		reason = ((fault.get("Error") or [{}])[0]).get("Message") or code
		error.info.message = (
			_("QuickBooks refused a read for the migration ({0}), so try again later.").format(reason)
			if reason
			else _("QuickBooks refused a read for the migration, so try again later.")
		)
	return error


def read_lists(client, entities) -> dict:
	"""Every record of each list entity, in batch requests (P10-S01). The query of each list is the
	one of `query_all`, so a list reads the same records in one request or in a batch."""
	from quickbooks_integration.api.query import select_all

	return query_many(client, {e: (e, lambda start, e=e: select_all(e, start)) for e in entities})
