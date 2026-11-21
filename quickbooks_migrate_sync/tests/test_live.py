"""Live sandbox recording: P1-S15. BLOCKED when no sandbox token exists (SPEC section 14.3).

The gate runs the recorder against the sandbox (step 8, tests/live.py). This test checks
the recording it leaves behind, so the suite itself never reaches the network (SPEC 4.5.2).
"""

import json
import os

import frappe
from frappe.tests import IntegrationTestCase

from quickbooks_migrate_sync.tests.redaction import PLACEHOLDER_EMAIL
from quickbooks_migrate_sync.tests.replay import fixture_path


def sandbox_token_exists(region: str) -> bool:
	return bool((frappe.conf.get("qbo_sandbox_refresh_tokens") or {}).get(region))


class TestLiveRecording(IntegrationTestCase):
	def test_p1_s15_recorder_reads_company_info_from_the_us_sandbox(self):
		"""P1-S15: the recorder got an access token from the site config refresh token, read CompanyInfo
		from the US sandbox, and stored the response with no secret in it. The gate's live step
		(quickbooks_migrate_sync.tests.live.run) makes the recording and writes the rotated token back."""
		path = fixture_path("US", "company_info")
		if not os.path.exists(path):
			if not sandbox_token_exists("US"):
				self.skipTest("BLOCKED: no sandbox token for US")
			self.fail("The US company_info recording is missing. Run the gate live step first.")
		with open(path) as fh:
			fixture = json.load(fh)
		self.assertFalse(fixture["synthetic"])
		blob = json.dumps(fixture)
		if frappe.conf.get("qbo_sandbox_client_secret"):
			self.assertNotIn(frappe.conf.qbo_sandbox_client_secret, blob)
		for token in (frappe.conf.get("qbo_sandbox_refresh_tokens") or {}).values():
			self.assertNotIn(token, blob)
		self.assertNotIn("Authorization", json.dumps([i["request"] for i in fixture["interactions"]]))
		for call in (
			i for i in fixture["interactions"] if i["request"]["path"].endswith("oauth2/v1/tokens/bearer")
		):
			self.assertIsNone(call["request"]["body"], "a token request stores no body")
			self.assertEqual(call["response"]["body"]["access_token"], "[REDACTED]")
		company = next(i for i in fixture["interactions"] if "companyinfo" in i["request"]["path"])
		self.assertEqual(company["response"]["status"], 200)
		self.assertEqual(company["response"]["body"]["CompanyInfo"]["Country"], "US")
		email = (company["response"]["body"]["CompanyInfo"].get("Email") or {}).get("Address")
		if email:
			self.assertEqual(email, PLACEHOLDER_EMAIL)
