"""QBO Term to ERPNext Payment Terms Template (SPEC 6.1, P3-S06)."""

from frappe.utils import flt

from quickbooks_migrate_sync.engine.mapper import (
	UNCHANGED,
	Outcome,
	free_name,
	held_elsewhere,
	shared_by_name,
	upsert,
)


def inbound(ctx, record: dict, records: list[dict]) -> Outcome:
	"""A STANDARD term is due after DueDays. A DATE_DRIVEN term is due on DayOfMonthDue."""
	date_driven = record.get("Type") == "DATE_DRIVEN"
	row = {
		"invoice_portion": 100,
		"due_date_based_on": "Day(s) after the end of the invoice month"
		if date_driven
		else "Day(s) after invoice date",
		"credit_days": int(record.get("DayOfMonthDue") or 0)
		if date_driven
		else int(record.get("DueDays") or 0),
	}
	if flt(record.get("DiscountPercent")):
		row.update(
			{
				"discount_type": "Percentage",
				"discount": flt(record["DiscountPercent"]),
				"discount_validity_based_on": "Day(s) after invoice date",
				"discount_validity": int(record.get("DiscountDays") or 0),
			}
		)
	name = ctx.lookup("Term", record["Id"]) or shared_by_name(
		ctx, "Payment Terms Template", "template_name", record["Name"]
	)
	if held_elsewhere(ctx, "Payment Terms Template", name):
		# A shared template (D3) keeps the rows that the first realm gave it.
		return Outcome(UNCHANGED, "Payment Terms Template", name)
	# A linked template keeps its name. A new one must not take a name in use (path 2).
	title = name or free_name("Payment Terms Template", "template_name", record["Name"], record["Id"])
	return upsert("Payment Terms Template", name, {"template_name": title}, {"terms": [row]})
