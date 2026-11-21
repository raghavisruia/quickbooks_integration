"""Replay transport: P1-S12."""

from frappe.tests import IntegrationTestCase

from quickbooks_migrate_sync.api.transport import Request
from quickbooks_migrate_sync.tests.replay import ReplayMiss, ReplayTransport, request_key


class TestReplayTransport(IntegrationTestCase):
	def test_p1_s12_request_with_no_recorded_response_fails(self):
		"""P1-S12: the replay transport fails a test when a request has no recorded response."""
		transport = ReplayTransport()
		transport.add(
			"GET", "v3/company/1/companyinfo/1", 200, {"CompanyInfo": {}}, query={"minorversion": "75"}
		)
		with self.assertRaises(ReplayMiss):
			transport.send(
				Request(
					"GET",
					"https://sandbox-quickbooks.api.intuit.com/v3/company/1/customer/5",
					params={"minorversion": 75},
				)
			)
		with self.assertRaises(ReplayMiss):
			transport.send(
				Request(
					"GET",
					"https://sandbox-quickbooks.api.intuit.com/v3/company/1/companyinfo/1",
					params={"minorversion": 74},
				)
			)
		self.assertIsInstance(ReplayMiss(), AssertionError)

	def test_p1_s12_matching_uses_method_path_query_and_body_hash(self):
		"""P1-S12: a request matches by method, path, query, and body hash, and the requestid is ignored."""
		transport = ReplayTransport()
		body = '{"DisplayName": "A"}'
		transport.add(
			"POST",
			"v3/company/1/customer",
			200,
			{"Customer": {"Id": "1"}},
			query={"minorversion": "75"},
			body_hash=request_key("POST", "x://h/v3/company/1/customer", {}, body)[3],
		)
		ok = transport.send(
			Request(
				"POST",
				"https://h/v3/company/1/customer",
				params={"minorversion": 75, "requestid": "abc"},
				body=body,
			)
		)
		self.assertEqual(ok.json()["Customer"]["Id"], "1")
		with self.assertRaises(ReplayMiss):
			transport.send(
				Request(
					"POST",
					"https://h/v3/company/1/customer",
					params={"minorversion": 75},
					body='{"DisplayName": "B"}',
				)
			)

	def test_p1_s12_sequence_of_responses_for_one_key(self):
		"""P1-S12: a key with two responses gives them in sequence, and the last one repeats."""
		transport = ReplayTransport()
		transport.add("GET", "v3/company/1/query", 429, {}, query={"query": "select * from Item"})
		transport.add(
			"GET", "v3/company/1/query", 200, {"QueryResponse": {}}, query={"query": "select * from Item"}
		)
		request = Request("GET", "https://h/v3/company/1/query", params={"query": "select * from Item"})
		self.assertEqual([transport.send(request).status for _ in range(3)], [429, 200, 200])
