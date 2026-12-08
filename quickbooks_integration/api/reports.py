"""QBO report reader (SPEC 7.1): TrialBalance and InventoryValuationSummary.

A QBO report nests rows in sections. The reader flattens it to one row for each record with
an `id` (an account or an item) and the values of its columns.
"""

from frappe.utils import flt


def data_rows(report: dict) -> list[dict]:
	"""Every row that carries a record id, in report order. Section summaries are left out."""
	out = []

	def walk(rows):
		for row in rows or []:
			cols = row.get("ColData") or []
			if cols and cols[0].get("id"):
				out.append(
					{
						"id": cols[0]["id"],
						"name": cols[0].get("value"),
						"values": [c.get("value") for c in cols[1:]],
					}
				)
			walk((row.get("Rows") or {}).get("Row"))

	walk((report.get("Rows") or {}).get("Row"))
	return out


def trial_balance(client, start_date: str, end_date: str) -> dict:
	"""QBO account id to its balance (debit positive) as of `end_date`.

	Balance sheet accounts are cumulative. Income and expense accounts cover `start_date` to
	`end_date`, so with the fiscal year start they hold the year to date (D7).
	"""
	report = client.report("TrialBalance", {"start_date": start_date, "end_date": end_date})
	return {row["id"]: flt(row["values"][0]) - flt(row["values"][1]) for row in data_rows(report)}


def inventory_valuation(client, as_of: str) -> dict:
	"""QBO item id to (quantity, asset value) as of a date.

	VERIFY fact 7: the report takes a past date only as start_date and end_date together. A
	`report_date` alone gives today's values (docs/api-notes.md).
	"""
	return inventory_report(client, as_of)[0]


def inventory_report(client, as_of: str) -> tuple[dict, dict]:
	"""The values of `inventory_valuation`, and the QBO item id to its name, from one report call."""
	rows = data_rows(client.report("InventoryValuationSummary", {"start_date": as_of, "end_date": as_of}))
	values = {row["id"]: (flt(row["values"][1]), flt(row["values"][2])) for row in rows}
	return values, {row["id"]: row["name"] for row in rows if row.get("name")}


AGING_COLUMNS = {
	# The regions name some columns differently: "Num" (US), "No." (GB, AU), "#" (CA).
	"Date": "date",
	"Transaction Type": "type",
	"Num": "number",
	"No.": "number",
	"#": "number",
	"Customer": "party",
	"Vendor": "party",
	"Due Date": "due_date",
	"Amount": "amount",
	"Open Balance": "open_balance",
	# A realm with multi-currency adds these columns (verified on the CA sandbox).
	"Foreign Open Balance": "foreign_open_balance",
	"Currency": "currency",
	"Exchange Rate": "exchange_rate",
}


def aging_detail(client, report_name: str, as_of: str) -> list[dict]:
	"""The open transactions of AgedReceivableDetail or AgedPayableDetail as of a date.

	Each row has the transaction id and type, the party id, and the open balance on that date.
	A document paid after the date still shows its balance on the date (SPEC 7.5). The two
	reports order their columns differently, so the reader maps them by title.
	"""
	report = client.report(report_name, {"report_date": as_of})
	titles = [c.get("ColTitle") for c in (report.get("Columns") or {}).get("Column", [])]
	rows = []

	def walk(items):
		for item in items or []:
			cols = item.get("ColData")
			if cols and len(cols) == len(titles):
				row = {}
				for title, col in zip(titles, cols, strict=True):
					key = AGING_COLUMNS.get(title)
					if not key:
						continue
					row[key] = col.get("value")
					if key in ("type", "party"):
						row[f"{key}_id"] = col.get("id")
				if row.get("type_id"):
					row["open_balance"] = flt(row.get("open_balance"))
					for key in ("foreign_open_balance", "exchange_rate"):
						if row.get(key) not in (None, ""):
							row[key] = flt(row[key])
						else:
							row.pop(key, None)
					rows.append(row)
			walk((item.get("Rows") or {}).get("Row"))

	walk((report.get("Rows") or {}).get("Row"))
	return rows
