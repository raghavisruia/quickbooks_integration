"""P10-S02: the Sync Monitor indexes, and the waiting-event index of the webhook events, of the record map on a site that has the table already.
A new site gets them from on_doctype_update at install."""


def execute():
	from quickbooks_integration.quickbooks_integration.doctype.quickbooks_record_map.quickbooks_record_map import (
		on_doctype_update,
	)

	on_doctype_update()
	from quickbooks_integration.quickbooks_integration.doctype.quickbooks_webhook_event.quickbooks_webhook_event import (
		on_doctype_update as event_indexes,
	)

	event_indexes()
