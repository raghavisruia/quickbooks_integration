"""The log switch, the log retention and the call budget are now fields of each connection
(14 Dec 2026). The patch copies the values of the single QuickBooks Settings to each connection,
then deletes the DocType. It runs again safely."""

import frappe
from frappe.utils import cint

SETTINGS = "QuickBooks Settings"


def execute():
	values = dict(
		frappe.db.sql("select field, value from `tabSingles` where doctype = %s", SETTINGS)
	)
	update = {}
	if "enable_api_log" in values:
		update["enable_api_log"] = cint(values["enable_api_log"])
	if cint(values.get("log_retention_days")) > 0:
		update["log_retention_days"] = cint(values["log_retention_days"])
	if update:
		for name in frappe.get_all("QuickBooks Connection", pluck="name"):
			frappe.db.set_value("QuickBooks Connection", name, update, update_modified=False)
	# A connection with no budget gets the old default budget of the settings.
	budget = cint(values.get("default_call_budget"))
	if budget > 0:
		frappe.db.sql(
			"update `tabQuickBooks Connection` set monthly_call_budget = %s"
			" where ifnull(monthly_call_budget, 0) < 1",
			budget,
		)
	frappe.db.delete("Singles", {"doctype": SETTINGS})
	if frappe.db.exists("DocType", SETTINGS):
		frappe.delete_doc("DocType", SETTINGS, ignore_missing=True, force=True)
