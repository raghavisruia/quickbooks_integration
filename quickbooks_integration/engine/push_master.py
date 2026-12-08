"""The masters that a push sends first, out of push.py."""

import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from quickbooks_integration.api.errors import KIND_STALE_TOKEN, QuickBooksAPIError
from quickbooks_integration.engine import record_map
from quickbooks_integration.engine.outbound import (
	CANCEL,
	EXCLUDED,
	FAILED,
	QUEUED,
	SYNCED,
	TWO_WAY,
	mark_form,
	row_of,
	set_status,
)
from quickbooks_integration.engine.push import *
from quickbooks_integration.engine.push_status import (
	api_failure,
	check_close_date,
	check_totals,
	fail,
	kept,
	open_review,
)
from quickbooks_integration.mappers.outbound.refs import OutboundContext, OutboundReview


def ignored(doc) -> bool:
	"""The user kept the document out of QBO ("Ignore with a reason"); a system exclusion, such as
	two-way sync off, does not stop a document that needs it (phase 7 follow-up 4)."""
	return bool(
		frappe.db.exists(
			"QuickBooks Review Item",
			{
				"document_type": doc.doctype,
				"document_name": doc.name,
				"status": "Ignored",
				"direction": "Outbound",
			},
		)
	)


def push_master(connection, doctype: str, name: str) -> str | None:
	"""A transaction needs a party or an item that QBO does not have yet: send it first (P7-S16).
	An error stays on the master's own row too, then goes up to the transaction (rounds 2 and 3).
	A master that the user kept out of QBO stops the transaction."""
	from quickbooks_integration.mappers.outbound.refs import MISSING_MAPPING

	doc = frappe.get_doc(doctype, name)
	row = row_of(connection.name, doc)
	if row and row.status == EXCLUDED and ignored(doc):
		raise OutboundReview(
			MISSING_MAPPING,
			_("{0} {1} is kept out of QuickBooks, so the document cannot go.").format(_(doctype), name),
		)
	row = set_status(connection, doc, row, QUEUED, None)
	row.db_set("pending_operation", "create")
	try:
		return send(connection, doc, row)["Id"]
	except OutboundReview as e:
		open_review(connection, doc, row, e.category, e.summary, e.detail)
		raise
	except QuickBooksAPIError as e:
		api_failure(connection, doc, row, e)
		raise
	except Exception as e:
		from quickbooks_integration.api.errors import failure_reason

		fail(doc, row, failure_reason(e), retryable=False)
		raise
