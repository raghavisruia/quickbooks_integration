import frappe
from frappe.model.document import Document
from frappe.utils import cint


class QuickBooksSettings(Document):
	def validate(self):
		if cint(self.log_retention_days) < 1:
			frappe.throw(
				frappe._("Log retention must be at least 1 day, so enter a larger number."),
				title=frappe._("Invalid Retention"),
			)
		if cint(self.default_call_budget) < 1:
			frappe.throw(
				frappe._("The default call budget must be at least 1, so enter a larger number."),
				title=frappe._("Invalid Budget"),
			)


def get_settings() -> "QuickBooksSettings":
	return frappe.get_cached_doc("QuickBooks Settings")
