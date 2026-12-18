"""Pre-check before the move: stock that would go below zero in ERPNext (Part 3, section 9).

QBO lets an item sell stock it does not have; ERPNext never does (decision D5). When the history
of a company is copied, such a sale fails in the move, and its payment fails after it. This check
replays each item's QBO stock history in the order the move posts it (on one date, stock in before
stock out), and lists each item that goes below zero, before the move starts. The move stays
blocked until the user corrects these in QuickBooks, or moves balances only.
"""

from frappe.utils import add_days, flt

from quickbooks_integration.api.reports import inventory_report
from quickbooks_integration.migrate.opening_layers import read_detail_between

QTY_TOLERANCE = 1e-6


def shortages(client, history_start: str, end: str) -> list[dict]:
	"""Each item that goes below zero between the history start and `end`: name, date, document
	and lowest quantity. The opening quantity is QBO's quantity on the day before the history."""
	opening, names = inventory_report(client, add_days(history_start, -1))
	opening_by_name = {
		names.get(qbo_id): qty for qbo_id, (qty, _value) in opening.items() if names.get(qbo_id)
	}
	found = []
	for name, rows in read_detail_between(client, history_start, end).items():
		running = flt(opening_by_name.get(name))
		lowest, at = running, None
		for row in sorted(rows, key=lambda r: (r.get("Date") or "", -flt(r.get("Qty")))):
			running += flt(row.get("Qty"))
			if running < lowest - QTY_TOLERANCE:
				lowest, at = running, row
		if lowest < -QTY_TOLERANCE and at:
			found.append(
				{
					"item": name,
					"date": at.get("Date"),
					"document": f"{at.get('Transaction Type')} {at.get('Num') or ''}".strip(),
					"lowest": lowest,
				}
			)
	return found
