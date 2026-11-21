"""Seed the US sandbox with the 20 mixed changes of P6-S19 (phase 6).

The changes are new transactions, an edit, a delete, and a void, dated 2026-11-22 to 2026-11-28:
after the recorded "today" of the history fixtures (2026-11-21), so the history fixtures keep
their content when the gate records them again. No change uses a stock item, because ERPNext
refuses a stock posting dated in the future. No master changes, so the masters fixture stays the
same. The marker "QMS-TEST-S<n>" is in PrivateNote. A second run finds each record, and the site
config keeps the ones that it deleted, so it changes nothing.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.seed_changes.run
"""

import json

import frappe
from frappe.installer import update_site_config

from quickbooks_migrate_sync.tests.seed_history import (
	CALIFORNIA,
	CHECKING,
	CUSTOMER_A,
	CUSTOMER_B,
	GARDENING,
	HOURS,
	MASTERCARD,
	OFFICE,
	SAVINGS,
	UNDEPOSITED,
	VENDOR_B,
	Seeder,
	account_expense,
	linked,
	sales_line,
)

DONE_KEY = "qbo_sandbox_seed_changes_done"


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


def done(step: str) -> bool:
	return step in json.loads(frappe.conf.get(DONE_KEY) or "[]")


def mark_done(step: str) -> None:
	steps = json.loads(frappe.conf.get(DONE_KEY) or "[]")
	update_site_config(DONE_KEY, json.dumps([*steps, step]))
	frappe.conf[DONE_KEY] = json.dumps([*steps, step])


def make(s: Seeder, n: int, entity: str, payload: dict) -> dict:
	"""Seeder.make with the S-series marker."""
	marker = f"QMS-TEST-S{n:02d}"
	record = s.find(entity, marker, payload)
	if not record:
		response = s.client.write(entity, {**payload, "PrivateNote": marker}, request_id=f"qms-seed-{marker}")
		from quickbooks_migrate_sync.api.query import BODY_KEYS

		record = response[BODY_KEYS.get(entity, entity)]
	s.made[marker] = {"entity": entity, "id": record["Id"], "total": record.get("TotalAmt")}
	return record


