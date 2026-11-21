"""The live write check of phase 7 (SPEC 11.3): the recorder scenario "outbound".

It writes one record of each outbound entity to the US sandbox with the marker "QMS-TEST-O<n>",
dated 2026-12-10 (after the recorded "today" of the history fixtures, so they keep their content).
It also records the API facts that the push depends on: a sparse update, the stale token error,
a second write with the same request id, a name that collides with another party type, and the
void or delete of each entity. At the end it voids or deletes each transaction and makes the
three test masters inactive, so the next run uses them again.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.record.run \
      --kwargs "{'region': 'US', 'scenario': 'outbound'}"
"""

from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
from quickbooks_migrate_sync.api.query import query_where
from quickbooks_migrate_sync.tests.seed_history import (
	CALIFORNIA,
	CHECKING,
	COGS,
	CUSTOMER_A,
	HOURS,
	OFFICE,
	PUMP,
	SAVINGS,
	VENDOR_A,
	account_expense,
	item_expense,
	linked,
	sales_line,
)

DATE = "2026-12-10"
TEST_CUSTOMER = "QMS-TEST-Customer"
TEST_VENDOR = "QMS-TEST-Vendor"
TEST_ITEM = "QMS-TEST-Item"
TEST_ACCOUNT = "QMS-TEST-Account"
# A Vendor with the name of a sandbox customer: QBO refuses it (error 6240, SPEC 5.5).
COLLIDING_NAME = "Cool Cars"


def sales(n: int, **extra) -> dict:
	"""2 hours at 50.00, taxable, with the ERPNext tax 8.88 as an override (D35)."""
	return {
		"DocNumber": f"QMS-TEST-O{n}",
		"TxnDate": DATE,
		"CustomerRef": {"value": CUSTOMER_A},
		"PrivateNote": f"QMS-TEST-O{n}",
		"Line": [sales_line(HOURS, 2, 50, taxable=True)],
		"TxnTaxDetail": {"TxnTaxCodeRef": {"value": CALIFORNIA}, "TotalTax": 8.88},
		**extra,
	}


def bill(n: int, **extra) -> dict:
	return {
		"DocNumber": f"QMS-TEST-O{n}",
		"TxnDate": DATE,
		"VendorRef": {"value": VENDOR_A},
		"PrivateNote": f"QMS-TEST-O{n}",
		"Line": [account_expense(OFFICE, 40, "QMS-TEST office")],
		**extra,
	}


def body(entity: str, response: dict) -> dict:
	return response[entity]


def write(client, context, entity: str, payload: dict, key: str | None = None, params=None) -> dict:
	# Each run has its own request ids: QBO answers a known id with the record of the first write.
	key = key or f"{context['run']}-{entity}-{len(context.get('made', []))}"
	record = body(entity, client.write(entity, payload, request_id=key, params=params))
	context.setdefault("made", []).append((entity, record["Id"]))
	return record


