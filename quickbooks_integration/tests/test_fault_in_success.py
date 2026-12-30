"""F34: QBO can answer HTTP 200 with a fault in the body. The client raises the classified error, so a
failed change check does not look like "no changes" and the poll keeps its cursor."""

import json

import frappe

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.api.errors import KIND_AUTH, KIND_VALIDATION, QuickBooksAPIError
from quickbooks_integration.api.transport import Request, Response, set_transport
from quickbooks_integration.tests.replay import ReplayTransport
from quickbooks_integration.tests.utils import ReplayTestCase, make_connection

REALM = "9300000000000034"


def fault(code: str) -> dict:
	return {"Error": [{"code": code, "Message": "x"}], "type": "ValidationFault"}


class OneAnswer(ReplayTransport):
	def __init__(self, body: dict):
		super().__init__()
		self.body = body

	def send(self, request: Request):
		self.requests.append(request)
		return Response(status=200, text=json.dumps(self.body))


class TestFaultInSuccess(ReplayTestCase):
	def setUp(self):
		super().setUp()
		for name in frappe.get_all("QuickBooks Connection", filters={"realm_id": REALM}, pluck="name"):
			frappe.delete_doc("QuickBooks Connection", name, force=True)
		self.connection = make_connection(REALM)

	def read(self, body: dict, call):
		set_transport(OneAnswer(body))
		return call(QuickBooksClient(self.connection))

	def test_a_fault_in_a_success_answer_raises_its_kind(self):
		cases = [
			("a fault at the top of a query answer", {"Fault": fault("4000")}, KIND_VALIDATION),
			("an auth fault at the top", {"Fault": fault("3200")}, KIND_AUTH),
			(
				"a fault in the block of one entity of a change check",
				{
					"CDCResponse": [
						{"QueryResponse": [{"Invoice": [{"Id": "1"}]}, {"Fault": fault("4000")}]}
					],
					"time": "2026-12-30T10:00:00-08:00",
				},
				KIND_VALIDATION,
			),
		]
		for name, body, kind in cases:
			with self.subTest(name):
				with self.assertRaises(QuickBooksAPIError) as raised:
					self.read(body, lambda client: client.cdc(["Invoice"], "2026-12-29T00:00:00Z"))
				self.assertEqual(raised.exception.info.kind, kind)

	def test_a_success_answer_with_no_fault_is_returned(self):
		body = {"QueryResponse": {"Invoice": [{"Id": "1"}]}}
		self.assertEqual(self.read(body, lambda client: client.query("select * from Invoice")), body)
