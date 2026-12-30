"""TaxJar Integration, an optional app for US companies (D34, P7-S27, P7-S28).

When TaxJar is active for the company:
1. An inbound document keeps the QBO tax amount: TaxJar does not calculate it again (connection
   switch "taxjar_keep_qbo_tax", default on).
2. A document made in ERPNext gets its tax from TaxJar, and the push sends that amount to QBO as an
   override (D35). The push needs no code for this: it sends the ERPNext tax rows.
3. The connection switch "taxjar_file_inbound" (default off) controls if an inbound document also
   goes to TaxJar for filing, and if its cancel goes to TaxJar.

TaxJar decides each of these at its own hooks from its company scope (`company_scope`), and it has
no switch for one document. So while the inbound flow saves, submits, or cancels a document,
`inbound` gives TaxJar a copy of the scope with calculation or filing off, and puts the original
function back at the end. The change is for the whole process while it lasts: a web worker that
runs threads (gthread) would let another request of that worker see it for that time. The inbound
flow runs in jobs, which have one thread; a review action and the retry of the form badge run it
in a request. The TaxJar app is never imported at module level (SPEC 4.3 rule 12).
"""

import dataclasses
from contextlib import contextmanager

import frappe
from frappe.utils import cint

APP = "taxjar_integration"
MODULE = "taxjar_integration.taxjar_integration.taxjar_integration"
# The doctypes that TaxJar calculates or files.
TAXJAR_DOCTYPES = ("Sales Invoice", "Quotation", "Sales Order")


def installed() -> bool:
	return APP in frappe.get_installed_apps()


def scope_of(company: str | None):
	"""The TaxJar scope of the company, or None when TaxJar is not installed."""
	if not company or not installed():
		return None
	return frappe.get_module(MODULE).company_scope(company)


def calculates(company: str | None) -> bool:
	"""Whether TaxJar calculates the sales tax of new documents of the company."""
	scope = scope_of(company)
	return bool(scope and scope.calculates)


def connection_of(company: str | None):
	if not company:
		return None
	return frappe.db.get_value(
		"QuickBooks Connection",
		{"company": company},
		["name", "taxjar_keep_qbo_tax", "taxjar_file_inbound"],
		as_dict=True,
	)


@contextmanager
def inbound(doc):
	"""The scope of TaxJar while the inbound flow writes this document (D34 1 and 3)."""
	connection = connection_of(doc.get("company")) if doc.doctype in TAXJAR_DOCTYPES else None
	if not connection or not installed():
		yield
		return
	keep, file = cint(connection.taxjar_keep_qbo_tax), cint(connection.taxjar_file_inbound)
	if not keep and file:
		yield
		return
	module = frappe.get_module(MODULE)
	original = module.company_scope

	def inbound_scope(company, config=None):
		changes = {"calculates": False} if keep else {}
		if not file:
			changes.update({"files": False, "files_exports": False})
		return dataclasses.replace(original(company, config), **changes)

	module.company_scope = inbound_scope
	try:
		yield
	finally:
		module.company_scope = original
