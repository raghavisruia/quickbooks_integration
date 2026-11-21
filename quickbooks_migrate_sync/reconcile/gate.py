"""Gate step 7 (SPEC 12): the reconciliation on the recorded data of each region.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.reconcile.gate.run \\
      --kwargs "{'regions': ['US']}"

For each region the function makes a test company and connection, replays the recorded masters
and opening data, runs the masters step, the opening steps, and the reconciliation, and prints
the result. It then rolls everything back, so the site keeps no data. It raises when a region
fails, so the command exits with a non-zero code.
"""

import json
import os

import frappe
from frappe.utils import add_days

from quickbooks_migrate_sync.tests.scenarios import RECORDED_OPENING_DATE, RECORDED_YEAR_START


def run(regions: list | str) -> dict:
	regions = json.loads(regions) if isinstance(regions, str) else regions
	results = {}
	# Side-connection writes join this transaction, so the rollback below removes them too.
	frappe.flags.in_test = True
	try:
		for region in regions:
			results[region] = region_result(region)
			frappe.db.rollback()
	finally:
		frappe.db.rollback()
		frappe.flags.in_test = False
	overall = "PASS" if all(r["result"] == "PASS" for r in results.values()) else "FAIL"
	for region, outcome in results.items():
		failed = {
			c["check"]: [r.get("label") or r.get("entity") for r in c["rows"] if not r["ok"]][:5]
			for c in outcome["checks"]
			if c["result"] != "PASS"
		}
		print(f"{region}: {outcome['result']}" + (f" {failed}" if failed else ""))
	print(f"RECONCILIATION {overall}")
	if overall != "PASS":
		raise frappe.ValidationError(
			f"Reconciliation failed: {results and [r for r in results if results[r]['result'] != 'PASS']}"
		)
	return {"result": overall, "regions": {r: o["result"] for r, o in results.items()}}


def region_result(region: str) -> dict:
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.api.transport import set_transport
	from quickbooks_migrate_sync.migrate.history_data import read_history
	from quickbooks_migrate_sync.migrate.masters import read_data, run_masters
	from quickbooks_migrate_sync.migrate.opening import run_opening
	from quickbooks_migrate_sync.migrate.opening_data import read_opening
	from quickbooks_migrate_sync.reconcile.run import run as reconcile
	from quickbooks_migrate_sync.tests.replay import ReplayTransport, fixture_path
	from quickbooks_migrate_sync.tests.scenarios import RECORDED_TODAY

	fixtures = [(region, "masters"), (region, "opening")]
	# From phase 5 the gate also imports the recorded history and checks R2 to R4 as of today.
	with_history = os.path.exists(fixture_path(region, "history"))
	if with_history:
		fixtures.append((region, "history"))
	set_transport(ReplayTransport.from_fixtures(*fixtures))
	try:
		connection = gate_connection(region)
		if with_history:
			connection.db_set(
				{"cutover_date": RECORDED_TODAY, "history_start_date": add_days(RECORDED_OPENING_DATE, 1)}
			)
		client = QuickBooksClient(connection)
		masters = read_data(client)
		run_masters(connection, masters)
		data = read_opening(client, RECORDED_OPENING_DATE, RECORDED_YEAR_START)
		if with_history:
			data["history"] = read_history(client, RECORDED_OPENING_DATE, RECORDED_TODAY, RECORDED_YEAR_START)
		connection.reload()
		run_opening(connection, data)
		connection.reload()
		return reconcile(connection.name, data, masters, raise_on_fail=False)
	finally:
		set_transport(None)


def gate_connection(region: str):
	from quickbooks_migrate_sync.tests.replay import load_fixture

	realm = (frappe.conf.get("qbo_sandbox_realms") or {})[region]
	masters = load_fixture(region, "masters")["interactions"]
	accounts = next(
		i["response"]["body"]["QueryResponse"].get("Account")
		for i in masters
		if "Account" in (i["response"]["body"] or {}).get("QueryResponse", {})
	)
	currency = accounts[0]["CurrencyRef"]["value"]
	company = f"QMS Gate {region}"
	# Canada as the country: a second company of a regional country runs its DDL setup.
	frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": company,
			"abbr": f"QMSG{region}",
			"default_currency": currency,
			"country": "Canada",
		}
	).insert()
	for name in frappe.get_all(
		"QuickBooks Connection", filters={"realm_id": realm, "environment": "Production"}, pluck="name"
	):
		frappe.delete_doc("QuickBooks Connection", name, force=True)
	doc = frappe.get_doc(
		{
			"doctype": "QuickBooks Connection",
			"environment": "Production",
			"company": company,
			"client_id": "gate-client-id",
			"client_secret": "gate-client-secret",
			"realm_id": realm,
			"home_currency": currency,
			"country": region,
			"region_module": region,
			"cutover_date": RECORDED_OPENING_DATE,
			"temporary_opening_account": frappe.db.get_value(
				"Account", {"company": company, "account_type": "Temporary", "is_group": 0}
			),
			"stock_value_tolerance": 1,
		}
	)
	doc.flags.qbo_step = True
	doc.insert()
	doc.store_tokens("gate-access-token", "gate-refresh-token", 3600, 8726400)
	return doc
