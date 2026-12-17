"""The state model of a QBO realm for write tests (SPEC 11.1).

The model is built from the recorded writes of `tests/fixtures/US/outbound.json`: the fields that a
create returns, the faults (stale token 5010, duplicate name 6240), and the void and delete
responses. A create gets a new ID and the token 0; a write with the same request id returns the
same record (recorded, P7-S26); an update needs the current token, else the recorded stale fault;
a void sets the total to 0 and puts "Voided - " in front of the note; a delete removes the record.
The totals follow the recorded rule: the sum of the item lines plus `TxnTaxDetail.TotalTax`.
Each other request goes to the recorded replay.
"""

import copy
import json

from frappe.utils import now_datetime

from quickbooks_integration.api.transport import Response
from quickbooks_integration.tests.replay import ReplayTransport, load_fixture

SALES = ("Invoice", "SalesReceipt", "CreditMemo", "RefundReceipt", "Estimate")
PURCHASES = ("Bill", "VendorCredit", "Purchase", "PurchaseOrder")
PAID_AT_ONCE = ("SalesReceipt", "RefundReceipt")
NAMED = ("Customer", "Vendor", "Employee")
NOT_FOUND = {"Fault": {"Error": [{"Message": "Object Not Found", "code": "610"}], "type": "ValidationFault"}}

# The answer of the live company on 17 Dec 2026 (the message is ours).
USED_NUMBER = {
	"Fault": {
		"Error": [{"Message": "Duplicate Document Number Error", "code": "6140"}],
		"type": "ValidationFault",
	}
}


def recorded_shapes() -> dict:
	"""The create response of each entity and the recorded faults, from the outbound fixture."""
	shapes = {"create": {}, "faults": {}}
	for interaction in load_fixture("US", "outbound")["interactions"]:
		request, response = interaction["request"], interaction["response"]
		body = response.get("body")
		if not isinstance(body, dict) or request["method"] != "POST":
			continue
		if "Fault" in body:
			shapes["faults"][body["Fault"]["Error"][0]["code"]] = body
			continue
		entity = next((k for k in body if k != "time"), None)
		query = request.get("query") or {}
		# A create and an update return the same fields; a test master of an earlier run is updated.
		if entity and "operation" not in query and isinstance(body[entity], dict):
			shapes["create"].setdefault(entity, body[entity])
	return shapes


