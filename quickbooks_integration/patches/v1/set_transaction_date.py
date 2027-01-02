import frappe

from quickbooks_integration.quickbooks_integration.doctype.quickbooks_record_map.quickbooks_record_map import DATE_FIELDS


def execute():
	"""Give each record map row the date of its document, for the Transaction Date column and filter of
	the Activity page. One update for each document type; a master has no date."""
	for (doctype,) in frappe.db.sql("select distinct document_type from `tabQuickBooks Record Map` where document_name is not null"):
		if not doctype or not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		field = next((f for f in DATE_FIELDS if meta.has_field(f)), None)
		if not field:
			continue
		frappe.db.sql(
			f"""update `tabQuickBooks Record Map` m join `tab{doctype}` d on d.name = m.document_name
			set m.transaction_date = d.`{field}` where m.document_type = %s""",
			doctype,
		)
