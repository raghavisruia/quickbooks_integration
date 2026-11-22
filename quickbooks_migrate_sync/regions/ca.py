"""CA (SPEC 7.6): GST, HST, PST, and QST, as combined codes with more than one rate. A code with two
rates builds a template with two rows."""

from quickbooks_migrate_sync.regions.base import LINE, Region

MODULE = Region(
	"CA",
	LINE,
	builds_templates=True,
	limits=("InventoryAdjustment",),
	no_tax_names=("Out of Scope", "Exempt"),
)
