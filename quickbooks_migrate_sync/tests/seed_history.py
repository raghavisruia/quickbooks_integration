"""Seed the US sandbox with the history transactions of phase 5 (SPEC 13 phase 5 build list).

The sandbox has almost no transactions after the recorded opening date (2026-10-31). This script
creates one or more records of each D27 entity, dated in November 2026, with the marker
"QMS-TEST-H<n>" in PrivateNote. The records stay in the sandbox: the `history` recorder scenario
reads them, and the history fixtures replay them. A second run finds each marker and creates
nothing (InventoryAdjustment has no query, so its ID stays in the site config).

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.seed_history.run
"""

import json

import frappe
from frappe.installer import update_site_config

# Recorded US masters (tests/fixtures/US/masters.json).
CUSTOMER_A, CUSTOMER_B = "3", "6"  # Cool Cars, Dylan Sollfrank
VENDOR_A, VENDOR_B = "41", "33"  # Hicks Hardware, Chin's Gas and Oil
PUMP, GARDENING, HOURS = "11", "6", "2"
CHECKING, SAVINGS, UNDEPOSITED, MASTERCARD = "35", "36", "4", "41"
OFFICE, COGS = "15", "80"
CALIFORNIA = "2"  # TaxCode
SEED_KEY = "qbo_sandbox_seed_ids"
from quickbooks_migrate_sync.api.query import BODY_KEYS

# QBO does not keep PrivateNote on these, so the seeder finds them by date and amount.
NO_NOTE = ("CreditCardPayment",)


def sales_line(item: str, qty: float, price: float, taxable: bool = False) -> dict:
	return {
		"DetailType": "SalesItemLineDetail",
		"Amount": round(qty * price, 2),
		"SalesItemLineDetail": {
			"ItemRef": {"value": item},
			"Qty": qty,
			"UnitPrice": price,
			"TaxCodeRef": {"value": "TAX" if taxable else "NON"},
		},
	}


def item_expense(item: str, qty: float, cost: float) -> dict:
	return {
		"DetailType": "ItemBasedExpenseLineDetail",
		"Amount": round(qty * cost, 2),
		"ItemBasedExpenseLineDetail": {"ItemRef": {"value": item}, "Qty": qty, "UnitPrice": cost},
	}


def account_expense(account: str, amount: float, description: str) -> dict:
	return {
		"DetailType": "AccountBasedExpenseLineDetail",
		"Amount": amount,
		"Description": description,
		"AccountBasedExpenseLineDetail": {"AccountRef": {"value": account}},
	}


def linked(txn_type: str, txn_id: str, amount: float) -> dict:
	return {"Amount": amount, "LinkedTxn": [{"TxnId": txn_id, "TxnType": txn_type}]}


class Seeder:
	def __init__(self, client):
		self.client = client
		self.made = {}
		self.ids = frappe.parse_json(frappe.conf.get(SEED_KEY) or "{}")

	def find(self, entity: str, marker: str, payload: dict) -> dict | None:
		if entity == "InventoryAdjustment":
			qbo_id = self.ids.get(marker)
			return self.client.get(entity, qbo_id)[entity] if qbo_id else None
		rows = self.client.query(f"select * from {entity} where TxnDate > '2026-10-31'")
		rows = rows.get("QueryResponse", {}).get(BODY_KEYS.get(entity, entity), [])
		if entity in NO_NOTE:
			return next(
				(r for r in rows if (r["TxnDate"], r["Amount"]) == (payload["TxnDate"], payload["Amount"])),
				None,
			)
		# A void puts "Voided - " in front of the note.
		return next((r for r in rows if (r.get("PrivateNote") or "").endswith(marker)), None)

	def make(self, n: int, entity: str, payload: dict) -> dict:
		marker = f"QMS-TEST-H{n:02d}"
		record = self.find(entity, marker, payload)
		if not record:
			response = self.client.write(
				entity, {**payload, "PrivateNote": marker}, request_id=f"qms-seed-{marker}"
			)
			record = response[BODY_KEYS.get(entity, entity)]
			if entity == "InventoryAdjustment":
				self.ids[marker] = record["Id"]
				update_site_config(SEED_KEY, json.dumps(self.ids))
		self.made[marker] = {"entity": entity, "id": record["Id"], "total": record.get("TotalAmt")}
		return record


