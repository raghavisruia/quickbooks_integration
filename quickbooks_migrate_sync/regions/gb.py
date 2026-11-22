"""GB (SPEC 7.6): VAT with a code on each line, and inclusive or exclusive amounts. QBO keeps
inventory adjustments for US companies only."""

from quickbooks_migrate_sync.regions.base import LINE, Region

MODULE = Region(
	"GB", LINE, builds_templates=True, limits=("InventoryAdjustment",), no_tax_names=("No VAT", "Exempt")
)