def write_transactions(client, context):
	"""One record of each outbound entity (P7-S01 to P7-S14), in the order a payment needs."""
	made = {}
	made["Invoice"] = write(client, context, "Invoice", sales(1))
	made["SalesReceipt"] = write(
		client, context, "SalesReceipt", sales(2, DepositToAccountRef={"value": CHECKING})
	)
	made["CreditMemo"] = write(client, context, "CreditMemo", sales(3))
	made["RefundReceipt"] = write(
		client, context, "RefundReceipt", sales(4, DepositToAccountRef={"value": CHECKING})
	)
	made["Estimate"] = write(client, context, "Estimate", sales(5))
	invoice = made["Invoice"]
	made["Payment"] = write(
		client,
		context,
		"Payment",
		{
			"TxnDate": DATE,
			"CustomerRef": {"value": CUSTOMER_A},
			"TotalAmt": invoice["TotalAmt"],
			"PaymentRefNum": "QMS-TEST-O6",
			"PrivateNote": "QMS-TEST-O6",
			"Line": [linked("Invoice", invoice["Id"], invoice["TotalAmt"])],
		},
	)
	made["Bill"] = write(client, context, "Bill", bill(7))
	made["VendorCredit"] = write(client, context, "VendorCredit", bill(8))
	made["BillPayment"] = write(
		client,
		context,
		"BillPayment",
		{
			"TxnDate": DATE,
			"VendorRef": {"value": VENDOR_A},
			"PayType": "Check",
			"CheckPayment": {"BankAccountRef": {"value": CHECKING}},
			"TotalAmt": 40,
			"DocNumber": "QMS-TEST-O9",
			"PrivateNote": "QMS-TEST-O9",
			"Line": [linked("Bill", made["Bill"]["Id"], 40)],
		},
	)
	purchase = {k: v for k, v in bill(10).items() if k != "VendorRef"}
	made["Purchase"] = write(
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
	made["PurchaseOrder"] = write(
		client,
		context,
		"PurchaseOrder",
		{**bill(11), "Line": [item_expense(PUMP, 1, 10)]},
	)
	made["JournalEntry"] = write(
		client,
		context,
		"JournalEntry",
		{
			"DocNumber": "QMS-TEST-O12",
			"TxnDate": DATE,
			"PrivateNote": "QMS-TEST-O12",
			"Line": [journal_line("Debit", OFFICE, 25), journal_line("Credit", CHECKING, 25)],
		},
	)
	made["Transfer"] = write(
		client,
		context,
		"Transfer",
		{
			"TxnDate": DATE,
			"PrivateNote": "QMS-TEST-O13",
			"FromAccountRef": {"value": CHECKING},
			"ToAccountRef": {"value": SAVINGS},
			"Amount": 15,
		},
	)
	made["InventoryAdjustment"] = write(
		client,
		context,
		"InventoryAdjustment",
		{
			"DocNumber": "QMS-TEST-O14",
			"TxnDate": DATE,
			"PrivateNote": "QMS-TEST-O14",
			"AdjustAccountRef": {"value": COGS},
			"Line": [
				{
					"DetailType": "ItemAdjustmentLineDetail",
					"ItemAdjustmentLineDetail": {"ItemRef": {"value": PUMP}, "QtyDiff": 1},
				}
			],
		},
	)
	context["outbound"] = made


def journal_line(side: str, account: str, amount: float) -> dict:
	return {
		"DetailType": "JournalEntryLineDetail",
		"Amount": amount,
		"Description": "QMS-TEST journal",
		"JournalEntryLineDetail": {"PostingType": side, "AccountRef": {"value": account}},
	}


def write_api_facts(client, context):
	"""The stale token error (P7-S25), the repeated request id (P7-S26), and a sparse update. The
	payment changed the SyncToken of the invoice, so the step reads the invoice first."""
	invoice = body("Invoice", client.get("Invoice", context["outbound"]["Invoice"]["Id"]))
	context["facts"] = {"token_after_payment": invoice["SyncToken"]}
	first = body(
		"Invoice",
		client.write(
			"Invoice",
			{
				"Id": invoice["Id"],
				"SyncToken": invoice["SyncToken"],
				"sparse": True,
				"PrivateNote": "QMS-TEST-O1 edited",
			},
		),
	)
	context["facts"]["sparse_update"] = first
	try:
		client.write(
			"Invoice",
			{
				"Id": invoice["Id"],
				"SyncToken": invoice["SyncToken"],
				"sparse": True,
				"PrivateNote": "QMS-TEST-O1 stale",
			},
		)
		context["facts"]["stale"] = "accepted"
	except QuickBooksAPIError as e:
		context["facts"]["stale"] = e.info.code
	context["outbound"]["Invoice"] = body("Invoice", client.get("Invoice", invoice["Id"]))
	key = f"{context['run']}-repeat"
	one = write(client, context, "Invoice", sales(15), key=key)
	two = body("Invoice", client.write("Invoice", sales(15), request_id=key))
	context["facts"]["repeat_same_id"] = one["Id"] == two["Id"]


def write_masters(client, context):
	"""A new customer, vendor, and item (P7-S16), and a vendor name that collides with a customer."""
	context["masters"] = {
		"Customer": master(client, "Customer", TEST_CUSTOMER, {"DisplayName": TEST_CUSTOMER}),
		"Vendor": master(client, "Vendor", TEST_VENDOR, {"DisplayName": TEST_VENDOR}),
		"Item": master(
			client,
			"Item",
			TEST_ITEM,
			{"Name": TEST_ITEM, "Type": "Service", "IncomeAccountRef": {"value": "1"}},
		),
		"Account": master(client, "Account", TEST_ACCOUNT, {"Name": TEST_ACCOUNT, "AccountType": "Expense"}),
	}
	try:
		client.write("Vendor", {"DisplayName": COLLIDING_NAME})
		context["facts"]["collision"] = "accepted"
	except QuickBooksAPIError as e:
		context["facts"]["collision"] = e.info.code


def master(client, entity: str, name: str, payload: dict) -> dict:
	"""Create the test master, or make the one from an earlier run active again."""
	field = "Name" if entity in ("Item", "Account") else "DisplayName"
	found = query_where(client, entity, f"{field} = '{name}' and Active in (true, false)")
	if not found:
		return body(entity, client.write(entity, payload))
	record = found[0]
	if record.get("Active") is not False:
		return record
	if entity == "Account":
		# QBO refuses a sparse update of an inactive account (fault 2010, recorded in phase 7).
		full = {
			"Id": record["Id"],
			"SyncToken": record["SyncToken"],
			"Name": record["Name"],
			"AccountType": record["AccountType"],
			"Active": True,
		}
		return body(entity, client.write(entity, full))
	return body(
		entity,
		client.write(
			entity, {"Id": record["Id"], "SyncToken": record["SyncToken"], "sparse": True, "Active": True}
		),
	)


VOID_PARAMS = {
	"Invoice": {"operation": "void"},
	"SalesReceipt": {"operation": "update", "include": "void"},
	"Payment": {"operation": "update", "include": "void"},
	"BillPayment": {"operation": "update", "include": "void"},
}


QUERYABLE = (
	"Invoice",
	"SalesReceipt",
	"CreditMemo",
	"RefundReceipt",
	"Estimate",
	"Payment",
	"Bill",
	"VendorCredit",
	"BillPayment",
	"Purchase",
	"PurchaseOrder",
	"JournalEntry",
	"Transfer",
)


def leftovers(client, marker: str) -> list[tuple[str, str]]:
	"""Test records of an earlier run that stopped before its removal."""
	found = []
	for entity in QUERYABLE:
		for record in query_where(client, entity, f"TxnDate = '{DATE}'"):
			if (record.get("PrivateNote") or "").startswith(marker):
				found.append((entity, record["Id"]))
	# An InventoryAdjustment has no query (SPEC 5.4), so CDC finds the test adjustments.
	from frappe.utils import add_days, today

	response = client.cdc(["InventoryAdjustment"], f"{add_days(today(), -29)}T00:00:00")
	for block in response.get("CDCResponse") or []:
		for query in block.get("QueryResponse") or []:
			for record in query.get("InventoryAdjustment") or []:
				if record.get("status") != "Deleted" and (record.get("PrivateNote") or "").startswith(marker):
					found.append(("InventoryAdjustment", record["Id"]))
	return found


def remove_records(client, context, marker: str = "QMS-TEST-O"):
	"""Void or delete each test record, payments first. Record which operation each entity takes."""
	removed = {}
	targets = list(dict.fromkeys([*context.get("made", []), *leftovers(client, marker)]))
	for entity, qbo_id in sorted(targets, key=lambda pair: pair[0] not in ("Payment", "BillPayment")):
		try:
			record = body(entity, client.get(entity, qbo_id))
		except QuickBooksAPIError as e:
			if e.info.kind == "not found":
				continue
			raise
		stub = {"Id": qbo_id, "SyncToken": record["SyncToken"]}
		if entity in VOID_PARAMS:
			client.write(entity, {**stub, "sparse": True}, params=VOID_PARAMS[entity])
			removed.setdefault(entity, "void")
			continue
		client.write(entity, stub, params={"operation": "delete"})
		removed.setdefault(entity, "delete")
	for entity, record in (context.get("masters") or {}).items():
		current = body(entity, client.get(entity, record["Id"]))
		if current.get("Active") is False:
			continue
		client.write(
			entity, {"Id": record["Id"], "SyncToken": current["SyncToken"], "sparse": True, "Active": False}
		)
	context["removed"] = removed


def run_all(client, context):
	"""Each write, then the removal also when a write fails, so the sandbox keeps no test record."""
	from frappe.utils import now_datetime

	context["run"] = f"qms-test-o-{now_datetime():%Y%m%d%H%M%S}"
	try:
		write_transactions(client, context)
		write_api_facts(client, context)
		write_masters(client, context)
	finally:
		remove_records(client, context)


STEPS = [run_all]