class RealmTransport(ReplayTransport):
	def __init__(self, interactions=None):
		super().__init__(interactions)
		self.shapes = recorded_shapes()
		self.paths = {entity.lower(): entity for entity in self.shapes["create"]}
		self.records: dict[tuple[str, str], dict] = {}
		self.by_request_id: dict[str, dict] = {}
		self.next_id = 9000
		# Test hooks: an amount that QBO adds to the next total of an entity (D20).
		self.total_change: dict[str, float] = {}
		# Numbers that another document of the company has.
		self.used_numbers: set[str] = set()

	def send(self, request):
		parts = request.path.split("/company/", 1)[-1].split("/")[1:]
		entity = self.paths.get(parts[0])
		if entity and request.method.upper() == "POST" and len(parts) == 1:
			self.requests.append(request)
			return self.write(entity, json.loads(request.body or "{}"), request.params or {})
		if (
			entity
			and request.method.upper() == "GET"
			and len(parts) == 2
			and (entity, parts[1]) in self.records
		):
			self.requests.append(request)
			return self.answer(200, {entity: self.records[(entity, parts[1])]})
		return super().send(request)

	def answer(self, status: int, body: dict) -> Response:
		return Response(status=status, headers={"Content-Type": "application/json"}, text=json.dumps(body))

	def write(self, entity: str, body: dict, params: dict) -> Response:
		if "Id" not in body:
			return self.create(entity, body, params.get("requestid"))
		record = self.records.get((entity, str(body["Id"])))
		if not record:
			return self.answer(400, NOT_FOUND)
		if str(body.get("SyncToken")) != record["SyncToken"]:
			return self.answer(400, self.shapes["faults"]["5010"])
		operation = params.get("operation")
		if operation == "delete":
			del self.records[(entity, str(body["Id"]))]
			return self.answer(200, {entity: {"Id": record["Id"], "status": "Deleted", "domain": "QBO"}})
		if params.get("include") == "void" or operation == "void":
			record.update({"TotalAmt": 0, "PrivateNote": f"Voided - {record.get('PrivateNote') or ''}"})
			if "Balance" in record:
				record["Balance"] = 0
		else:
			changes = {k: v for k, v in body.items() if k not in ("Id", "SyncToken", "sparse")}
			if not body.get("sparse"):
				# A full update sets each omitted field to null (SPEC 5.5).
				kept = {k: record[k] for k in ("Id", "SyncToken", "MetaData", "domain")}
				record.clear()
				record.update(kept)
			record.update(changes)
		self.bump(record)
		return self.answer(200, {entity: record})

	def create(self, entity: str, body: dict, request_id: str | None) -> Response:
		if request_id and request_id in self.by_request_id:
			return self.answer(200, {entity: self.by_request_id[request_id]})
		if entity in NAMED and any(
			r.get("DisplayName") == body.get("DisplayName")
			for (e, _id), r in self.records.items()
			if e in NAMED
		):
			return self.answer(400, self.shapes["faults"]["6240"])
		if body.get("DocNumber") in self.used_numbers:
			return self.answer(400, USED_NUMBER)
		self.next_id += 1
		template = self.shapes["create"][entity]
		record = {**copy.deepcopy(body), "Id": str(self.next_id), "SyncToken": "0", "domain": "QBO"}
		record["MetaData"] = {"CreateTime": self.now(), "LastUpdatedTime": self.now()}
		if "TotalAmt" in template:
			record["TotalAmt"] = self.total(entity, body, template) + self.total_change.pop(entity, 0)
		if "Balance" in template:
			record["Balance"] = 0 if entity in PAID_AT_ONCE else record.get("TotalAmt", 0)
		self.records[(entity, record["Id"])] = record
		if request_id:
			self.by_request_id[request_id] = record
		return self.answer(200, {entity: record})

	def total(self, entity: str, body: dict, template: dict) -> float:
		if entity in SALES + PURCHASES:
			lines = sum(
				line.get("Amount") or 0
				for line in body.get("Line") or []
				if line.get("DetailType") != "SubTotalLineDetail"
			)
			return round(lines + ((body.get("TxnTaxDetail") or {}).get("TotalTax") or 0), 2)
		if entity in ("Payment", "BillPayment"):
			return body.get("TotalAmt") or 0
		return template.get("TotalAmt") or 0

	def bump(self, record: dict) -> None:
		record["SyncToken"] = str(int(record["SyncToken"]) + 1)
		record["MetaData"] = {**(record.get("MetaData") or {}), "LastUpdatedTime": self.now()}

	def edit_in_qbo(self, entity: str, qbo_id: str, **changes) -> dict:
		"""A change that a QBO user makes: the token moves on."""
		record = self.records[(entity, str(qbo_id))]
		record.update(changes)
		self.bump(record)
		return copy.deepcopy(record)

	def add_record(self, entity: str, record: dict) -> None:
		self.records[(entity, str(record["Id"]))] = copy.deepcopy(record)

	@staticmethod
	def now() -> str:
		# The site stores naive times; record_map.qbo_time reads the first 19 characters.
		return f"{now_datetime():%Y-%m-%dT%H:%M:%S}-08:00"

	def writes(self, entity: str | None = None) -> list[dict]:
		"""The bodies of the writes that the app sent, for an entity."""
		found = []
		for request in self.requests:
			parts = request.path.split("/")
			if request.method.upper() == "POST" and (not entity or parts[-1] == entity.lower()):
				found.append({"body": json.loads(request.body or "{}"), "params": dict(request.params or {})})
		return found
