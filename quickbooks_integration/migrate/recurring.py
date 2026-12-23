"""QBO recurring templates become draft documents with a disabled Auto Repeat (D29, P9-S02).

The record in a RecurringTransaction is the template of a transaction. The transaction mapper of
its entity builds the document, which stays a draft. The Auto Repeat of the draft copies the QBO
schedule and is disabled, so no document is made from it until the user enables it in the Final
Move step of the setup. A schedule that an Auto Repeat cannot hold goes to review.
"""

import frappe
from dateutil.relativedelta import relativedelta
from frappe import _
from frappe.utils import add_days, cint, getdate, today

from quickbooks_integration.api.errors import failure_reason
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.mapper import MapperContext
from quickbooks_integration.engine.monitor_types import type_label
from quickbooks_integration.engine.registry import registry
from quickbooks_integration.engine.review import send_to_review
from quickbooks_integration.migrate.opening_base import log_fault

ENTITY = "RecurringTransaction"
SUBMITTING = ("Payment", "BillPayment", "Transfer", "CreditCardPayment")
DAYS = {"Daily": 1, "Weekly": 7, "Fortnightly": 14}
MONTHS = {"Monthly": 1, "Quarterly": 3, "Half-yearly": 6, "Yearly": 12}
UNSUPPORTED_KEYS = ("DaysOfWeek", "WeekOfMonth", "DayOfWeek", "MaxOccurrences", "RemainingOccurrences")
# (QBO IntervalType, NumInterval): Auto Repeat frequency.
FREQUENCIES = {
	("Daily", 1): "Daily",
	("Weekly", 1): "Weekly",
	("Weekly", 2): "Fortnightly",
	("Monthly", 1): "Monthly",
	("Monthly", 3): "Quarterly",
	("Monthly", 6): "Half-yearly",
	("Monthly", 12): "Yearly",
	("Yearly", 1): "Yearly",
}


def run(ctx) -> list[str]:
	"""Make the draft and the Auto Repeat of each template. Return the names of the Auto Repeats."""
	mapper_ctx = MapperContext.for_connection(ctx.connection)
	made = []
	for wrapper in (ctx.data.get("extras") or {}).get("recurring") or []:
		entity, record = next(iter((k, v) for k, v in wrapper.items() if isinstance(v, dict)), (None, None))
		if not record:
			continue
		key = f"{entity}-{record['Id']}"
		row = record_map.find(ctx.connection.name, ENTITY, key)
		if not (record.get("RecurringInfo") or {}).get("Active", True) and not row:
			# QBO does not run an inactive template, so ERPNext gets none (round 2 of phase 9).
			record_map.store(
				ctx.connection.name,
				ENTITY,
				{**record, "Id": key},
				"Excluded",
				reason=_("The template is inactive in QuickBooks."),
			)
			continue
		if (row and row.status in ("In Review", "Excluded")) or record_map.posted(row):
			# An Excluded row is a template that the user ignored (round 1 of phase 9). A template whose
			# document was deleted posts again (OI-23).
			continue
		frappe.db.savepoint("qbo_recurring")
		try:
			name = post_template(mapper_ctx, entity, record)
			record_map.store(
				ctx.connection.name, ENTITY, {**record, "Id": key}, "Synced", "Auto Repeat", name
			)
			made.append(name)
		except Exception as e:
			# A fault of the app, not of the record, keeps its traceback (phase 10 review).
			log_fault(e)
			frappe.db.rollback(save_point="qbo_recurring")
			summary = _("The QuickBooks recurring template {0} could not come in: {1}").format(
				(record.get("RecurringInfo") or {}).get("Name") or key, failure_reason(e)[:300]
			)
			send_to_review(ctx.connection.name, ENTITY, key, summary, 0, {"scope": "recurring"})
			record_map.store(
				ctx.connection.name, ENTITY, {**record, "Id": key}, "In Review", reason=summary[:500]
			)
			counts = getattr(ctx, "counts", None)
			if counts is not None:
				counts["In Review"] = counts.get("In Review", 0) + 1
	return made


