"""Check R1 Counts (SPEC 10, P3-S11).

For each entity: the QBO record count equals the record map rows with the status Synced,
In Review, or Excluded.
"""

import frappe

from quickbooks_migrate_sync.engine.record_map import DONE_STATUSES


def check_counts(connection_name: str, data: dict) -> dict:
	"""Compare the QBO lists in `data` with the record map rows. Return the rows and PASS or FAIL."""
	rows = []
	for entity, records in data.items():
		qbo_ids = {str(r["Id"]) for r in records}
		mapped = set(
			frappe.get_all(
				"QuickBooks Record Map",
				filters={
					"connection": connection_name,
					"qbo_entity": entity,
					"status": ("in", DONE_STATUSES),
				},
				pluck="qbo_id",
			)
		)
		rows.append(
			{
				"entity": entity,
				"qbo": len(qbo_ids),
				"erpnext": len(mapped & qbo_ids),
				"missing": sorted(qbo_ids - mapped)[:20],
				"ok": qbo_ids <= mapped,
			}
		)
	return {"check": "R1", "result": "PASS" if all(r["ok"] for r in rows) else "FAIL", "rows": rows}
