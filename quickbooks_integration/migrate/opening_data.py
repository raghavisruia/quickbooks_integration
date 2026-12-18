"""The QBO data of the opening steps (SPEC 7.5 steps 5 to 8). The recorder reads the same.

All balances are as of the opening date. The trial balance and the inventory valuation come
from reports. The open receivables and payables come from the aged detail reports as of the
opening date, so a document that was open then and paid later still has its balance on that
date (SPEC 7.5). The invoices and bills of those rows are read for their lines.
"""

from quickbooks_integration.api.query import select_where
from quickbooks_integration.api.reports import aging_detail, inventory_report, trial_balance


def read_opening(client, opening_date: str, year_start: str) -> dict:
	from quickbooks_integration.api.batch import query_many

	receivable = aging_detail(client, "AgedReceivableDetail", opening_date)
	payable = aging_detail(client, "AgedPayableDetail", opening_date)
	# The invoices, the bills, and the journals in batch requests (P10-S01).
	specs = {
		**id_specs("invoices", "Invoice", [r["type_id"] for r in receivable if r["type"] == "Invoice"]),
		**id_specs("bills", "Bill", [r["type_id"] for r in payable if r["type"] == "Bill"]),
		("journal_entries", 0): (
			"JournalEntry",
			lambda start: select_where("JournalEntry", f"TxnDate <= '{opening_date}'", start),
		),
	}
	found = query_many(client, specs)
	# The same call order as before: the trial balance, then the inventory report.
	balances = trial_balance(client, year_start, opening_date)
	inventory, item_names = inventory_report(client, opening_date)
	layers, layer_issues = read_layers(client, opening_date, inventory, item_names)
	return {
		"opening_date": opening_date,
		"year_start": year_start,
		"trial_balance": balances,
		"inventory": inventory,
		# The names of the report rows: a stock row in review names its item, not its QBO id.
		"inventory_names": item_names,
		# OI-1: the FIFO layers of each item that adds up to the summary, as [date, qty, rate].
		"inventory_layers": layers,
		"inventory_layer_issues": layer_issues,
		"receivable": receivable,
		"payable": payable,
		**{
			name: [r for (key, _n), rows in found.items() if key == name for r in rows]
			for name in ("invoices", "bills", "journal_entries")
		},
	}


def read_layers(client, opening_date: str, inventory: dict, item_names: dict) -> tuple[dict, dict]:
	"""The open FIFO layers (OI-1). A company without stock reads nothing. If the detail report
	cannot be read, every item keeps one average rate, and the reason is kept for the log."""
	if not any(qty > 0 for qty, _value in inventory.values()):
		return {}, {}
	from quickbooks_integration.migrate.opening_layers import opening_layers

	try:
		return opening_layers(client, opening_date, inventory, item_names)
	except Exception as error:
		return {}, {"*": f"detail report not read: {str(error)[:120]}"}


def id_specs(name: str, entity: str, ids: list[str]) -> dict:
	"""One query for each 100 ids."""
	specs = {}
	for n, start in enumerate(range(0, len(ids), 100)):
		where = "Id in ({})".format(", ".join(f"'{i}'" for i in ids[start : start + 100]))
		specs[(name, n)] = (entity, lambda page, where=where: select_where(entity, where, page))
	return specs


def read_migration(client, connection) -> dict:
	"""The opening data, and the history data when the connection has a history start date (D5)."""
	from frappe.utils import now_datetime, today

	from quickbooks_integration.migrate.history_data import read_history
	from quickbooks_integration.migrate.opening import opening_dates

	opening_date, year_start = opening_dates(connection)
	# D6: live sync continues from the last imported change, so the first CDC cursor is this time.
	read_at = str(now_datetime())
	data = read_opening(client, opening_date, year_start)
	data["read_at"] = read_at
	if connection.history_start_date:
		data["history"] = read_history(client, opening_date, today(), today_year_start(connection))
		data["history"]["started_at"] = str(now_datetime())
	from quickbooks_integration.migrate.extras import read_extras

	data["extras"] = read_extras(client, connection)
	return data


def today_year_start(connection) -> str:
	from erpnext.accounts.utils import get_fiscal_year
	from frappe.utils import today

	return str(get_fiscal_year(today(), company=connection.company)[1])
