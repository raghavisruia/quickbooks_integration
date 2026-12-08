"""The stored reconciliation result of a connection is "Pass" or "Fail", as the form shows it.

Rows from before keep "PASS" or "FAIL". The columns compare without case, so the update matches
both spellings and runs again safely.
"""

import frappe


def execute():
	table = frappe.qb.DocType("QuickBooks Connection")
	for old, new in (("PASS", "Pass"), ("FAIL", "Fail")):
		frappe.qb.update(table).set(table.last_reconciliation_result, new).where(
			table.last_reconciliation_result == old
		).run()
