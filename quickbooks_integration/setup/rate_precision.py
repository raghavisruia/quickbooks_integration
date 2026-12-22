"""The decimals of unit prices (open item OI-9).

ERPNext rounds the rate of an item row to the precision of the field when it saves the document.
QuickBooks keeps unit prices with up to 10 decimals: a fuel price of 3.1032, a fee of 0.0026 a
gallon. With 2 decimals in ERPNext, the totals differ and the documents go to review.

For each QuickBooks line, the needed decimals are the smallest d for which
round(qty x round(unit price, d), 2) equals the line amount: the sum that ERPNext does. The
readiness check reads a sample of documents for this, and the item prices. Accept sets the rate
precision of the item tables with Property Setters. The amounts keep their precision.
"""

import frappe
from frappe import _
from frappe.model.meta import get_field_precision
from frappe.utils import cint, flt

KEY = "rate_precision"
MAX_DECIMALS = 9
# The item tables and the rate fields that get the precision. Amounts keep theirs.
TABLES = (
	"Sales Invoice Item",
	"Purchase Invoice Item",
	"Sales Order Item",
	"Purchase Order Item",
	"Delivery Note Item",
	"Purchase Receipt Item",
	"Quotation Item",
)
FIELDS = (
	"rate",
	"price_list_rate",
	"base_rate",
	"base_price_list_rate",
	"net_rate",
	"base_net_rate",
	"discount_amount",
)
# The sample: the newest and the oldest documents of each type.
SAMPLE = {"Invoice": 500, "Bill": 500, "SalesReceipt": 200, "CreditMemo": 200, "VendorCredit": 200}
LINE_DETAILS = ("SalesItemLineDetail", "ItemBasedExpenseLineDetail")
EXAMPLES = 5


# ------------------------------------------------------------ the rule


def price_decimals(price) -> int:
	"""The digits of a price with no quantity: the smallest d that keeps its value."""
	price = flt(price)
	for d in range(MAX_DECIMALS + 1):
		if abs(flt(price, d) - price) < 1e-9:
			return d
	return MAX_DECIMALS


def line_decimals(qty, price, amount) -> int | None:
	"""The smallest d for which ERPNext gives back the QuickBooks amount. None when no d does: the
	amount of that line is not qty x price, so the decimals do not explain it."""
	qty, price, amount = flt(qty) or 1, flt(price), flt(amount, 2)
	for d in range(MAX_DECIMALS + 1):
		if abs(flt(flt(price, d) * qty, 2) - amount) < 0.005:
			return d
	return None


def record_lines(record: dict):
	"""The item lines of a QuickBooks document, the lines of a bundle too: (qty, price, amount, name)."""
	lines = list(record.get("Line") or [])
	while lines:
		line = lines.pop(0)
		group = line.get("GroupLineDetail")
		if group:
			lines.extend(group.get("Line") or [])
			continue
		detail = line.get(line.get("DetailType") or "") or {}
		if line.get("DetailType") not in LINE_DETAILS or detail.get("UnitPrice") is None:
			continue
		item = (detail.get("ItemRef") or {}).get("name") or ""
		yield detail.get("Qty"), detail.get("UnitPrice"), line.get("Amount"), item


def record_decimals(record: dict) -> int:
	"""The decimals that the lines of one QuickBooks document need (the safety net of the move)."""
	found = [line_decimals(q, p, a) for q, p, a, _name in record_lines(record)]
	return max([d for d in found if d is not None] or [0])


# ------------------------------------------------------------ the site


def site_decimals() -> int:
	"""The rate precision that the site keeps: the lowest over the rate fields of the item tables."""
	found = []
	for doctype in TABLES:
		meta = frappe.get_meta(doctype)
		for fieldname in FIELDS:
			df = meta.get_field(fieldname)
			if df:
				found.append(cint(get_field_precision(df)))
	return min(found or [2])


# ------------------------------------------------------------ the readiness check


