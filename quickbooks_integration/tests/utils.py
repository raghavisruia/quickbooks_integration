"""Shared helpers for the test suite."""

import json
import os
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from quickbooks_integration.api.transport import set_transport
from quickbooks_integration.tests.replay import FIXTURES_DIR, ReplayTransport

TOKEN_PATH = "oauth2/v1/tokens/bearer"
CLIENT_SECRET = "test-client-secret-WXYZ"
ACCESS_TOKEN = "test-access-token-LIVE-0001"
REFRESH_TOKEN = "test-refresh-token-LIVE-0001"
MANAGER_USER = "qms-manager@example.com"
READER_USER = "qms-reader@example.com"


def synthetic(scenario: str, name: str) -> dict:
	"""One hand-written response from tests/fixtures/synthetic/<scenario>.json."""
	path = Path(FIXTURES_DIR, "synthetic", f"{scenario}.json")
	return json.loads(path.read_text())["responses"][name]


def add_synthetic(
	transport: ReplayTransport, method: str, path: str, scenario: str, name: str, query=None
) -> None:
	response = synthetic(scenario, name)
	transport.add(method, path, response["status"], response["body"], response["headers"], query=query)


def make_connection(realm_id: str, expired: bool = False, **values):
	"""A connected sandbox connection with test keys and tokens.

	An empty company keeps the user default company off the row, so two test
	connections do not collide on the unique company index.
	"""
	doc = frappe.get_doc(
		{
			"doctype": "QuickBooks Connection",
			"environment": "Sandbox",
			"company": "",
			"client_id": "test-client-id",
			"client_secret": CLIENT_SECRET,
			"realm_id": realm_id,
			"qbo_company_name": f"Test Realm {realm_id}",
			**values,
		}
	)
	# The helper stands in for the wizard steps that set the profile and step fields.
	doc.flags.qbo_step = True
	doc.insert()
	expires_in = -600 if expired else 3600
	doc.store_tokens(ACCESS_TOKEN, REFRESH_TOKEN, expires_in, 8726400)
	return doc


def company_path(realm_id: str, tail: str) -> str:
	return f"v3/company/{realm_id}/{tail}"


def ensure_user(email: str, roles: list[str]):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"roles": [{"role": r} for r in roles],
			}
		).insert(ignore_permissions=True)
	return email


def make_customer(customer_name: str) -> str:
	"""A customer of the test, so the test needs no customer on the site."""
	return frappe.get_doc({"doctype": "Customer", "customer_name": customer_name}).insert().name


class ReplayTestCase(IntegrationTestCase):
	"""A test case with a fresh replay transport. Nothing reaches the network."""

	def setUp(self):
		super().setUp()
		self.transport = ReplayTransport()
		set_transport(self.transport)

	def tearDown(self):
		set_transport(None)
		super().tearDown()

	def past(self, seconds: int):
		return add_to_date(now_datetime(), seconds=-seconds)


class FakeClock:
	"""A clock that moves only when the throttle sleeps."""

	def __init__(self, start: float = 1_800_000_000.0):
		self.now = start
		self.sleeps: list[float] = []

	def time(self) -> float:
		return self.now

	def sleep(self, seconds: float) -> None:
		self.sleeps.append(seconds)
		self.now += seconds
