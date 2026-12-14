"""Server rules for the values of a connection that the browser must not set freely.

The form marks these fields read-only, but Frappe does not enforce read-only on the server.
A REST save goes through `validate`, so these checks run there.
"""

import frappe
from frappe import _
from frappe.utils import cint

# Fields that only the app's own steps change. A step sets `flags.qbo_step` before it saves.
# The profile fields come from the QuickBooks read. The path 2 currency check depends on them.
STEP_FIELDS = (
	"company",
	"company_path",
	"realm_id",
	"migration_complete",
	"reconciled",
	"tax_codes_loaded_on",
	"readiness_accepted",
	"readiness_report",
	"qbo_company_name",
	"country",
	"product_level",
	"home_currency",
	"multi_currency_enabled",
	"enabled_features",
)
# The sync state. The jobs write it with no new `modified`, so a form that is open during a poll
# sends old values: a save keeps the stored values instead of a refusal (phase 10 review).
SYNC_STATE_FIELDS = (
	"cdc_cursor",
	"two_way_enabled_on",
	"last_successful_poll",
	"last_reconciliation_result",
	"last_reconciliation_on",
	"setup_complete",
	"connected_on",
)
CHECK_FIELDS = ("migration_complete", "reconciled", "readiness_accepted", "multi_currency_enabled")
# The dates set the opening balances, so they are fixed after the migration starts.
DATE_FIELDS = ("cutover_date", "history_start_date")


def keep_sync_state(connection) -> None:
	"""A save outside the app's own steps keeps the stored sync state (the CDC cursor, the
	two-way date): a REST save or a stale form cannot move it (phase 10 review)."""
	if connection.flags.qbo_step or connection.is_new():
		return
	stored = frappe.db.get_value(
		connection.doctype, connection.name, list(SYNC_STATE_FIELDS), as_dict=True, for_update=True
	)
	connection.update(stored or {})


def check_step_fields(connection) -> None:
	"""Refuse a change to a step field that does not come through a wizard step."""
	if connection.flags.qbo_step:
		return
	if connection.is_new():
		# The form fills a Link named company from the user default. Only the Company step links one.
		connection.company = None
	before = None if connection.is_new() else connection.get_doc_before_save()
	for field in STEP_FIELDS:
		if _comparable(connection, field) != _comparable(before, field):
			frappe.throw(
				_("{0} changes only through the company setup, so use the matching step on the Connections page.").format(
					_(connection.meta.get_label(field))
				),
				title=_("Field Set by Setup"),
			)


def _comparable(doc, field: str):
	value = doc.get(field) if doc else None
	return cint(value) if field in CHECK_FIELDS else (str(value) if value else None)


def check_region_module(connection) -> None:
	"""SPEC 7.6: the region follows the QuickBooks country. The user can change it only to Generic."""
	from quickbooks_integration.regions import select_region_module

	if not connection.region_module or connection.region_module == "Generic":
		return
	if not connection.country:
		frappe.throw(
			_(
				"The QuickBooks company is not read yet, so read it on the Connect step of the company setup before you select a region."
			),
			title=_("Profile Missing"),
		)
	expected = select_region_module(connection.country)
	if connection.region_module != expected:
		frappe.throw(
			_("The QuickBooks country gives the region {0}, so select {0} or Generic.").format(expected),
			title=_("Wrong Region"),
		)


def migration_started(connection) -> bool:
	"""True when the migration wrote a document for this connection, or is complete."""
	return bool(
		cint(connection.migration_complete)
		or frappe.db.exists("QuickBooks Record Map", {"connection": connection.name})
	)


def check_dates_fixed(connection) -> None:
	if connection.is_new() or not migration_started(connection):
		return
	before = connection.get_doc_before_save()
	if any(_comparable(connection, f) != _comparable(before, f) for f in DATE_FIELDS):
		frappe.throw(
			_("The migration has started from the opening date, so the dates cannot change now."),
			title=_("Dates Fixed"),
		)


def check_mapping_links(connection) -> None:
	"""The opening account and the warehouse must be ledger records of the connection company."""
	for field, doctype in (("temporary_opening_account", "Account"), ("default_warehouse", "Warehouse")):
		value = connection.get(field)
		if not value:
			continue
		company, is_group = frappe.db.get_value(doctype, value, ["company", "is_group"]) or (None, None)
		if company != connection.company or cint(is_group):
			frappe.throw(
				_("{0} {1} is not a ledger of company {2}, so select one of that company.").format(
					_(doctype), value, connection.company or _("(none)")
				),
				title=_("Wrong Company"),
			)


def check_record_company(doctype: str, name: str | None, company: str | None, ledger: bool = False) -> None:
	"""A linked template or account must belong to the connection company."""
	if not name:
		return
	fields = ["company", "is_group"] if ledger else ["company"]
	values = frappe.db.get_value(doctype, name, fields, as_dict=True) or {}
	if values.get("company") != company or (ledger and cint(values.get("is_group"))):
		frappe.throw(
			_("{0} {1} does not belong to company {2}, so select one of that company.").format(
				_(doctype), name, company or _("(none)")
			),
			title=_("Wrong Company"),
		)