def read_sample(client) -> list[dict]:
	"""The newest and the oldest documents of each type, in one batch request. It only reads."""
	items = []
	for entity, size in SAMPLE.items():
		for order in ("desc", "asc"):
			query = f"select * from {entity} orderby TxnDate {order} maxresults {size}"
			items.append({"bId": f"{entity}:{order}", "Query": query})
	response = client.request(
		"POST", "batch", payload={"BatchItemRequest": items}, metered=True, entity="batch", idempotent=False
	)
	records, seen = [], set()
	for answer in response.get("BatchItemResponse") or []:
		entity = (answer.get("bId") or "").split(":")[0]
		for record in (answer.get("QueryResponse") or {}).get(entity) or []:
			if (entity, record.get("Id")) not in seen:
				seen.add((entity, record.get("Id")))
				records.append({**record, "_entity": entity})
	return records


def scan(documents: list[dict], items: list[dict]) -> dict:
	"""Pure: the decimals that the prices need, and each price with its decimals."""
	prices = []
	for record in documents:
		for qty, price, amount, name in record_lines(record):
			d = line_decimals(qty, price, amount)
			if d is not None:
				number = record.get("DocNumber") or record.get("Id")
				prices.append(
					{"d": d, "price": flt(price), "name": name, "doc": f"{record['_entity']} {number}"}
				)
	for item in items:
		for field in ("UnitPrice", "PurchaseCost"):
			if flt(item.get(field)):
				prices.append(
					{
						"d": price_decimals(item[field]),
						"price": flt(item[field]),
						"name": item.get("Name") or "",
					}
				)
	return {"decimals": max([p["d"] for p in prices] or [2]), "prices": prices}


def readiness_item(found: dict | None) -> dict | None:
	"""The readiness item, kept in the report: the decimals needed and the examples. None when no
	price needs more than 2 decimals. The row compares this with the site when it paints."""
	if not found or found["decimals"] <= 2:
		return None
	more = sorted((p for p in found["prices"] if p["d"] > 2), key=lambda p: -p["d"])
	return {
		"key": KEY,
		"severity": "action",
		"title": _("Unit prices with more decimals than ERPNext keeps"),
		"detail": "",
		"decimals": min(found["decimals"], MAX_DECIMALS),
		# How many prices need each number of decimals, not the prices: a sample has thousands.
		"counts": {str(d): sum(1 for p in more if p["d"] == d) for d in sorted({p["d"] for p in more})},
		"examples": more[:EXAMPLES],
		"count": 0,
		"names": [],
	}


def report_item(report: list[dict]) -> dict | None:
	return next((i for i in report if i.get("key") == KEY), None)


def short_count(item: dict, site: int) -> int:
	"""The prices of the sample that need more decimals than the site keeps."""
	return sum(n for d, n in (item.get("counts") or {}).items() if int(d) > site)


def is_open(item: dict | None, site: int | None = None) -> bool:
	return bool(item) and (site_decimals() if site is None else site) < item["decimals"]


# ------------------------------------------------------------ Accept


def accept(connection) -> dict:
	"""Set the rate precision of the item tables to the decimals of the report."""
	import json

	item = report_item(json.loads(connection.readiness_report or "[]"))
	if not item:
		frappe.throw(_("The check of your data found no prices that need more decimals."))
	if not frappe.has_permission("Property Setter", "create"):
		frappe.throw(
			_("Only a user who can customize forms can change the decimals of the rates."),
			frappe.PermissionError,
		)
	set_precision(item["decimals"])
	return {"decimals": site_decimals()}


def set_precision(decimals: int) -> None:
	"""Property Setters on the rate fields. A field with more decimals already keeps them."""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	decimals = min(cint(decimals), MAX_DECIMALS)
	for doctype in TABLES:
		meta = frappe.get_meta(doctype)
		for fieldname in FIELDS:
			df = meta.get_field(fieldname)
			if not df or cint(get_field_precision(df)) >= decimals:
				continue
			make_property_setter(
				doctype, fieldname, "precision", str(decimals), "Select", validate_fields_for_doctype=False
			)
		# The meta cache of a table updates on the save of its Property Setter (found on Apex).
		frappe.clear_cache(doctype=doctype)
