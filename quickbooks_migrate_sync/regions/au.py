"""AU (SPEC 7.6): GST with a code on each line, and inclusive amounts. On a TaxInclusive record the
line Amount is the net amount (recorded in phase 8), so the import posts net rows and the tax."""

from quickbooks_migrate_sync.regions.base import LINE, Region

MODULE = Region(
	"AU", LINE, builds_templates=True, limits=("InventoryAdjustment",), no_tax_names=("GST free",)
)
