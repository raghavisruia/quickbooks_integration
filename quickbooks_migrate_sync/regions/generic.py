"""Generic (SPEC 7.6, D32): a code on each line, and a manual mapping of each code in the setup
wizard. No region-only fields."""

from quickbooks_migrate_sync.regions.base import LINE, Region

MODULE = Region("Generic", LINE, builds_templates=False, limits=("InventoryAdjustment",))
