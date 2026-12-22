"""The insert and submit of a transaction document (D20, D25), out of base.py."""

import re

import frappe
from frappe import _, scrub
from frappe.utils import flt, fmt_money, getdate

from quickbooks_integration.engine.mapper import mark_inbound, ref_value
from quickbooks_integration.mappers.transactions.accounts import (
	ACCOUNT_LINE_ITEM,
	account_line_item,
	ledger_account,
	ledger_lookup,
)
from quickbooks_integration.mappers.transactions.base import *

# The date parts of a naming series (frappe.model.naming.parse_naming_series).
DATE_PARTS = {
	"YYYY": r"\d{4}",
	"YY": r"\d{2}",
	"MM": r"\d{2}",
	"DD": r"\d{2}",
	"WW": r"\d{2}",
	"JJJ": r"\d{3}",
}


def check_closed_period(doc) -> None:
	"""SPEC 6.3: a change in a closed ERPNext period goes to review. ERPNext refuses a posting on or
	before the company's frozen date, on or before the end of the last Period Closing Voucher, and
	in an Accounting Period that is closed for the doctype."""
	if doc.doctype in NO_LEDGER:
		return
	date = getdate(doc.get("posting_date"))
	frozen = frappe.get_cached_value("Company", doc.company, "accounts_frozen_till_date")
	closed_until = frappe.get_all(
		"Period Closing Voucher",
		filters={"company": doc.company, "docstatus": 1},
		pluck="period_end_date",
		order_by="period_end_date desc",
		limit=1,
	)
	closed = frappe.db.sql(
		"""select ap.name from `tabAccounting Period` ap join `tabClosed Document` cd on cd.parent = ap.name
		where ap.company = %s and ap.disabled = 0 and cd.closed = 1 and cd.document_type = %s
		and %s between ap.start_date and ap.end_date""",
		(doc.company, doc.doctype, date),
	)
	if (frozen and date <= getdate(frozen)) or (closed_until and date <= getdate(closed_until[0])) or closed:
		raise ReviewNeeded(
			CLOSED_PERIOD,
			_("The date {0} is in a closed ERPNext period, so the document cannot post.").format(date),
		)


def insert_name(doc, number: str | None) -> str | None:
	"""The name to insert with. An edit amends the cancelled document (D18), so Frappe gives the
	amended name; otherwise the QBO number, when it is free (D25)."""
	amend = frappe.flags.qbo_amend or {}
	if doc.doctype in amend:
		doc.amended_from = amend.pop(doc.doctype)
		return None
	return free_document_name(doc.doctype, number)


def free_document_name(doctype: str, number: str | None) -> str | None:
	"""D25: the QBO number when it is free, else the number with "-QB2", "-QB3", and so on. Frappe
	names an amendment "<name>-1", so a plain number suffix could clash with a later amendment."""
	if not number:
		return None
	if not frappe.db.exists(doctype, number) and not in_own_series(doctype, number):
		return number
	n = 2
	while frappe.db.exists(doctype, f"{number}-QB{n}"):
		n += 1
	return f"{number}-QB{n}"


def in_own_series(doctype: str, number: str) -> bool:
	"""True when an ERPNext naming series of the doctype can give this number. QuickBooks continues the
	number of the last invoice, so after an ERPNext invoice it offers the next number of the ERPNext
	series. As a name, that number would stop the next ERPNext document ("already exists")."""
	field = frappe.get_meta(doctype).get_field("naming_series")
	series = (field.options or "").split("\n") if field else []
	return any(re.fullmatch(series_pattern(option), number) for option in series if option.strip())


def series_pattern(series: str) -> str:
	"""The regular expression of the names that a naming series gives."""
	parts = []
	for part in series.strip().split("."):
		if part and not part.strip("#"):
			parts.append(r"\d+")
		elif part in DATE_PARTS:
			parts.append(DATE_PARTS[part])
		elif part.startswith("{") or part in ("FY", "ABBR", "fiscal_year"):
			parts.append(".+")
		else:
			parts.append(re.escape(part))
	# A series with no counter part gets one at its end.
	counter = "" if "#" in series else r"\d+"
	return "".join(parts) + counter


def qbo_fields(ctx, record: dict) -> dict:
	return {
		"qbo_connection": ctx.connection.name,
		"qbo_id": record["Id"],
		"qbo_doc_number": record.get("DocNumber"),
		"qbo_sync_status": "Synced",
	}


def decimals_reason(record: dict) -> str | None:
	"""The reason of a total that differs when the unit prices need more decimals than the site
	keeps (OI-9, the safety net of the sample). None when the decimals are not the cause."""
	from quickbooks_integration.setup.rate_precision import record_decimals, site_decimals

	needed, site = record_decimals(record), site_decimals()
	if needed <= site:
		return None
	return _(
		"The QuickBooks prices on this document need {0} decimals, and ERPNext keeps {1}. Set the decimals of the rates on the Move Data step, then try again."
	).format(needed, site)


def submit(
	doc_dict: dict,
	record: dict,
	qbo_total=None,
	total_field: str = "grand_total",
	sign: int = 1,
):
	"""Insert with the QBO number as the name (D25), compare the totals (D20), then submit."""
	from quickbooks_integration.engine.field_map import inbound_values

	# The inbound rows of the Field Map (D38).
	doc = frappe.get_doc(inbound_values(doc_dict["doctype"], doc_dict))
	check_closed_period(doc)
	mark_inbound(doc)
	from quickbooks_integration.integrations.taxjar import inbound
	from quickbooks_integration.mappers.transactions.retired_items import allow_retired_items

	with inbound(doc), allow_retired_items(doc):
		doc.insert(set_name=insert_name(doc, record.get("DocNumber")))
	if qbo_total is not None:
		erpnext_total = money(sign * flt(doc.get(total_field)))
		if abs(erpnext_total - money(qbo_total)) > 0.005:
			raise ReviewNeeded(
				TOTAL_MISMATCH,
				decimals_reason(record)
				or _(
					"The ERPNext total {0} differs from the QuickBooks total {1}, so post the document by hand."
				).format(
					fmt_money(erpnext_total, currency=doc.get("currency")),
					fmt_money(money(qbo_total), currency=doc.get("currency")),
				),
				erpnext_total=erpnext_total,
				# The Review page shows the amounts in the currency of the QuickBooks document.
				detail={"currency": doc.get("currency")} if doc.get("currency") else None,
			)
	if frappe.flags.qbo_draft:
		# A recurring template stays a draft, with its Auto Repeat (D29, migrate/recurring.py).
		return doc
	with inbound(doc), allow_retired_items(doc):
		doc.submit()
	return doc
