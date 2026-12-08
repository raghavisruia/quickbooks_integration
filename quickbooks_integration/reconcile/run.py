"""The reconciliation command (SPEC 10).

  bench --site quickbooks.localhost execute quickbooks_integration.reconcile.run.run \\
      --kwargs "{'connection': '<name>'}"

The function returns a result dictionary and raises an error when any check fails, so the
command exits with a non-zero code. A PASS marks the connection reconciled (D2).
"""

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.reconcile import checks
from quickbooks_integration.reconcile.counts import check_counts


class ReconciliationFailed(frappe.ValidationError):
	pass


def run(
	connection: str, data: dict | None = None, masters: dict | None = None, raise_on_fail: bool = True
) -> dict:
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.migrate.masters import read_data
	from quickbooks_integration.migrate.opening_base import OpeningContext
	from quickbooks_integration.migrate.opening_data import read_migration

	doc = frappe.get_doc("QuickBooks Connection", connection)
	if data is None or masters is None:
		client = QuickBooksClient(doc)
		masters = masters if masters is not None else read_data(client)
		data = data if data is not None else read_migration(client, doc)
	ctx = OpeningContext(doc, data)
	history = data.get("history")
	results = [
		check_counts(connection, {**masters, **(history or {}).get("records", {})}),
		checks.ledger(ctx),
		checks.parties(ctx),
		checks.stock(ctx),
		checks.opening_account(ctx),
		checks.idempotency(ctx),
	]
	if history:
		# SPEC 10: R2, R3, and R4 also as of today, after the history import.
		today = OpeningContext(doc, {**history, "opening_date": history["today"]})
		for check in (checks.ledger(today), checks.parties(today), checks.stock(today)):
			check["check"] = f"{check['check']} today"
			results.append(check)
	outcome = {"result": "PASS" if all(r["result"] == "PASS" for r in results) else "FAIL", "checks": results}
	store(doc, outcome)
	if raise_on_fail and outcome["result"] != "PASS":
		failed = ", ".join(r["check"] for r in results if r["result"] != "PASS")
		raise ReconciliationFailed(_("Reconciliation failed for {0}: {1}.").format(connection, failed))
	return outcome


def store(doc, outcome: dict) -> None:
	"""Keep the result on the connection. A PASS after a complete migration allows sync (D2).

	The side connection writes these values, so a job that read the connection row earlier
	never meets MariaDB error 1020 on it (phase 2).
	"""
	frappe.get_doc(
		{
			"doctype": "QuickBooks Sync Run",
			"connection": doc.name,
			"run_type": "Reconciliation",
			"step": "reconcile",
			"status": "Completed",
			"started_at": now_datetime(),
			"ended_at": now_datetime(),
			"detail": json.dumps(outcome, default=str),
		}
	).insert(ignore_permissions=True)
	values = {
		# The stored field uses the words that the form shows; the checks keep "PASS" and "FAIL".
		"last_reconciliation_result": "Pass" if outcome["result"] == "PASS" else "Fail",
		"last_reconciliation_on": now_datetime(),
		"reconciled": 1 if outcome["result"] == "PASS" and doc.migration_complete else 0,
	}
	doc.update(values)
	if frappe.flags.in_test:
		set_connection_values(doc.name, values)
	else:
		# The flags follow the result row: they are written only after this job commits it.
		frappe.db.after_commit.add(lambda: set_connection_values(doc.name, values))


def set_connection_values(name: str, values: dict) -> None:
	from quickbooks_integration.api import side_db

	table = frappe.qb.DocType("QuickBooks Connection")

	def operation(db):
		query = frappe.qb.update(table).where(table.name == name)
		for field, value in values.items():
			query = query.set(table[field], value)
		side_db.sql(db, query)

	side_db.run_committed(operation)
