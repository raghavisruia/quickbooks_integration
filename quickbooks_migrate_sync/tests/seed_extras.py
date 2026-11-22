"""Seed the US sandbox for phase 9 (P9-S01, P9-S04).

The script makes one budget for 2026
with a monthly amount on two expense accounts, and attaches three files to the history invoice
QMS-H01: a text file, a small PNG, and a text file of 1.2 MB (over a limit of 1 MB). The records
stay in the sandbox. A second run finds each one and makes nothing.

The API does not turn on a legacy custom field (QBO keeps the Preferences as they are), but an
invoice keeps the value of field 1 all the same, so the "extras" scenario writes one
(docs/api-notes.md, "Phase 9 facts").

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.seed_extras.run
"""

import base64

BUDGET_NAME = "QMS-TEST Budget 2026"
# Recorded US masters: Advertising, Office Expenses.
BUDGET_ACCOUNTS = {"7": 100.0, "15": 40.0}
INVOICE_DOC_NUMBER = "QMS-H01"
# A PNG of 1 x 1 pixel.
PNG = base64.b64decode(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
FILES = (
	("qms-test-note.txt", "text/plain", b"QMS-TEST attachment of the history invoice.\n"),
	("qms-test-pixel.png", "image/png", PNG),
	("qms-test-large.txt", "text/plain", b"QMS-TEST large file.\n" * 60000),
)


def run() -> dict:
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.tests.record import get_sandbox_connection, write_back_refresh_token

	connection = get_sandbox_connection("US")
	try:
		client = QuickBooksClient(connection)
		return {
			"budget": budget(client),
			"attachments": attachments(client),
		}
	finally:
		write_back_refresh_token("US", connection)


def budget(client) -> str:
	from quickbooks_migrate_sync.api.query import query_where

	found = [r for r in query_where(client, "Budget", "") if r.get("Name") == BUDGET_NAME]
	if found:
		return found[0]["Id"]
	details = [
		{"BudgetDate": f"2026-{month:02d}-01", "Amount": amount * month, "AccountRef": {"value": account}}
		for account, amount in BUDGET_ACCOUNTS.items()
		for month in range(1, 13)
	]
	payload = {
		"Name": BUDGET_NAME,
		"StartDate": "2026-01-01",
		"EndDate": "2026-12-31",
		"BudgetType": "ProfitAndLoss",
		"BudgetEntryType": "Monthly",
		"Active": True,
		"BudgetDetail": details,
	}
	return client.write("Budget", payload, request_id="qms-seed-extras-budget")["Budget"]["Id"]


def attachments(client) -> list[str]:
	from quickbooks_migrate_sync.api import attachments as api
	from quickbooks_migrate_sync.api.query import query_where

	invoice = query_where(client, "Invoice", f"DocNumber = '{INVOICE_DOC_NUMBER}'")[0]["Id"]
	names = {r.get("FileName") for r in query_where(client, "Attachable", "")}
	made = []
	for file_name, content_type, content in FILES:
		if file_name in names:
			continue
		record = api.upload(
			client, "Invoice", invoice, file_name, content_type, content, f"qms-seed-extras-{file_name}"
		)
		made.append(record["Id"])
	return made
