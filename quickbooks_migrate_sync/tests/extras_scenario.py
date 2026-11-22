"""The recorder scenario "extras" of phase 9 (US): budgets, recurring templates, attachments, and
a legacy custom field.

It reads the budgets, the recurring templates, and the attachments (tests/seed_extras.py made
them), and downloads each attachment of 1 MB or less. It writes the invoice QMS-X01, dated
2026-12-12, with the value of legacy custom field 1, reads it back, and attaches a file to it, as
the push of an ERPNext file does. At the end it deletes the attachment and the invoice, so the
next run makes them again.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.record.run \\
      --kwargs "{'region': 'US', 'scenario': 'extras'}"
"""

from frappe.utils import now_datetime

from quickbooks_migrate_sync.api import attachments
from quickbooks_migrate_sync.api.query import query_where
from quickbooks_migrate_sync.tests.seed_history import CUSTOMER_A, HOURS, sales_line

DOWNLOAD_LIMIT = attachments.MB
CUSTOM_VALUE = "QMS-REF-1"
OUTBOUND_FILE = ("qms-test-outbound.txt", "text/plain", b"QMS-TEST file from ERPNext.\n")


def invoice_payload() -> dict:
	return {
		"CustomerRef": {"value": CUSTOMER_A},
		"TxnDate": "2026-12-12",
		"DocNumber": "QMS-X01",
		"PrivateNote": "QMS-TEST-X01",
		"CustomField": [{"DefinitionId": "1", "Type": "StringType", "StringValue": CUSTOM_VALUE}],
		"Line": [sales_line(HOURS, 1, 25)],
	}


def run_all(client, context) -> None:
	stamp = now_datetime().strftime("%Y%m%d%H%M%S")
	query_where(client, "Budget", "")
	query_where(client, "RecurringTransaction", "")
	for record in query_where(client, "Attachable", ""):
		if (record.get("Size") or 0) <= DOWNLOAD_LIMIT:
			attachments.download(record)
	invoice = client.write("Invoice", invoice_payload(), request_id=f"qms-extras-x01-{stamp}")["Invoice"]
	invoice = client.get("Invoice", invoice["Id"])["Invoice"]
	name, kind, content = OUTBOUND_FILE
	made = attachments.upload(
		client, "Invoice", invoice["Id"], name, kind, content, f"qms-extras-file-{stamp}"
	)
	made = client.get("Attachable", made["Id"])["Attachable"]
	client.write(
		"Attachable",
		{"Id": made["Id"], "SyncToken": made["SyncToken"]},
		params={"operation": "delete"},
		request_id=f"qms-extras-file-del-{stamp}",
	)
	client.write(
		"Invoice",
		{"Id": invoice["Id"], "SyncToken": invoice["SyncToken"]},
		params={"operation": "delete"},
		request_id=f"qms-extras-x01-del-{stamp}",
	)
