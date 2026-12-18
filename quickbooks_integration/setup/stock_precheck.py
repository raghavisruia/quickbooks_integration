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


HISTORY_ROWS = 30


def shortages(client, history_start: str, end: str) -> list[dict]:
	"""Each item that goes below zero between the history start and `end`. For each: the first
	day below zero and its document, the lowest quantity and its day, and the running history
	around them, for the Fix screen. The opening quantity is QBO's quantity on the day before the
	history."""
	opening, names = inventory_report(client, add_days(history_start, -1))
	opening_by_name = {
		names.get(qbo_id): qty for qbo_id, (qty, _value) in opening.items() if names.get(qbo_id)
	}
	found = []
	for name, rows in read_detail_between(client, history_start, end).items():
		found.extend(item_shortage(name, flt(opening_by_name.get(name)), rows))
	return found


def item_shortage(name: str, opening: float, rows: list[dict]) -> list[dict]:
	"""Pure: one row when the item goes below zero, else none."""
	running = opening
	lowest, at, first, first_index = running, None, None, None
	history = [{"date": None, "document": "Opening", "qty": None, "balance": opening}]
	for row in sorted(rows, key=lambda r: (r.get("Date") or "", -flt(r.get("Qty")))):
		running += flt(row.get("Qty"))
		history.append(
			{"date": row.get("Date"), "document": document_of(row), "qty": flt(row.get("Qty")), "balance": running}
		)
		if running < -QTY_TOLERANCE and first is None:
			first, first_index = row, len(history) - 1
		if running < lowest - QTY_TOLERANCE:
			lowest, at = running, row
	if not (lowest < -QTY_TOLERANCE and at):
		return []
	return [
		{
			"item": name,
			# The lowest point: the quantity that a fix on the first day must add.
			"date": at.get("Date"),
			"document": document_of(at),
			"lowest": lowest,
			"first_date": first.get("Date"),
			"first_document": document_of(first),
			"history": history_window(history, first_index),
		}
	]


def history_window(history: list[dict], first_index: int) -> list[dict]:
	"""The running history from two rows before the first day below zero, at most HISTORY_ROWS
	rows, so the report stays small. The lowest row is marked when it is in the window."""
	start = max(first_index - 2, 0)
	return history[start : start + HISTORY_ROWS]


def document_of(row: dict) -> str:
	return f"{row.get('Transaction Type')} {row.get('Num') or ''}".strip()
