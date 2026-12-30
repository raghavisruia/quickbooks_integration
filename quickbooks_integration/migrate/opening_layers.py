"""The FIFO layers of the opening stock (OI-1, decided 18 December 2026).

QBO reports only the total quantity and value of an item. Its InventoryValuationDetail report
lists each stock movement, so the layers that remain on the opening date follow from a FIFO
replay of that report. The app opens an item with its layers only when they add up to the
summary report. Otherwise the item opens at one average rate, as before.
"""

from frappe.utils import flt

# The detail report starts at the first stock movement of the company.
FIRST_DATE = "1900-01-01"
# QBO rounds each value to cents, so the sum of the layers may differ by a few cents.
VALUE_TOLERANCE = 0.05
QTY_TOLERANCE = 1e-6


def read_detail(client, opening_date: str) -> dict[str, list[dict]]:
	"""Item name to its detail rows, in report order, up to the opening date."""
	return read_detail_between(client, FIRST_DATE, opening_date)


def read_detail_between(client, start: str, end: str) -> dict[str, list[dict]]:
	"""Item name to its detail rows from `start` to `end`, in report order. TxnId is the QBO ID of
	the row's transaction."""
	report = client.report("InventoryValuationDetail", {"start_date": start, "end_date": end})
	titles = [c.get("ColTitle") for c in (report.get("Columns") or {}).get("Column", [])]
	by_item: dict[str, list[dict]] = {}

	def walk(rows, item=None):
		for row in rows or []:
			header = ((row.get("Header") or {}).get("ColData") or [{}])[0].get("value")
			cols = row.get("ColData")
			if cols and row.get("type") != "Section":
				cells = dict(zip(titles, cols, strict=False))
				values = {title: cell.get("value") for title, cell in cells.items()}
				values["TxnId"] = (cells.get("Transaction Type") or {}).get("id")
				name = values.get("Product/Service") or item
				if name and values.get("Transaction Type"):
					by_item.setdefault(name, []).append(values)
			walk((row.get("Rows") or {}).get("Row"), header or item)

	walk((report.get("Rows") or {}).get("Row"))
	return by_item


def replay(rows: list[dict]) -> tuple[list[list], float]:
	"""FIFO replay of one item's detail rows. Returns the open layers [date, qty, rate] and the
	quantity that is still short. The rules follow QBO's behaviour from the sandbox tests:
	stock out takes the oldest layers; a shortage is filled by the next stock in; the zero
	quantity correction row of the same vendor credit is skipped."""
	layers: list[list] = []
	short = 0.0
	previous = None
	for row in rows:
		qty = flt(row.get("Qty"))
		cost = flt(row.get("Inventory Cost"))
		same_document = previous is not None and _key(previous) == _key(row)
		previous = row
		if not qty:
			if same_document:
				continue
			if cost and layers:
				layers[-1][2] += cost / layers[-1][1]
			continue
		if qty > 0:
			rate = cost / qty if qty else flt(row.get("Rate"))
			fill = min(short, qty)
			short -= fill
			qty -= fill
			if qty > QTY_TOLERANCE:
				layers.append([row.get("Date"), qty, rate])
			continue
		need = -qty
		while need > QTY_TOLERANCE and layers:
			take = min(need, layers[0][1])
			layers[0][1] -= take
			need -= take
			if layers[0][1] <= QTY_TOLERANCE:
				layers.pop(0)
		short += max(need, 0.0)
	return layers, short


def _key(row: dict) -> tuple:
	return (row.get("Transaction Type"), row.get("Date"), row.get("Num"))


def opening_layers(client, opening_date: str, summary: dict, names: dict) -> tuple[dict, dict]:
	"""QBO item id to its open layers, for each item whose layers add up to the summary. The
	second value names the items that keep one average rate, with the reason."""
	detail = read_detail(client, opening_date)
	layers_by_id: dict[str, list] = {}
	issues: dict[str, str] = {}
	for qbo_id, (qty, value) in summary.items():
		if qty <= 0:
			continue
		rows = detail.get(names.get(qbo_id) or "")
		if not rows:
			issues[qbo_id] = "no detail rows"
			continue
		layers, short = replay(rows)
		total_qty = sum(layer[1] for layer in layers)
		total_value = sum(layer[1] * layer[2] for layer in layers)
		if short > QTY_TOLERANCE or abs(total_qty - qty) > QTY_TOLERANCE:
			issues[qbo_id] = f"layers give {total_qty:g} units, QBO has {qty:g}"
			continue
		if abs(total_value - value) > VALUE_TOLERANCE:
			issues[qbo_id] = f"layers give {total_value:.2f}, QBO has {value:.2f}"
			continue
		# The newest layer takes the rounding, so the layers equal the QBO value exactly.
		layers[-1][2] += (value - total_value) / layers[-1][1]
		layers_by_id[qbo_id] = layers
	return layers_by_id, issues
