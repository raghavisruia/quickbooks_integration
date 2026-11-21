"""The mapper registry (SPEC 7.4). Each mapper declares what it maps and what it needs first."""

from dataclasses import dataclass, field

import frappe
from frappe import _

INBOUND = "inbound"
OUTBOUND = "outbound"


class CircularDependencyError(Exception):
	"""Two or more mappers need each other."""


@dataclass(frozen=True)
class MapperEntry:
	entity: str
	doctype: str
	depends_on: tuple[str, ...] = ()
	directions: tuple[str, ...] = (INBOUND,)
	operations: tuple[str, ...] = ("create", "update")
	module: str | None = None
	kind: str = "master"
	order_key: int = 0


class Registry:
	def __init__(self):
		self._entries: dict[str, MapperEntry] = {}
		self._loaded = False

	def load(self) -> None:
		"""Import the mapper declarations once. The test runner imports them on its own."""
		if not self._loaded:
			import importlib

			importlib.import_module("quickbooks_migrate_sync.mappers")
			# Set after the import, so a failed import is tried again on the next call.
			self._loaded = True

	def register(self, entry: MapperEntry) -> MapperEntry:
		if entry.entity in self._entries:
			frappe.throw(
				_("Entity {0} is registered two times, so remove one registration.").format(entry.entity),
				title=_("Duplicate Mapper"),
			)
		self._entries[entry.entity] = entry
		return entry

	def get(self, entity: str) -> MapperEntry | None:
		self.load()
		return self._entries.get(entity)

	def entities(self) -> list[str]:
		self.load()
		return list(self._entries)

	def ordered(self, kind: str | None = None) -> list[MapperEntry]:
		"""Entries in dependency order. A dependency of another kind is outside the filter.

		A dependency that no mapper registers is a typo, so it raises.
		"""
		self.load()
		for entry in self._entries.values():
			unknown = [d for d in entry.depends_on if d not in self._entries]
			if unknown:
				frappe.throw(
					_("{0} depends on {1}, which no mapper registers, so correct the name.").format(
						entry.entity, ", ".join(unknown)
					),
					title=_("Unknown Dependency"),
				)
		entries = [e for e in self._entries.values() if kind is None or e.kind == kind]
		names = {e.entity for e in entries}
		pending = {e.entity: {d for d in e.depends_on if d in names} for e in entries}
		result = []
		while pending:
			ready = sorted(
				(entity for entity, deps in pending.items() if not deps),
				key=lambda entity: (self._entries[entity].order_key, entity),
			)
			if not ready:
				raise CircularDependencyError(", ".join(sorted(pending)))
			for entity in ready:
				result.append(self._entries[entity])
				del pending[entity]
			for deps in pending.values():
				deps.difference_update(ready)
		return result


registry = Registry()


def register(**kwargs) -> MapperEntry:
	return registry.register(MapperEntry(**kwargs))


def ordered_entities(kind: str | None = None) -> list[str]:
	return [entry.entity for entry in registry.ordered(kind)]
