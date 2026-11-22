"""Change data capture (SPEC 5.3, D15): the records of a list of entities changed since a time.

CDC returns full records, and a delete as {"status": "Deleted", "Id": ...}. It returns 1,000
objects at most and has no paging, so a full response is read again from the newest change time
in it. It looks back 30 days at most: an older cursor reads with queries by
`MetaData.LastUpdatedTime` instead, and the caller shows a warning (SPEC 7.4 step 10).
"""

import zoneinfo
from datetime import datetime, timedelta

from frappe.utils import add_days, get_datetime, get_system_timezone, now_datetime

from quickbooks_integration.api.query import BODY_KEYS, query_where

CDC_MAX_OBJECTS = 1000
CDC_LOOKBACK_DAYS = 30


def cursor_too_old(since) -> bool:
	return get_datetime(since) < add_days(now_datetime(), -CDC_LOOKBACK_DAYS + 1)


def read_changes(client, entities: list[str], since: str) -> tuple[dict, str]:
	"""({entity: [records]}, server time of the first response). A record with "status": "Deleted"
	is a delete. The server time is the next cursor, so no change between two polls is lost. A
	response that holds 1,000 objects is cut off; then each entity is read again on its own, from
	its own newest time, because QBO may cut an entity to no rows at all."""
	response = client.cdc(entities, since)
	server_time = response.get("time")
	changes, count = rows_of(response, entities)
	if count < CDC_MAX_OBJECTS:
		return dedupe(changes), server_time
	for entity in entities:
		entity_since = newest(changes.get(entity)) or since
		while True:
			more, more_count = rows_of(client.cdc([entity], entity_since), [entity])
			changes.setdefault(entity, []).extend(more.get(entity) or [])
			after = newest(more.get(entity))
			if more_count >= CDC_MAX_OBJECTS and (not after or aware(after) <= aware(entity_since)):
				# 1,000 changes with one time cannot move the time on, and the cursor moves past
				# them: a query reads every record of the entity changed since then (phase 10).
				# The query is inclusive: the rows at that time past the first 1,000 are the ones to
				# read (round 3). A query gives no deletes, so a CDC read after that time adds them.
				queried, _now = read_by_query(client, [entity], entity_since, inclusive=True)
				changes[entity].extend(queried.get(entity) or [])
				changes[entity].extend(read_deletes(client, entity, one_second_after(entity_since)))
				break
			if more_count < CDC_MAX_OBJECTS:
				break
			entity_since = after
	return dedupe(changes), server_time


def read_deletes(client, entity: str, since: str) -> list[dict]:
	"""The deletes of one entity from a time on, page by page: a full answer is read again from its
	newest change time (phase 10 follow-up 1). A full page with one time cannot move on, so the
	read stops there; that needs more than 1,000 changes of one entity in one second."""
	deletes = []
	while True:
		page, count = rows_of(client.cdc([entity], since), [entity])
		rows = page.get(entity) or []
		deletes.extend(r for r in rows if r.get("status") == "Deleted")
		after = newest(rows)
		if count < CDC_MAX_OBJECTS or not after or aware(after) <= aware(since):
			return deletes
		since = after


def rows_of(response: dict, entities: list[str]) -> tuple[dict, int]:
	changes, count = {}, 0
	for block in response.get("CDCResponse") or []:
		for query in block.get("QueryResponse") or []:
			for entity in entities:
				rows = query.get(BODY_KEYS.get(entity, entity)) or []
				changes.setdefault(entity, []).extend(rows)
				count += len(rows)
	return changes, count


def newest(rows: list | None) -> str | None:
	"""The newest LastUpdatedTime of the rows. The times have offsets, so they compare as datetimes."""
	result = None
	for row in rows or []:
		result = later(result, (row.get("MetaData") or {}).get("LastUpdatedTime"))
	return result


def aware(value: str):
	"""A QBO time with its offset as an aware datetime."""
	return datetime.fromisoformat(value.replace("Z", "+00:00"))


def later(current: str | None, value: str | None) -> str | None:
	if not value:
		return current
	return value if not current or aware(value) > aware(current) else current


def one_second_after(value: str) -> str:
	return (aware(value) + timedelta(seconds=1)).isoformat()


def read_by_query(client, entities: list[str], since: str, inclusive: bool = False) -> tuple[dict, str]:
	"""The fallback for a cursor older than the CDC look-back: one query for each entity. `since`
	is a QBO time with its offset. A list entity needs `Active IN (true, false)`, or the query
	leaves out the records that QBO deactivated (SPEC 5.2); a transaction refuses that filter."""
	from quickbooks_integration.engine.registry import registry

	# The next cursor is the time before the queries, so a change during them is read again
	# (phase 10 review).
	now = now_datetime().replace(tzinfo=zoneinfo.ZoneInfo(get_system_timezone()), microsecond=0)
	changes = {}
	for entity in entities:
		where = f"MetaData.LastUpdatedTime {'>=' if inclusive else '>'} '{since}'"
		if registry.get(entity).kind == "master":
			where = f"Active IN (true, false) and {where}"
		changes[entity] = query_where(client, entity, where)
	# The cursor has the offset of the system time zone, as the CDC server time has.
	return changes, now.isoformat()


def dedupe(changes: dict) -> dict:
	"""Keep the newest version of each record: a re-read can return a record twice."""
	result = {}
	for entity, rows in changes.items():
		newest = {}
		for row in rows:
			current = newest.get(row["Id"])
			updated = (row.get("MetaData") or {}).get("LastUpdatedTime")
			before = (current.get("MetaData") or {}).get("LastUpdatedTime") if current else None
			if not current or later(before, updated) == updated:
				newest[row["Id"]] = row
		result[entity] = list(newest.values())
	return result
