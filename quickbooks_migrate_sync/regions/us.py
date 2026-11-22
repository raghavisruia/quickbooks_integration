"""US (SPEC 7.6): transaction-level sales tax with the line codes TAX and NON, automated sales tax,
the TaxJar rules (D34, integrations/taxjar.py), and InventoryAdjustment."""

from quickbooks_migrate_sync.regions.base import TRANSACTION, Region

MODULE = Region("US", TRANSACTION, builds_templates=True, no_tax_code="NON")