def post_template(ctx, entity: str, record: dict) -> str:
	info = record.get("RecurringInfo") or {}
	schedule = info.get("ScheduleInfo") or {}
	frequency = FREQUENCIES.get((schedule.get("IntervalType"), cint(schedule.get("NumInterval") or 1)))
	entry = registry.get(entity)
	# A schedule by weekday, by week of the month, or with a count of runs has no Auto Repeat form
	# (round 1 of phase 9).
	extra = [k for k in UNSUPPORTED_KEYS if schedule.get(k)]
	if entity in SUBMITTING:
		# These mappers submit by themselves, so a template of them cannot stay a draft (round 3).
		frappe.throw(
			_("The app posts a {0} at once, and a template must stay a draft, so set it up by hand.").format(
				type_label(entity).lower()
			),
			title=_("Template Not Supported"),
		)
	if not frequency or extra or not entry or entry.kind != "transaction":
		frappe.throw(
			_("The schedule {0} every {1} of a {2} has no Auto Repeat form, so set it up by hand.").format(
				schedule.get("IntervalType") or _("(none)"),
				schedule.get("NumInterval") or 1,
				type_label(entity).lower(),
			),
			title=_("Schedule Not Supported"),
		)
	start, day_fields = schedule_start(schedule, frequency)
	# The template has no date and no number; its own id must not match a real record.
	template = {**record, "Id": f"recurring-{record['Id']}", "TxnDate": today(), "DocNumber": None}
	from quickbooks_integration.engine.field_map import scope

	frappe.flags.qbo_draft = True
	try:
		with scope(ctx.connection.name, entity, template):
			result = frappe.get_attr(entry.module)(ctx, template)
	finally:
		frappe.flags.qbo_draft = False
	if isinstance(result, tuple) and result[1]:
		frappe.throw(
			_("The template makes two documents, and an Auto Repeat repeats one, so set it up by hand."),
			title=_("Schedule Not Supported"),
		)
	doc = result[0] if isinstance(result, tuple) else result
	if doc.docstatus != 0:
		# A mapper that submits on its own (a Transfer, for example) posted a real document; the
		# savepoint of the run takes it back (round 2 of phase 9).
		frappe.throw(
			_("The app posts a {0} at once, and a template must stay a draft, so set it up by hand.").format(
				type_label(entity).lower()
			),
			title=_("Schedule Not Supported"),
		)
	# The draft is a template, not a QBO record: no QBO keys and no sync status (round 1 of phase 9).
	doc.db_set({"qbo_id": None, "qbo_doc_number": None, "qbo_sync_status": None}, update_modified=False)
	repeat = frappe.get_doc(
		{
			"doctype": "Auto Repeat",
			"reference_doctype": doc.doctype,
			"reference_document": doc.name,
			"frequency": frequency,
			"start_date": start,
			"end_date": schedule.get("EndDate"),
			**day_fields,
			"disabled": 1,
		}
	)
	repeat.flags.ignore_permissions = True
	repeat.insert()
	# Outside tests the insert moves a past start date to today; one period before the first
	# document is the right start, so the step writes it after the insert.
	repeat.db_set("start_date", start, update_modified=False)
	return repeat.name


def schedule_start(schedule: dict, frequency: str) -> tuple:
	"""(start date, Auto Repeat day fields). Frappe counts the reference document as period 0, so
	the first document comes one period after the start date (round 2 of phase 9).

	A schedule by days starts one period before the QBO next date. A schedule by months runs on
	the QBO DayOfMonth (else the day of the next date); a day past the end of a short month is its
	last day. The first document is the first such day on or after the QBO next date: QBO can show
	a next date that is not on its DayOfMonth, and an Auto Repeat has one day for all documents
	(rounds 3 and 4 of phase 9)."""
	next_date = getdate(schedule.get("NextDate") or today())
	if frequency in DAYS:
		return add_days(next_date, -DAYS[frequency]), {}
	day = cint(schedule.get("DayOfMonth")) or next_date.day
	if not 1 <= day <= 31:
		# Phase 9 follow-up 2: a day out of range has no Auto Repeat form.
		frappe.throw(
			_("The schedule day {0} has no Auto Repeat form, so set it up by hand.").format(day),
			title=_("Schedule Not Supported"),
		)
	month = month_of(schedule.get("MonthOfYear")) if MONTHS[frequency] == 12 else None
	# Phase 9 follow-up 1: a yearly schedule that names its month runs in that month.
	first = next_date + relativedelta(day=day, **({"month": month} if month else {}))
	if first < next_date:
		first += relativedelta(months=MONTHS[frequency] if month else 1, day=day)
	return first + relativedelta(months=-MONTHS[frequency], day=day), {"repeat_on_day": day}


def month_of(value) -> int | None:
	"""The month of QBO MonthOfYear: a number, or the English name of the month."""
	if not value:
		return None
	if str(value).isdigit():
		return cint(value) if 1 <= cint(value) <= 12 else None
	names = (
		"january",
		"february",
		"march",
		"april",
		"may",
		"june",
		"july",
		"august",
		"september",
		"october",
		"november",
		"december",
	)
	name = str(value).strip().lower()
	return names.index(name) + 1 if name in names else None