def seed_all(s: Seeder) -> None:
	invoice = make(
		s,
		1,
		"Invoice",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"DocNumber": "QMS-S01",
			"TxnDate": "2026-11-22",
			"Line": [sales_line(HOURS, 3, 25)],
		},
	)
	if not done("S02"):
		edited = make(
			s,
			2,
			"Invoice",
			{
				"CustomerRef": {"value": CUSTOMER_B},
				"DocNumber": "QMS-S02",
				"TxnDate": "2026-11-22",
				"Line": [sales_line(HOURS, 2, 25)],
			},
		)
		s.client.write(
			"Invoice",
			{
				"Id": edited["Id"],
				"SyncToken": edited["SyncToken"],
				"sparse": True,
				"Line": [sales_line(HOURS, 5, 25)],
			},
			request_id="qms-seed-edit-S02",
		)
		mark_done("S02")
	if not done("S03"):
		deleted = make(
			s,
			3,
			"Invoice",
			{
				"CustomerRef": {"value": CUSTOMER_B},
				"DocNumber": "QMS-S03",
				"TxnDate": "2026-11-22",
				"Line": [sales_line(GARDENING, 1, 30)],
			},
		)
		s.client.write(
			"Invoice",
			{"Id": deleted["Id"], "SyncToken": deleted["SyncToken"]},
			request_id="qms-seed-delete-S03",
			params={"operation": "delete"},
		)
		mark_done("S03")
	if not done("S04"):
		voided = make(
			s,
			4,
			"Invoice",
			{
				"CustomerRef": {"value": CUSTOMER_B},
				"DocNumber": "QMS-S04",
				"TxnDate": "2026-11-23",
				"Line": [sales_line(GARDENING, 1, 35)],
			},
		)
		s.client.write(
			"Invoice",
			{"Id": voided["Id"], "SyncToken": voided["SyncToken"]},
			request_id="qms-seed-void-S04",
			params={"operation": "void"},
		)
		mark_done("S04")
	payment = make(
		s,
		5,
		"Payment",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"TxnDate": "2026-11-24",
			"TotalAmt": 50,
			"DepositToAccountRef": {"value": UNDEPOSITED},
			"PaymentRefNum": "QMS-S05",
			"Line": [linked("Invoice", invoice["Id"], 50)],
		},
	)
	make(
		s,
		6,
		"Deposit",
		{
			"DepositToAccountRef": {"value": CHECKING},
			"TxnDate": "2026-11-25",
			"Line": [
				{
					"Amount": 50,
					"LinkedTxn": [{"TxnId": payment["Id"], "TxnType": "Payment", "TxnLineId": "0"}],
				}
			],
		},
	)
	make(
		s,
		7,
		"SalesReceipt",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-S07",
			"TxnDate": "2026-11-24",
			"DepositToAccountRef": {"value": CHECKING},
			"Line": [sales_line(GARDENING, 1, 45)],
		},
	)
	make(
		s,
		8,
		"CreditMemo",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-S08",
			"TxnDate": "2026-11-24",
			"Line": [sales_line(HOURS, 1, 20)],
		},
	)
	make(
		s,
		9,
		"RefundReceipt",
		{
			"CustomerRef": {"value": CUSTOMER_B},
			"DocNumber": "QMS-S09",
			"TxnDate": "2026-11-25",
			"DepositToAccountRef": {"value": CHECKING},
			"Line": [sales_line(GARDENING, 1, 12)],
		},
	)
	make(
		s,
		10,
		"Estimate",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"DocNumber": "QMS-S10",
			"TxnDate": "2026-11-25",
			"Line": [sales_line(HOURS, 6, 30)],
		},
	)
	bill = make(
		s,
		11,
		"Bill",
		{
			"VendorRef": {"value": VENDOR_B},
			"DocNumber": "QMS-S11",
			"TxnDate": "2026-11-25",
			"DueDate": "2026-12-25",
			"Line": [account_expense(OFFICE, 60, "QMS-TEST S office supplies")],
		},
	)
	make(
		s,
		12,
		"BillPayment",
		{
			"VendorRef": {"value": VENDOR_B},
			"PayType": "Check",
			"DocNumber": "QMS-S12",
			"TxnDate": "2026-11-26",
			"TotalAmt": 60,
			"CheckPayment": {"BankAccountRef": {"value": CHECKING}},
			"Line": [linked("Bill", bill["Id"], 60)],
		},
	)
	make(
		s,
		13,
		"VendorCredit",
		{
			"VendorRef": {"value": VENDOR_B},
			"DocNumber": "QMS-S13",
			"TxnDate": "2026-11-26",
			"Line": [account_expense(OFFICE, 8, "QMS-TEST S returned supplies")],
		},
	)
	make(
		s,
		14,
		"Purchase",
		{
			"PaymentType": "Cash",
			"AccountRef": {"value": CHECKING},
			"TxnDate": "2026-11-26",
			"Line": [account_expense(OFFICE, 22, "QMS-TEST S cash purchase")],
		},
	)
	make(
		s,
		15,
		"Purchase",
		{
			"PaymentType": "CreditCard",
			"AccountRef": {"value": MASTERCARD},
			"TxnDate": "2026-11-27",
			"EntityRef": {"value": VENDOR_B, "type": "Vendor"},
			"Line": [account_expense(OFFICE, 14, "QMS-TEST S card purchase")],
		},
	)
	make(
		s,
		16,
		"PurchaseOrder",
		{
			"VendorRef": {"value": VENDOR_B},
			"DocNumber": "QMS-S16",
			"TxnDate": "2026-11-27",
			"APAccountRef": {"value": "33"},
			"Line": [account_expense(OFFICE, 40, "QMS-TEST S order")],
		},
	)
	make(
		s,
		17,
		"JournalEntry",
		{
			"DocNumber": "QMS-S17",
			"TxnDate": "2026-11-27",
			"Line": [
				{
					"DetailType": "JournalEntryLineDetail",
					"Amount": 18,
					"Description": "QMS-TEST S journal",
					"JournalEntryLineDetail": {"PostingType": "Debit", "AccountRef": {"value": OFFICE}},
				},
				{
					"DetailType": "JournalEntryLineDetail",
					"Amount": 18,
					"Description": "QMS-TEST S journal",
					"JournalEntryLineDetail": {"PostingType": "Credit", "AccountRef": {"value": CHECKING}},
				},
			],
		},
	)
	make(
		s,
		18,
		"Transfer",
		{
			"FromAccountRef": {"value": SAVINGS},
			"ToAccountRef": {"value": CHECKING},
			"Amount": 30,
			"TxnDate": "2026-11-28",
		},
	)
	make(
		s,
		19,
		"CreditCardPayment",
		{
			"CreditCardAccountRef": {"value": MASTERCARD},
			"BankAccountRef": {"value": CHECKING},
			"Amount": 11,
			"TxnDate": "2026-11-28",
		},
	)
	make(
		s,
		20,
		"Invoice",
		{
			"CustomerRef": {"value": CUSTOMER_A},
			"DocNumber": "QMS-S20",
			"TxnDate": "2026-11-28",
			"Line": [sales_line(GARDENING, 1, 80, taxable=True)],
			"TxnTaxDetail": {"TxnTaxCodeRef": {"value": CALIFORNIA}},
		},
	)
