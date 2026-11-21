"""The base of the outbound tests (phase 7): the migrated US test company in two-way mode, and the
realm state model (tests/realm.py) in place of the network."""

import frappe
from frappe.utils import add_to_date, now_datetime, today

from quickbooks_migrate_sync.api.transport import set_transport
from quickbooks_migrate_sync.engine import push
from quickbooks_migrate_sync.engine.outbound import row_of
from quickbooks_migrate_sync.tests.realm import RealmTransport
from quickbooks_migrate_sync.tests.replay import load_fixture
from quickbooks_migrate_sync.tests.test_history import FIXTURES
from quickbooks_migrate_sync.tests.test_sync import SyncTestCase

# Recorded US sandbox records (tests/seed_history.py).
CUSTOMER_A, VENDOR_A, HOURS, PUMP, SOIL = "3", "41", "2", "11", "15"
# The QBO expense account of the item Soil.
SOIL_EXPENSE = "66"
CHECKING, SAVINGS, OFFICE, COGS = "35", "36", "15", "80"
CALIFORNIA = "2"


class OutboundTestCase(SyncTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.connection.db_set(
			{"mode": "Two-way Sync", "two_way_enabled_on": add_to_date(now_datetime(), minutes=-5)}
		)
		cls.connection.reload()

	def setUp(self):
		super().setUp()
		# The POS payments of the tests go to the mapped checking account.
		cash = frappe.get_doc("Mode of Payment", "Cash")
		row = next((r for r in cash.accounts if r.company == self.connection.company), None)
		if row:
			row.default_account = self.account(CHECKING)
		else:
			cash.append(
				"accounts", {"company": self.connection.company, "default_account": self.account(CHECKING)}
			)
		cash.save(ignore_permissions=True)
		interactions = []
		for region, scenario in FIXTURES:
			interactions += load_fixture(region, scenario)["interactions"]
		self.realm = RealmTransport(interactions)
		self.transport = self.realm
		set_transport(self.realm)

	def erp(self, entity: str, qbo_id: str) -> str:
		return self.row(entity, qbo_id).document_name

	def sales_tax(self) -> tuple[str, str]:
		"""(template, account) of the QBO tax code California."""
		template = frappe.db.get_value(
			"QuickBooks Tax Map",
			{"connection": self.connection.name, "qbo_tax_code_id": CALIFORNIA},
			"sales_template",
		)
		account = frappe.db.get_value(
			"Sales Taxes and Charges",
			{"parent": template, "parenttype": "Sales Taxes and Charges Template"},
			"account_head",
		)
		return template, account

	def sales_doc(self, doctype: str = "Sales Invoice", tax: float = 8.88, **values):
		"""2 hours at 50.00 for Cool Cars with the tax 8.88, as in the recorded writes."""
		template, account = self.sales_tax()
		doc = frappe.get_doc(
			{
				"doctype": doctype,
				"company": self.connection.company,
				"posting_date": today(),
				"due_date": today(),
				"transaction_date": today(),
				"customer": self.erp("Customer", CUSTOMER_A),
				"party_name": self.erp("Customer", CUSTOMER_A),
				"items": [{"item_code": self.erp("Item", HOURS), "qty": 2, "rate": 50}],
				**self.price_fields(),
				"taxes_and_charges": template if tax else None,
				"taxes": [
					{
						"charge_type": "Actual",
						"account_head": account,
						"tax_amount": tax,
						"description": "California",
					}
				]
				if tax
				else [],
				**values,
			}
		)
		return doc

	def price_fields(self, selling: bool = True) -> dict:
		currency = frappe.get_cached_value("Company", self.connection.company, "default_currency")
		price_list = "Standard Selling" if selling else "Standard Buying"
		return {
			"currency": currency,
			"conversion_rate": 1,
			"selling_price_list" if selling else "buying_price_list": price_list,
			"price_list_currency": currency,
			"plc_conversion_rate": 1,
			"ignore_pricing_rule": 1,
			"disable_rounded_total": 1,
		}

	def submitted(self, doc):
		doc.insert()
		doc.submit()
		return doc

	def push_doc(self, doc, operation: str = "create") -> str:
		row = row_of(self.connection.name, doc)
		self.assertTrue(row, f"{doc.doctype} {doc.name} has no record map row")
		return push.push(row.name, operation)

	def qbo_record(self, doc) -> dict:
		row = row_of(self.connection.name, doc)
		return self.realm.records[(row.qbo_entity, row.qbo_id)]

	def purchase_doc(self, doctype: str = "Purchase Invoice", **values):
		"""1 unit of Soil at 40.00 from Hicks Hardware, on the expense account of Soil."""
		return frappe.get_doc(
			{
				"doctype": doctype,
				"company": self.connection.company,
				"posting_date": today(),
				"due_date": today(),
				"transaction_date": today(),
				"schedule_date": today(),
				"supplier": self.erp("Vendor", VENDOR_A),
				"items": [
					{
						"item_code": self.erp("Item", SOIL),
						"qty": 1,
						"rate": 40,
						"schedule_date": today(),
						"expense_account": self.account(SOIL_EXPENSE),
					}
				],
				**self.price_fields(selling=False),
				**values,
			}
		)

	def payment_for(self, doctype: str, name: str):
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		entry = get_payment_entry(doctype, name)
		entry.reference_no = "QMS-TEST"
		entry.reference_date = today()
		return entry

	def account(self, qbo_id: str) -> str:
		return self.erp("Account", qbo_id)

	def conflict(self, rule: str, qbo_minutes: int = 0):
		"""A customer that the app sent to QBO changes in ERPNext and in QBO; then the poll reads the
		QBO change. (The recorded customers are shared with other test connections, D3.)"""
		self.connection.db_set("conflict_rule", rule)
		self.connection.reload()
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "QMS-TEST-Conflict", "customer_type": "Company"}
		).insert()
		self.assertEqual(self.push_doc(customer, "create"), "Synced")
		qbo_id = row_of(self.connection.name, customer).qbo_id
		customer.reload()
		customer.customer_name = "QMS-TEST-Conflict ERPNext"
		customer.save()
		record = self.qbo_change(qbo_id, "QMS-TEST-Conflict QuickBooks", qbo_minutes)
		self.run_changes({"Customer": [record]})
		items = frappe.get_all(
			"QuickBooks Review Item",
			filters={"document_type": "Customer", "document_name": customer.name, "category": "Conflict"},
			fields=["status", "summary"],
		)
		row = row_of(self.connection.name, customer)
		return frappe.db.get_value("Customer", customer.name, "customer_name"), items, row

	def qbo_change(self, qbo_id: str, name: str, minutes: int = 0) -> dict:
		"""A QBO user renames the customer: a new token, and the time of the change."""
		record = self.realm.edit_in_qbo("Customer", qbo_id, DisplayName=name)
		when = add_to_date(now_datetime(), minutes=minutes)
		# The time with its real offset, in UTC: the rule converts it to the site time zone.
		record["MetaData"]["LastUpdatedTime"] = utc_text(when)
		self.realm.add_record("Customer", record)
		return record


def utc_text(when) -> str:
	from zoneinfo import ZoneInfo

	from frappe.utils import get_system_timezone

	moment = when.replace(tzinfo=ZoneInfo(get_system_timezone())).astimezone(ZoneInfo("UTC"))
	return moment.isoformat(timespec="seconds")
