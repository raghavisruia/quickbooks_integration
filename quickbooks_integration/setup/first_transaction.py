"""The date of the first transaction in QuickBooks, for the History step.

One batch request reads the oldest record of each transaction type: one query for each type,
sorted by `TxnDate`, one record each. The earliest date of the answers is the first transaction.
The request only reads. The cache keeps the answer for a day, so the step does not ask
QuickBooks again each time it opens.
"""

import frappe

from quickbooks_integration.api.query import BODY_KEYS
from quickbooks_integration.migrate.history_data import CDC_ENTITIES, HISTORY_ENTITIES

# Estimates and purchase orders do not post to the books, and InventoryAdjustment has no query
# (SPEC 5.4).
ENTITIES = tuple(e for e in HISTORY_ENTITIES if e not in ("Estimate", "PurchaseOrder", *CDC_ENTITIES))
CACHE_SECONDS = 24 * 60 * 60


def cache_key(connection_name: str) -> str:
	return f"quickbooks_first_transaction:{connection_name}"


def first_transaction(connection, client=None) -> dict:
	"""{"date": "YYYY-MM-DD", "entity": "Invoice"}, or {"date": None} with no transactions."""
	cached = frappe.cache.get_value(cache_key(connection.name))
	if cached:
		return cached
	from quickbooks_integration.api.client import QuickBooksClient

	try:
		result = oldest(client or QuickBooksClient(connection.name))
	except Exception:
		# The date is a help, not a step: with no sign-in or a refused read the row does not show.
		# The answer is not kept, so the next open of the step reads again.
		return {"date": None}
	frappe.cache.set_value(cache_key(connection.name), result, expires_in_sec=CACHE_SECONDS)
	return result


def oldest(client) -> dict:
	items = [
		{"bId": entity, "Query": f"select * from {entity} orderby TxnDate maxresults 1"}
		for entity in ENTITIES
	]
	response = client.request(
		"POST",
		"batch",
		payload={"BatchItemRequest": items},
		metered=True,
		entity="batch",
		idempotent=False,
	)
	best = {"date": None}
	for answer in response.get("BatchItemResponse") or []:
		entity = answer.get("bId")
		# A type that this company cannot read (a fault) does not stop the others.
		rows = (answer.get("QueryResponse") or {}).get(BODY_KEYS.get(entity, entity)) or []
		date = rows and rows[0].get("TxnDate")
		if date and (not best["date"] or date < best["date"]):
			best = {"date": date, "entity": entity}
	return best
