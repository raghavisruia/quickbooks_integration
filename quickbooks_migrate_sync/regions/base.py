"""The region interface (SPEC 7.6, D32). Each module states its tax model, if it builds the tax
templates from the QBO tax codes, how a document carries its tax, and its region limits."""

from dataclasses import dataclass

TRANSACTION, LINE = "transaction", "line"
REGION_LIMIT = "Region Limit"


@dataclass(frozen=True)
class Region:
	code: str
	# "transaction": one code for the document (US). "line": a real code on each line.
	tax_model: str
	# The module builds the templates of each tax code; else the user maps each code by hand.
	builds_templates: bool
	# The QBO entities that exist only in other regions (an import of one is a Region Limit).
	limits: tuple[str, ...] = ()
	# A line without tax has this code (US: NON).
	no_tax_code: str | None = None
	# A line region: the names of the QBO codes for a sale or a purchase with no tax, in the order
	# to try (round 1 of phase 8). The mapped code of the first name goes on a line with no tax.
	no_tax_names: tuple[str, ...] = ()

	@property
	def line_codes(self) -> bool:
		return self.tax_model == LINE


def region_of(connection) -> Region:
	from quickbooks_migrate_sync.regions import module_of, select_region_module

	return module_of(connection.get("region_module") or select_region_module(connection.get("country")))


def qbo_is_us(connection) -> bool:
	"""The QBO company is in the US (CompanyInfo.Country). The user can set a US company to Generic
	(SPEC 7.6), so the facts of QBO itself (TAX and NON codes, InventoryAdjustment, no
	GlobalTaxCalculation) come from the country, not from the module (round 2 of phase 8)."""
	return (connection.get("country") or "").strip().upper() in ("US", "USA") or connection.get(
		"region_module"
	) == "US"


def limited(connection, entity: str) -> bool:
	return entity in region_of(connection).limits and not qbo_is_us(connection)
