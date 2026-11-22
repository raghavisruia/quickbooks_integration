"""Phase 10 performance: the API calls of a migration (P10-S01) and the Sync Monitor with 50,000
record map rows (P10-S02)."""

import time

import frappe
from frappe.utils import add_to_date, now_datetime

from quickbooks_integration.api.client import QuickBooksClient
from quickbooks_integration.api.transport import set_transport
from quickbooks_integration.migrate.history_data import read_history
from quickbooks_integration.migrate.masters import read_data
from quickbooks_integration.migrate.opening_data import read_opening
from quickbooks_integration.tests.replay import ReplayTransport, load_fixture
from quickbooks_integration.tests.scenarios import RECORDED_OPENING_DATE, RECORDED_TODAY, RECORDED_YEAR_START
from quickbooks_integration.tests.utils import ReplayTestCase, make_connection

ROWS = 50_000


def realm_of(region: str) -> str:
	path = load_fixture(region, "masters")["interactions"][0]["request"]["path"]
	return path.split("/company/", 1)[1].split("/", 1)[0]


def record_count(data: dict) -> int:
	count = sum(len(rows) for rows in data["masters"].values())
	count += sum(len(data["opening"][key]) for key in ("invoices", "bills", "journal_entries"))
	return count + sum(len(rows) for rows in data["history"]["records"].values())


class TestPhase10Perf(ReplayTestCase):
	def test_p10_s01_a_migration_makes_at_most_2_calls_for_each_100_records(self):
		"""P10-S01: the migration reads of the largest recorded company (AU, recorded with batch
		requests) make no more than 2 API calls for each 100 records, apart from report calls."""
		sizes = {}
		for region in ("US", "GB", "CA", "AU"):
			sizes[region] = sum(
				len(rows)
				for interaction in load_fixture(region, "masters")["interactions"]
				for answer in (interaction["response"].get("body") or {}).get("BatchItemResponse")
				or [{"QueryResponse": (interaction["response"].get("body") or {}).get("QueryResponse") or {}}]
				for rows in (answer.get("QueryResponse") or {}).values()
				if isinstance(rows, list)
			)
		region = max(sizes, key=sizes.get)
		self.assertEqual(region, "AU", sizes)
		transport = ReplayTransport.from_fixtures(
			(region, "masters"), (region, "opening"), (region, "history")
		)
		set_transport(transport)
		# The recorder has a sandbox connection of this realm, so the test connection is the other
		# environment; the replay matches the path, not the host.
		client = QuickBooksClient(make_connection(realm_of(region), environment="Production"))
		data = {
			"masters": read_data(client),
			"opening": read_opening(client, RECORDED_OPENING_DATE, RECORDED_YEAR_START),
			"history": read_history(client, RECORDED_OPENING_DATE, RECORDED_TODAY, RECORDED_YEAR_START),
		}
		calls = [r for r in transport.requests if "/reports/" not in r.url and "oauth" not in r.url]
		records = record_count(data)
		self.assertGreater(records, 100)
		self.assertLessEqual(len(calls) * 100 / records, 2, f"{len(calls)} calls for {records} records")

	def test_p10_s02_the_sync_monitor_loads_50000_rows_in_under_1_second(self):
		"""P10-S02: with 50,000 record map rows, the first page of the Sync Monitor (each tab count,
		the summary, and one page of rows) loads in under 1 second, and each filtered column has an
		index."""
		from quickbooks_integration.quickbooks_integration.page.quickbooks_sync_monitor.quickbooks_sync_monitor import (
			get_monitor,
		)

		connection = make_connection("9800000000000210")
		now = now_datetime()
		statuses = ("Synced", "Synced", "Synced", "Failed", "Queued", "In Review", "Excluded", "Conflict")
		fields = [
			"name",
			"connection",
			"qbo_entity",
			"qbo_id",
			"status",
			"origin",
			"last_synced",
			"creation",
			"modified",
			"owner",
			"modified_by",
		]
		values = [
			(
				f"QMS-PERF-{n}",
				connection.name,
				("Invoice", "Bill", "Payment", "Customer")[n % 4],
				str(n),
				statuses[n % len(statuses)],
				("QuickBooks", "ERPNext")[n % 2],
				add_to_date(now, minutes=-n),
				now,
				now,
				"Administrator",
				"Administrator",
			)
			for n in range(ROWS)
		]
		frappe.db.bulk_insert("QuickBooks Record Map", fields, values, chunk_size=5000)
		started = time.monotonic()
		# Phase 12: the page sizes are 20, 50, and 100 (W8). The test reads the largest page.
		page = get_monitor(connection.name, page_length=100)
		took = time.monotonic() - started
		self.assertEqual(page["total"], ROWS)
		self.assertEqual(len(page["rows"]), 100)
		self.assertLess(took, 1, f"the first page took {took:.2f} s")
		started = time.monotonic()
		get_monitor(connection.name, status="Failed", origin="ERPNext", entity="Bill")
		self.assertLess(time.monotonic() - started, 1)
		indexed = {row[4] for row in frappe.db.sql("SHOW INDEX FROM `tabQuickBooks Record Map`")}
		for column in ("connection", "status", "qbo_entity", "origin", "last_synced"):
			self.assertIn(column, indexed, column)
