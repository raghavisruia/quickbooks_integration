"""The match step of path 2 (D37, P3-S08).

The step pairs QBO accounts, customers, suppliers, and items with ERPNext records of the
same exact name, shows the pairs, and on acceptance stores them as record map rows. The
masters step then skips each paired record and creates only the records with no pair.
"""

import frappe
from frappe import _

from quickbooks_migrate_sync.engine import record_map

MATCHERS = {
	# entity: (doctype, ERPNext name field, QBO name key, company field or None)
	"Account": ("Account", "account_name", "Name", "company"),
	"Customer": ("Customer", "customer_name", "DisplayName", None),
	"Vendor": ("Supplier", "supplier_name", "DisplayName", None),
	"Item": ("Item", "item_name", "Name", None),
}


def find_pairs(connection, data: dict) -> list[dict]:
	"""Each QBO record with exactly one ERPNext record of the same name and no record map row yet."""
	pairs = []
	for entity, (doctype, field, key, company_field) in MATCHERS.items():
		records = [
			r for r in data.get(entity, []) if r.get(key) and r.get("Type") not in ("Category", "Group")
		]
		# A name that occurs twice in QBO cannot pair with one ERPNext record.
		counts = {}
		for r in records:
			counts[r[key]] = counts.get(r[key], 0) + 1
		records = [r for r in records if counts[r[key]] == 1]
		names = [r[key] for r in records]
		if not names:
			continue
		filters = {field: ("in", names)}
		if company_field:
			filters[company_field] = connection.company
		found = {}
		for row in frappe.get_all(doctype, filters=filters, fields=["name", field]):
			found.setdefault(row[field], []).append(row.name)
		for record in records:
			matches = found.get(record[key], [])
			if entity == "Account":
				matches = same_kind_accounts(matches, record, data.get("Account", []))
			# A document that another record of the connection holds is not a pair.
			if (
				len(matches) == 1
				and not record_map.find(connection.name, entity, record["Id"])
				and not held(connection, doctype, matches[0])
			):
				pairs.append(
					{
						"entity": entity,
						"qbo_id": record["Id"],
						"qbo_name": record[key],
						"doctype": doctype,
						"name": matches[0],
						# The fields the record map row keeps, so acceptance needs no new read.
						"record": {k: record.get(k) for k in ("Id", "SyncToken", "MetaData")},
					}
				)
	return pairs


def accept_pairs(connection, stored: list[dict], keys: list[dict]) -> int:
	"""Store the chosen pairs. Each key must name a stored pair that is still valid."""
	by_key = {(p["entity"], str(p["qbo_id"])): p for p in stored}
	accepted = 0
	for key in keys:
		pair = by_key.get((key.get("entity"), str(key.get("qbo_id"))))
		if not pair or not still_valid(connection, pair):
			frappe.throw(
				_("{0} {1} is no longer a pair, so find the matches again.").format(
					key.get("entity"), (pair or {}).get("qbo_name") or key.get("qbo_id")
				),
				title=_("Pair Changed"),
			)
		# An empty sync token: the next masters run visits the pair once to link it (for an
		# item, this company's Item Default), and then the row is current.
		record_map.store(
			connection.name,
			pair["entity"],
			{**pair["record"], "SyncToken": ""},
			"Synced",
			pair["doctype"],
			pair["name"],
			record_map.MATCHED,
		)
		accepted += 1
	return accepted


def still_valid(connection, pair: dict) -> bool:
	doctype, field, _key, _company_field = MATCHERS[pair["entity"]]
	return (
		frappe.db.get_value(doctype, pair["name"], field) == pair["qbo_name"]
		and not record_map.find(connection.name, pair["entity"], pair["qbo_id"])
		and not held(connection, doctype, pair["name"])
	)


def held(connection, doctype: str, name: str) -> bool:
	return bool(
		frappe.db.exists(
			"QuickBooks Record Map",
			{"connection": connection.name, "document_type": doctype, "document_name": name},
		)
	)


def same_kind_accounts(names: list[str], record: dict, accounts: list[dict]) -> list[str]:
	"""An account pairs only with an account of the same root type and the same group flag."""
	from quickbooks_migrate_sync.mappers.masters.account import ROOT_TYPES

	is_group = int(any((a.get("ParentRef") or {}).get("value") == record["Id"] for a in accounts))
	root_type = ROOT_TYPES.get(record.get("Classification"))
	kinds = frappe.get_all(
		"Account", filters={"name": ("in", names or [""])}, fields=["name", "root_type", "is_group"]
	)
	return [k.name for k in kinds if (k.root_type, k.is_group) == (root_type, is_group)]