def run(region: str = "US") -> dict:
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.tests.record import get_sandbox_connection, write_back_refresh_token

	connection = get_sandbox_connection(region)
	seed = Seeder(QuickBooksClient(connection))
	try:
		seed_all(seed)
	finally:
		write_back_refresh_token(region, connection)
	return seed.made


def seed_all(s: Seeder) -> None:
	tax = {"TxnTaxCodeRef": {"value": CALIFORNIA}}
	# P5-S25: a stock item on an invoice. P5-S17: two invoices and a credit memo in one payment.
	inv1 = s.make(
		1,
		"Invoice",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"DocNumber": "QMS-H01",
			"TxnDate": "2026-11-02",
			"Line": [sales_line(PUMP, 2, 12.75, taxable=True), sales_line(GARDENING, 1, 50)],
			"TxnTaxDetail": tax,
		},
	)
	inv2 = s.make(
		2,
		"Invoice",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"DocNumber": "QMS-H02",
			"TxnDate": "2026-11-03",
			"Line": [sales_line(HOURS, 4, 25)],
		},
	)
	# P5-S19: the credit memo has the number of the first invoice, so its ERPNext name gets a suffix.
	memo = s.make(
		3,
		"CreditMemo",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"DocNumber": "QMS-H01",
			"TxnDate": "2026-11-04",
			"Line": [sales_line(HOURS, 1, 30)],
		},
	)
	total = round(inv1["TotalAmt"] + inv2["TotalAmt"] - memo["TotalAmt"], 2)
	# P5-S18: the payment goes to Undeposited Funds, and a deposit moves it to the bank.
	payment = s.make(
		4,
		"Payment",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"TxnDate": "2026-11-05",
			"TotalAmt": total,
			"DepositToAccountRef": {"value": UNDEPOSITED},
			"PaymentRefNum": "QMS-H04",
			"Line": [
				linked("Invoice", inv1["Id"], inv1["TotalAmt"]),
				linked("Invoice", inv2["Id"], inv2["TotalAmt"]),
				linked("CreditMemo", memo["Id"], memo["TotalAmt"]),
			],
		},
	)
	s.make(
		5,
		"Deposit",
		{
			"DepositToAccountRef": {"value": CHECKING},
			"TxnDate": "2026-11-06",
			"Line": [
				{
					"Amount": payment["TotalAmt"],
					"LinkedTxn": [{"TxnId": payment["Id"], "TxnType": "Payment", "TxnLineId": "0"}],
				}
			],
		},
	)
	s.make(
		6,
		"SalesReceipt",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-H06",
			"TxnDate": "2026-11-07",
			"DepositToAccountRef": {"value": CHECKING},
			"Line": [sales_line(GARDENING, 1, 40)],
		},
	)
	s.make(
		7,
		"RefundReceipt",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-H07",
			"TxnDate": "2026-11-08",
			"DepositToAccountRef": {"value": CHECKING},
			"Line": [sales_line(GARDENING, 1, 10)],
		},
	)
	s.make(
		8,
		"Estimate",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-H08",
			"TxnDate": "2026-11-09",
			"Line": [sales_line(HOURS, 2, 30)],
		},
	)
	bill = s.make(
		9,
		"Bill",
		{
			"VendorRef": {"value": VENDOR_A},
			"DocNumber": "QMS-H09",
			"TxnDate": "2026-11-10",
			"DueDate": "2026-12-10",
			"Line": [item_expense(PUMP, 10, 10), account_expense(OFFICE, 20, "QMS-TEST office supplies")],
		},
	)
	credit = s.make(
		10,
		"VendorCredit",
		{
			"VendorRef": {"value": VENDOR_A},
			"DocNumber": "QMS-H10",
			"TxnDate": "2026-11-11",
			"Line": [account_expense(OFFICE, 5, "QMS-TEST returned supplies")],
		},
	)
	s.make(
		11,
		"BillPayment",
		{
			"VendorRef": {"value": VENDOR_A},
			"PayType": "Check",
			"DocNumber": "QMS-H11",
			"TxnDate": "2026-11-12",
			"TotalAmt": round(bill["TotalAmt"] - credit["TotalAmt"], 2),
			"CheckPayment": {"BankAccountRef": {"value": CHECKING}},
			"Line": [
				linked("Bill", bill["Id"], bill["TotalAmt"]),
				linked("VendorCredit", credit["Id"], credit["TotalAmt"]),
			],
		},
	)
	s.make(
		12,
		"Purchase",
		{
			"PaymentType": "CreditCard",
			"AccountRef": {"value": MASTERCARD},
			"TxnDate": "2026-11-12",
			"EntityRef": {"value": VENDOR_B, "type": "Vendor"},
			"DocNumber": "QMS-H12",
			"Line": [item_expense(PUMP, 1, 10)],
		},
	)
	s.make(
		13,
		"Purchase",
		{
			"PaymentType": "Cash",
			"AccountRef": {"value": CHECKING},
			"TxnDate": "2026-11-12",
			"Line": [account_expense(OFFICE, 15, "QMS-TEST cash purchase")],
		},
	)
	s.make(
		14,
		"PurchaseOrder",
		{
			"VendorRef": {"value": VENDOR_A},
			"DocNumber": "QMS-H14",
			"TxnDate": "2026-11-13",
			"APAccountRef": {"value": "33"},
			"Line": [item_expense(PUMP, 5, 10)],
		},
	)
	s.make(
		15,
		"JournalEntry",
		{
			"DocNumber": "QMS-H15",
			"TxnDate": "2026-11-14",
			"Line": [
				{
					"DetailType": "JournalEntryLineDetail",
					"Amount": 25,
					"Description": "QMS-TEST journal",
					"JournalEntryLineDetail": {"PostingType": "Debit", "AccountRef": {"value": OFFICE}},
				},
				{
					"DetailType": "JournalEntryLineDetail",
					"Amount": 25,
					"Description": "QMS-TEST journal",
					"JournalEntryLineDetail": {"PostingType": "Credit", "AccountRef": {"value": CHECKING}},
				},
			],
		},
	)
	s.make(
		16,
		"Transfer",
		{
			"FromAccountRef": {"value": CHECKING},
			"ToAccountRef": {"value": SAVINGS},
			"Amount": 50,
			"TxnDate": "2026-11-15",
		},
	)
	s.make(
		17,
		"CreditCardPayment",
		{
			"CreditCardAccountRef": {"value": MASTERCARD},
			"BankAccountRef": {"value": CHECKING},
			"Amount": 20,
			"TxnDate": "2026-11-16",
		},
	)
	s.make(
		18,
		"InventoryAdjustment",
		{
			"AdjustAccountRef": {"value": COGS},
			"TxnDate": "2026-11-17",
			"Line": [
				{
					"DetailType": "ItemAdjustmentLineDetail",
					"ItemAdjustmentLineDetail": {"ItemRef": {"value": PUMP}, "QtyDiff": -1},
				}
			],
		},
	)
	# P5-S21 sample on real data: a negative quantity line on an invoice (SPEC 6.3) goes to review.
	s.make(
		19,
		"Invoice",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-H19",
			"TxnDate": "2026-11-18",
			"Line": [sales_line(HOURS, 4, 25), sales_line(HOURS, -1, 20)],
		},
	)
	# Round 2 I4: a voided invoice, so the fixtures record the shape of a void (SPEC 5.3).
	voided = s.make(
		20,
		"Invoice",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-H20",
			"TxnDate": "2026-11-18",
			"Line": [sales_line(HOURS, 1, 15)],
		},
	)
	if voided.get("TotalAmt"):
		s.client.write(
			"Invoice",
			{"Id": voided["Id"], "SyncToken": voided["SyncToken"]},
			request_id="qms-seed-void-H20",
			params={"operation": "void"},
		)
