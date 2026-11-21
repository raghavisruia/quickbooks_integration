"""QBO CompanyCurrency to an enabled ERPNext Currency (SPEC 6.1)."""

import frappe
from frappe import _

from quickbooks_migrate_sync.engine.mapper import EXCLUDED, Outcome, upsert


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	code = record.get("Code")
	if not code or not frappe.db.exists("Currency", code):
		return Outcome(EXCLUDED, reason=_("ERPNext has no currency {0}.").format(code))
	return upsert("Currency", code, {"enabled": 1})
