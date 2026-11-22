"""The Final Move step of the setup (D29, P9-S03).

The migration makes each QBO recurring template a draft document with a disabled Auto Repeat. At
the final move to ERPNext, the step lists those Auto Repeat records, and the user enables the ones
that ERPNext must run from now on. QBO still runs its own templates until the user stops them.
"""

import frappe
from frappe import _

ENTITY = "RecurringTransaction"


def repeat_names(connection_name: str) -> list[str]:
	return frappe.get_all(
		"QuickBooks Record Map",
		filters={
			"connection": connection_name,
			"qbo_entity": ENTITY,
			"document_type": "Auto Repeat",
			"status": "Synced",
		},
		pluck="document_name",
	)


def final_state(connection) -> dict:
	names = repeat_names(connection.name)
	rows = frappe.get_all(
		"Auto Repeat",
		filters={"name": ("in", names or [""])},
		fields=[
			"name",
			"reference_doctype",
			"reference_document",
			"frequency",
			"start_date",
			"disabled",
			"status",
		],
		order_by="reference_doctype asc, reference_document asc",
	)
	# One read for each document type, with the user's permission: a draft that the user cannot
	# read shows no title or total. A Journal Entry has no grand_total (round 3 of phase 9).
	details = {}
	for doctype in {row.reference_doctype for row in rows}:
		if not frappe.has_permission(doctype, "read"):
			# get_list refuses the whole document type; the rows still show (round 4 of phase 9).
			continue
		meta = frappe.get_meta(doctype)
		total = next((f for f in ("grand_total", "total_debit") if meta.has_field(f)), None)
		# The party name stands in for a missing title, so the Go live step shows a name, not an ID.
		party = next((f for f in ("supplier_name", "customer_name") if meta.has_field(f)), None)
		fields = ["name"] + [f for f in ("title", party, total) if f and (f == total or meta.has_field(f))]
		docs = [row.reference_document for row in rows if row.reference_doctype == doctype]
		for found in frappe.get_list(doctype, filters={"name": ("in", docs)}, fields=fields):
			title = found.get("title") or (found.get(party) if party else None)
			details[(doctype, found.name)] = (title, found.get(total) if total else None)
	shown = []
	for row in rows:
		title, amount = details.get((row.reference_doctype, row.reference_document), (None, None))
		row["title"], row["total"] = title or row.reference_document, amount
		shown.append(row)
	return {"auto_repeats": shown, "mode": connection.mode}


def enable(connection, names: list[str]) -> dict:
	"""Enable the selected Auto Repeat records of this connection. The first document comes on
	the QBO next date, or on the next date of the schedule after today (round 2 of phase 9)."""
	own = set(repeat_names(connection.name))
	foreign = [n for n in names if not isinstance(n, str) or n not in own]
	if foreign:
		frappe.throw(
			_("{0} is not a recurring template of this connection, so select another one.").format(
				foreign[0]
			),
			title=_("Unknown Auto Repeat"),
		)
	docs = [frappe.get_doc("Auto Repeat", name) for name in names]
	# Each permission first, so a refusal changes nothing (rule 4.3.2).
	for doc in docs:
		doc.check_permission("write")
	enabled = 0
	for doc in docs:
		if not doc.disabled:
			continue
		# The start date stays one period before the QBO next date: Frappe moves the next date past
		# today by the schedule, so no document comes for a past date (round 2 of phase 9).
		doc.disabled = 0
		doc.save()
		enabled += 1
	return {"enabled": enabled, **final_state(connection)}
