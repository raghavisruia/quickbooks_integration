"""The QBO data of the opening steps (SPEC 7.5 steps 5 to 8). The recorder reads the same.

All balances are as of the opening date. The trial balance and the inventory valuation come
from reports. The open receivables and payables come from the aged detail reports as of the
opening date, so a document that was open then and paid later still has its balance on that
date (SPEC 7.5). The invoices and bills of those rows are read for their lines.
"""

from quickbooks_migrate_sync.api.query import query_where
from quickbooks_migrate_sync.api.reports import aging_detail, inventory_valuation, trial_balance


def read_opening(client, opening_date: str, year_start: str) -> dict:
	receivable = aging_detail(client, "AgedReceivableDetail", opening_date)
	payable = aging_detail(client, "AgedPayableDetail", opening_date)
	return {
		"opening_date": opening_date,
		"year_start": year_start,
		"trial_balance": trial_balance(client, year_start, opening_date),
		"inventory": inventory_valuation(client, opening_date),
		"receivable": receivable,
		"payable": payable,
		"invoices": by_ids(client, "Invoice", [r["type_id"] for r in receivable if r["type"] == "Invoice"]),
		"bills": by_ids(client, "Bill", [r["type_id"] for r in payable if r["type"] == "Bill"]),
		"journal_entries": query_where(client, "JournalEntry", f"TxnDate <= '{opening_date}'"),
	}


def by_ids(client, entity: str, ids: list[str]) -> list[dict]:
	"""The records with these ids, in batches of 100 ids for each query."""
	records = []
	for start in range(0, len(ids), 100):
		quoted = ", ".join(f"'{i}'" for i in ids[start : start + 100])
		records += query_where(client, entity, f"Id in ({quoted})")
	return records


def read_migration(client, connection) -> dict:
	"""The opening data, and the history data when the connection has a history start date (D5)."""
	from frappe.utils import now_datetime, today

	from quickbooks_migrate_sync.migrate.history_data import read_history
	from quickbooks_migrate_sync.migrate.opening import opening_dates

	opening_date, year_start = opening_dates(connection)
	# D6: live sync continues from the last imported change, so the first CDC cursor is this time.
	read_at = str(now_datetime())
	data = read_opening(client, opening_date, year_start)
	data["read_at"] = read_at
	if connection.history_start_date:
		data["history"] = read_history(client, opening_date, today(), today_year_start(connection))
		data["history"]["started_at"] = str(now_datetime())
	from quickbooks_migrate_sync.migrate.extras import read_extras

	data["extras"] = read_extras(client, connection)
	return data


def today_year_start(connection) -> str:
	from erpnext.accounts.utils import get_fiscal_year
	from frappe.utils import today

	return str(get_fiscal_year(today(), company=connection.company)[1])
