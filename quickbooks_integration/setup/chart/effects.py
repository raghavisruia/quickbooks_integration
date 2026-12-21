"""What the stored decisions of the chart review do to each account (design of 20 Dec 2026, OI-19)."""


def effects(plan: dict, key: str):
	for decision in plan["decisions"].values():
		yield decision.get(key)


def left_out(plan: dict) -> set:
	return {i for out in effects(plan, "out") if out for i in out}


def merged_away(plan: dict) -> set:
	return {i for merge in effects(plan, "merge") if merge for i in merge}


def merge_target(plan: dict, qbo_id: str) -> str | None:
	for merge in effects(plan, "merge"):
		if merge and qbo_id in merge:
			return merge[qbo_id]
	return None


def unused_turned_off(plan: dict) -> set:
	return {n for off in effects(plan, "off") if off for n in off}


def default_accounts(plan: dict) -> dict:
	out = {}
	for defaults in effects(plan, "defaults"):
		out.update(defaults or {})
	return out
