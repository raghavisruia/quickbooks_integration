"""Error classification: P1-S05."""

from frappe.tests import IntegrationTestCase

from quickbooks_migrate_sync.api import errors
from quickbooks_migrate_sync.api.transport import Response, TransportError
from quickbooks_migrate_sync.tests.utils import synthetic


def response_for(name: str) -> Response:
	data = synthetic("errors", name)
	body = data["body"]
	text = body if isinstance(body, str) else __import__("json").dumps(body)
	return Response(status=data["status"], headers=data["headers"], text=text)


class TestClassifyError(IntegrationTestCase):
	def assert_classified(self, info, kind, retryable):
		self.assertEqual(info.kind, kind)
		self.assertEqual(info.retryable, retryable)
		self.assertTrue(info.message.endswith("."), "one sentence")
		self.assertEqual(info.message.count(". "), 0, "one sentence only")

	def test_p1_s05_classify_each_error_kind(self):
		"""P1-S05: classify_error gives the kind, retryable flag, and one-sentence message for each case."""
		cases = [
			("401", errors.KIND_AUTH, False),
			("429", errors.KIND_THROTTLE, True),
			("5010", errors.KIND_STALE_TOKEN, False),
			("6210", errors.KIND_CLOSED_PERIOD, False),
			("6240", errors.KIND_DUPLICATE_NAME, False),
			("610", errors.KIND_NOT_FOUND, False),
		]
		for name, kind, retryable in cases:
			with self.subTest(name=name):
				info = errors.classify_error(response_for(name))
				self.assert_classified(info, kind, retryable)
				self.assertEqual(info.status, synthetic("errors", name)["status"])

	def test_p1_s05_timeout_and_unreadable_body(self):
		"""P1-S05: a timeout is a retryable connection error. An unreadable body is unknown."""
		timeout = errors.classify_error(TransportError("timeout", "read timed out"))
		self.assert_classified(timeout, errors.KIND_CONNECTION, True)
		self.assertIsNone(timeout.status)

		unreadable = errors.classify_error(response_for("unreadable"))
		self.assert_classified(unreadable, errors.KIND_UNKNOWN, True)
		self.assertEqual(unreadable.status, 502)
		self.assertIn("Bad Gateway", unreadable.detail)

	def test_p1_s05_api_error_carries_info_and_code(self):
		"""P1-S05: QuickBooksAPIError exposes the classification and the QBO fault code."""
		error = errors.QuickBooksAPIError(response_for("5010"), "POST invoice")
		self.assertEqual(error.info.kind, errors.KIND_STALE_TOKEN)
		self.assertEqual(error.info.code, "5010")
		self.assertIn("Object Id: 145", error.info.detail)
		self.assertNotIn("Object Id", str(error), "the traceback detail stays out of the user message")

	def test_p1_s05_server_error_is_retryable_and_validation_is_not(self):
		"""P1-S05: a 500 with a JSON body is retryable. A 400 validation fault is not."""
		server = Response(500, {}, '{"Fault": {"Error": [{"Message": "Internal", "code": "10000"}]}}')
		self.assertTrue(errors.classify_error(server).retryable)
		validation = Response(
			400,
			{},
			'{"Fault": {"Error": [{"Message": "Required param missing", "code": "2020"}], "type": "ValidationFault"}}',
		)
		info = errors.classify_error(validation)
		self.assertEqual(info.kind, errors.KIND_VALIDATION)
		self.assertFalse(info.retryable)
