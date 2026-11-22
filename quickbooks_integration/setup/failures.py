"""Stored job errors in plain words for the setup page (Phase 13, final UX pass).

`migrate.jobs.fail_runs` stores the sentence of a user error, and marks a fault in the code with
`FAULT_MARK`. These helpers turn a stored error into the text that the page shows.
"""

import re

import frappe
from frappe import _

from quickbooks_integration.migrate import jobs


def plain_error(error: str | None) -> str:
	"""The text of a stored job error for the page. `jobs.fail_runs` marks a fault in the code with
	FAULT_MARK: it reads as one plain sentence. Other text is a sentence for the user and shows as it
	is. An older row (before the mark) with a class name of an error keeps its sentence only for a
	known message class (round 3 of phase 13)."""
	error = (error or "").strip()
	if not error:
		return _("A job stopped.")
	fault = _("A job stopped because of a fault in the app. The Error Log has the details.")
	if error.startswith(jobs.FAULT_MARK.strip()):
		return fault
	# A class name has two words or more ("NameError"); a sentence such as "Error: Value missing"
	# or "Account: X" is the user's text.
	match = re.match(r"^([A-Z][A-Za-z]+(?:Error|Exception)):\s*(.*)$", error, re.S)
	if not match:
		return error
	kind, text = match.groups()
	known = (
		"ValidationError",
		"PermissionError",
		"QuickBooksAuthError",
		"QuickBooksAPIError",
		"QuickBooksReportBasisError",
		"FiscalYearError",
	)
	if kind in known and text.strip() and "[Errno" not in text:
		return text.strip()
	return fault


def plain_failure(error: str | None) -> str | None:
	"""A stored job error in plain words, for the browser (round 4 of phase 13)."""
	return plain_error(error) if error else None


def tax_failure(connection_name: str) -> str | None:
	"""The failure of the last tax load, in plain words. Only a later load clears it."""
	error = jobs.last_failure(connection_name, ("tax",), ("masters:TaxCode",))
	return plain_error(error) if error else None
