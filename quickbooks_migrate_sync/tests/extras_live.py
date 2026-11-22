"""Run only the "extras" migration step (phase 9) on a connection that migrated before phase 9.
A development command for the screen check of phase 9; the migration runs the step itself.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.extras_live.run \\
      --kwargs "{'connection': 'QBC-0007'}"
"""

import frappe


def run(connection: str) -> dict:
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.migrate.extras import read_extras
	from quickbooks_migrate_sync.migrate.opening import opening_dates, run_step

	doc = frappe.get_doc("QuickBooks Connection", connection)
	data = {"opening_date": opening_dates(doc)[0], "extras": read_extras(QuickBooksClient(doc), doc)}
	run, _more = run_step(doc, data, "extras")
	# A command-line tool: the step runs outside a job, so the command commits it.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	return {"run": run.name, "created": run.records_created, "failed": run.records_failed}
