"""Region limits on the inbound side (SPEC 7.6, P8-S14)."""

from frappe import _

from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.review import send_to_review

IN_REVIEW = "In Review"


def region_limit(ctx, entity: str, record: dict, row) -> bool:
	"""P8-S14: an entity that QBO keeps only in other regions goes to review as a Region Limit."""
	from quickbooks_integration.regions.base import REGION_LIMIT, limited

	if not limited(ctx.connection, entity):
		return False
	if not (row and row.status == IN_REVIEW):
		summary = _(
			"The app posts a {0} only for a US QuickBooks company, so post this one in ERPNext by hand."
		).format(type_label(entity).lower())
		send_to_review(
			ctx.connection.name, entity, record["Id"], summary, 0, {"scope": "history"}, REGION_LIMIT
		)
		record_map.store(ctx.connection.name, entity, record, IN_REVIEW, reason=summary)
	return True
