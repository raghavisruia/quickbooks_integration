"""Shared parts of the inbound master mappers (SPEC 6, 7.4).

A mapper module has `inbound(ctx, record) -> Outcome`. The engine calls it in a savepoint
and stores the record map row. A mapper never commits.
"""

from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import cint

from quickbooks_integration.engine import record_map

CREATED = "created"
UPDATED = "updated"
UNCHANGED = "unchanged"
EXCLUDED = "excluded"
IN_REVIEW = "in review"
PATH_EXISTING = "Existing Company"


@dataclass
class Outcome:
	"""What a mapper did with one QBO record."""

	action: str
	doctype: str | None = None
	name: str | None = None
	reason: str | None = None


@dataclass
class MapperContext:
	connection: object
	company: str
	abbr: str
	currency: str
	# Every list the run read, by entity. A tax code needs the tax rates, for example.
	data: dict = field(default_factory=dict)
	_cache: dict = field(default_factory=dict)

	@classmethod
	def for_connection(cls, connection) -> "MapperContext":
		abbr, currency = frappe.db.get_value("Company", connection.company, ["abbr", "default_currency"]) or (
			None,
			None,
		)
		return cls(connection, connection.company, abbr, currency)

	@property
	def match_by_name(self) -> bool:
		"""Path 2 links existing records only through accepted pairs (P3-S08). Path 1 may reuse
		a master with the same exact name (D3)."""
		return self.connection.company_path != PATH_EXISTING

	def lookup(self, entity: str, ref: dict | str | None) -> str | None:
		"""The ERPNext name for a QBO reference ({"value": id}) of an entity, or None."""
		qbo_id = ref.get("value") if isinstance(ref, dict) else ref
		if not qbo_id:
			return None
		key = (entity, str(qbo_id))
		if key not in self._cache:
			row = record_map.find(self.connection.name, entity, str(qbo_id))
			self._cache[key] = row.document_name if row and row.status != "Failed" else None
		return self._cache[key]

	def require(self, entity: str, ref: dict | str | None) -> str | None:
		"""The ERPNext name of a reference that must exist. A missing one fails the record, so the
		next run tries it again after its dependency, not with a wrong default."""
		qbo_id = ref.get("value") if isinstance(ref, dict) else ref
		if not qbo_id:
			return None
		name = self.lookup(entity, qbo_id)
		if not name:
			from quickbooks_integration.engine.monitor_types import type_label
			from quickbooks_integration.mappers.transactions.base import DocumentMissing

			# A DocumentMissing gets the retry job, so the record posts after its dependency.
			frappe.throw(
				_("{0} {1} is not in ERPNext yet, so this record waits for it.").format(
					type_label(entity), qbo_id
				),
				title=_("Dependency Missing"),
				exc=DocumentMissing,
			)
		return name

	def remember(self, entity: str, qbo_id: str, name: str | None) -> None:
		self._cache[(entity, str(qbo_id))] = name

	def forget(self, entity: str, qbo_id: str) -> None:
		self._cache.pop((entity, str(qbo_id)), None)


def upsert(
	doctype: str,
	name: str | None,
	values: dict,
	child_tables: dict | None = None,
	ignore_mandatory: bool = False,
	fill_only: dict | None = None,
) -> Outcome:
	"""Create the document, or update it only when a value differs. A second run changes nothing.

	`fill_only` holds values that QBO does not own: ERPNext-only fields and defaults for a value
	that QBO leaves out. They are written on create, or into an empty field, but never over a
	value that a user set (F31).
	"""
	from quickbooks_integration.engine.field_map import inbound_values

	# The inbound rows of the Field Map (D38).
	values = inbound_values(doctype, values)
	if name and frappe.db.exists(doctype, name):
		doc = frappe.get_doc(doctype, name)
		changed = {k: v for k, v in values.items() if not same(doc.get(k), v)}
		changed.update(
			{k: v for k, v in (fill_only or {}).items() if v not in (None, "") and doc.get(k) in (None, "")}
		)
		if not changed and not child_tables_differ(doc, child_tables):
			return Outcome(UNCHANGED, doctype, doc.name)
		doc.update(changed)
		for table, rows in (child_tables or {}).items():
			doc.set(table, rows)
		mark_inbound(doc, ignore_mandatory)
		doc.save()
		return Outcome(UPDATED, doctype, doc.name)
	doc = frappe.get_doc({"doctype": doctype, **(fill_only or {}), **values, **(child_tables or {})})
	mark_inbound(doc, ignore_mandatory)
	doc.insert()
	return Outcome(CREATED, doctype, doc.name)


def mark_inbound(doc, ignore_mandatory: bool = False) -> None:
	"""A write of the migration. The endpoint that starts it checks the write permission on the
	connection, so the job writes masters as a system action. The flag also stops the outbound hook."""
	doc.flags.qbo_inbound = True
	# The document records what QuickBooks did, so other apps add no withholding of their own
	# (USA Compliance reads this flag; mock cycle of 18 Dec 2026, 25 bill payments lost 24%).
	doc.flags.recorded_elsewhere = True
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = ignore_mandatory


def same(current, wanted) -> bool:
	if isinstance(wanted, bool | int) and not isinstance(wanted, str):
		return cint(current) == cint(wanted)
	if isinstance(wanted, float):
		return abs((current or 0) - wanted) < 1e-9
	return (current or None) == (wanted or None)


def child_tables_differ(doc, child_tables: dict | None) -> bool:
	for table, rows in (child_tables or {}).items():
		current = doc.get(table) or []
		if len(current) != len(rows):
			return True
		for row, wanted in zip(current, rows, strict=True):
			if any(not same(row.get(k), v) for k, v in wanted.items()):
				return True
	return False


def active(record: dict) -> bool:
	return record.get("Active", True) is not False


def ref_value(ref: dict | None) -> str | None:
	return (ref or {}).get("value")


def shared_by_name(ctx, doctype: str, field: str, value: str, extra: dict | None = None) -> str | None:
	"""A master with this exact name that no other record of the connection holds (D3).
	Path 2 never links by name: only accepted pairs link existing records."""
	if not ctx.match_by_name:
		return None
	return unheld(ctx, doctype, frappe.db.get_value(doctype, {field: value, **(extra or {})}))


def unheld(ctx, doctype: str, name: str | None) -> str | None:
	"""The name, unless another QBO record of the connection holds that document already."""
	held = name and frappe.db.exists(
		"QuickBooks Record Map",
		{"connection": ctx.connection.name, "document_type": doctype, "document_name": name},
	)
	return None if held else name


def held_elsewhere(ctx, doctype: str, name: str | None) -> bool:
	"""True when another connection maps a record to this shared document (D3)."""
	return bool(
		name
		and frappe.db.exists(
			"QuickBooks Record Map",
			{"connection": ("!=", ctx.connection.name), "document_type": doctype, "document_name": name},
		)
	)


def free_name(doctype: str, field: str, value: str, qbo_id: str, extra: dict | None = None) -> str:
	"""The value, else the value marked as from QuickBooks, else with the QBO ID. Path 2 never
	links by name, so a new record must not take a name that the company uses already."""
	for candidate in (
		value,
		_("{0} (QuickBooks)").format(value),
		_("{0} (QuickBooks {1})").format(value, qbo_id),
	):
		if not frappe.db.exists(doctype, {field: candidate, **(extra or {})}):
			return candidate
	return _("{0} (QuickBooks {1})").format(value, qbo_id)
