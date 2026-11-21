"""QBO query statements. The recorder and the app build them here, so a replay matches."""

from quickbooks_migrate_sync.api.constants import MAX_QUERY_RESULTS

# Entities whose query refuses an Active filter.
NO_ACTIVE_FILTER = (
	"CompanyCurrency",
	"CustomerType",
	"TaxAgency",
	"Preferences",
	"CompanyInfo",
	"ExchangeRate",
)


# QBO answers some entities under another key (docs/api-notes.md, phase 5).
BODY_KEYS = {"CreditCardPayment": "CreditCardPaymentTxn"}


def select_all(
	entity: str, start: int = 1, page_size: int = MAX_QUERY_RESULTS, include_inactive: bool = True
) -> str:
	"""One page of all records of an entity. Inactive list records need the Active filter."""
	where = ""
	if include_inactive and entity not in NO_ACTIVE_FILTER:
		where = " where Active in (true, false)"
	return f"select * from {entity}{where} startposition {start} maxresults {page_size}"


def count_all(entity: str, include_inactive: bool = True) -> str:
	where = ""
	if include_inactive and entity not in NO_ACTIVE_FILTER:
		where = " where Active in (true, false)"
	return f"select count(*) from {entity}{where}"


def query_all(client, entity: str) -> list[dict]:
	"""Read every record of an entity, page by page."""
	records = []
	start = 1
	while True:
		response = client.query(select_all(entity, start))
		page = (response.get("QueryResponse") or {}).get(entity) or []
		records.extend(page)
		if len(page) < MAX_QUERY_RESULTS:
			return records
		start += MAX_QUERY_RESULTS


def query_one(client, entity: str) -> dict | None:
	"""The single record of a singleton entity, such as Preferences."""
	response = client.query(f"select * from {entity}")
	rows = (response.get("QueryResponse") or {}).get(entity) or []
	return rows[0] if rows else None


def select_where(entity: str, where: str = "", start: int = 1, page_size: int = MAX_QUERY_RESULTS) -> str:
	"""One page of a transaction entity. Transactions refuse the Active filter of list entities."""
	clause = f" where {where}" if where else ""
	return f"select * from {entity}{clause} startposition {start} maxresults {page_size}"


def query_where(client, entity: str, where: str = "") -> list[dict]:
	"""Read every record of a transaction entity that matches `where`, page by page."""
	records = []
	start = 1
	while True:
		response = client.query(select_where(entity, where, start))
		page = (response.get("QueryResponse") or {}).get(BODY_KEYS.get(entity, entity)) or []
		records.extend(page)
		if len(page) < MAX_QUERY_RESULTS:
			return records
		start += MAX_QUERY_RESULTS
