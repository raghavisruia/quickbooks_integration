"""The recorder scenario "two_way" of P7-S30 (phase 7).

The 10 ERPNext-side changes of P7-S30 go to the US sandbox as the push sends them, with the marker
"QMS-TEST-W<n>", dated 2026-12-10. The step then reads the reports as of 2026-12-15, so the test can
run R2 to R4 on the 20 changes: the 10 recorded QBO changes of phase 6 (tests/seed_changes.py) and
these 10. At the end it voids or deletes each of the 10 records, so the sandbox keeps no total.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.record.run \
      --kwargs "{'region': 'US', 'scenario': 'two_way'}"
"""

from quickbooks_migrate_sync.tests.outbound_scenario import journal_line, remove_records, sales, write
from quickbooks_migrate_sync.tests.seed_history import (
	CHECKING,
	CUSTOMER_A,
	OFFICE,
	SAVINGS,
	VENDOR_A,
	account_expense,
	linked,
)

DATE = "2026-12-10"
AS_OF = "2026-12-15"
# The expense account of the item Soil, which the test bills use.
SOIL_EXPENSE = "66"


def marked(payload: dict, n: int) -> dict:
	return {**payload, "DocNumber": f"QMS-TEST-W{n}", "PrivateNote": f"QMS-TEST-W{n}"}


def bill_like(n: int, **extra) -> dict:
	return marked(
		{
			"TxnDate": DATE,
			"VendorRef": {"value": VENDOR_A},
			"Line": [account_expense(SOIL_EXPENSE, 40, "Soil")],
			**extra,
		},
		n,
	)


def write_changes(client, context):
	invoice = write(client, context, "Invoice", marked(sales(1), 1))
	write(client, context, "SalesReceipt", marked(sales(2, DepositToAccountRef={"value": CHECKING}), 2))
	write(client, context, "CreditMemo", marked(sales(3), 3))
	write(
		client,
		context,
		"Payment",
		{
			"TxnDate": DATE,
			"CustomerRef": {"value": CUSTOMER_A},
			"TotalAmt": invoice["TotalAmt"],
			"DepositToAccountRef": {"value": CHECKING},
			"PrivateNote": "QMS-TEST-W4",
			"Line": [linked("Invoice", invoice["Id"], invoice["TotalAmt"])],
		},
	)
	bill = write(client, context, "Bill", bill_like(5))
	write(
		client,
		context,
		"BillPayment",
		marked(
			{
				"TxnDate": DATE,
				"VendorRef": {"value": VENDOR_A},
				"PayType": "Check",
				"CheckPayment": {"BankAccountRef": {"value": CHECKING}},
				"TotalAmt": 40,
				"Line": [linked("Bill", bill["Id"], 40)],
			},
			6,
		),
	)
	purchase = {k: v for k, v in bill_like(7).items() if k != "VendorRef"}
	write(
		client,
		context,
		"Purchase",
		{
			**purchase,
			"PaymentType": "Cash",
			"AccountRef": {"value": CHECKING},
			"EntityRef": {"value": VENDOR_A, "type": "Vendor"},
		},
	)
	write(
		client,
		context,
		"JournalEntry",
		marked(
			{
				"TxnDate": DATE,
				"Line": [journal_line("Debit", OFFICE, 25), journal_line("Credit", CHECKING, 25)],
			},
			8,
		),
	)
	write(
		client,
		context,
		"Transfer",
		{
			"TxnDate": DATE,
			"PrivateNote": "QMS-TEST-W9",
			"FromAccountRef": {"value": CHECKING},
			"ToAccountRef": {"value": SAVINGS},
			"Amount": 15,
		},
	)
	write(client, context, "VendorCredit", bill_like(10))


def read_reports(client, context):
	from quickbooks_migrate_sync.api.reports import aging_detail, inventory_valuation, trial_balance
	from quickbooks_migrate_sync.tests.scenarios import RECORDED_YEAR_START

	context["reports"] = {
		"trial_balance": trial_balance(client, RECORDED_YEAR_START, AS_OF),
		"inventory": inventory_valuation(client, AS_OF),
		"receivable": aging_detail(client, "AgedReceivableDetail", AS_OF),
		"payable": aging_detail(client, "AgedPayableDetail", AS_OF),
	}


def run_all(client, context):
	from frappe.utils import now_datetime

	context["run"] = f"qms-test-w-{now_datetime():%Y%m%d%H%M%S}"
	try:
		write_changes(client, context)
		read_reports(client, context)
	finally:
		remove_records(client, context, marker="QMS-TEST-W")
