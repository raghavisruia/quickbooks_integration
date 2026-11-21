"""Mapper declarations. The registry sorts work by these dependencies (SPEC 6.1, 7.4).

Phase 2 declares the masters. Phase 3 adds the mapper modules. Phase 5 adds transactions.
"""

from quickbooks_migrate_sync.engine.registry import INBOUND, OUTBOUND, register

BOTH = (INBOUND, OUTBOUND)

register(entity="Account", doctype="Account", directions=BOTH, order_key=10)
register(entity="CompanyCurrency", doctype="Currency", order_key=11)
register(entity="ExchangeRate", doctype="Currency Exchange", depends_on=("CompanyCurrency",), order_key=12)
register(entity="TaxAgency", doctype="Supplier", depends_on=("Account",), order_key=20)
register(entity="TaxRate", doctype="Account", depends_on=("Account", "TaxAgency"), order_key=21)
register(entity="TaxCode", doctype="QuickBooks Tax Map", depends_on=("TaxRate",), order_key=22)
register(entity="Term", doctype="Payment Terms Template", directions=BOTH, order_key=30)
register(
	entity="PaymentMethod", doctype="Mode of Payment", directions=BOTH, depends_on=("Account",), order_key=31
)
register(entity="Class", doctype="Cost Center", directions=BOTH, order_key=40)
register(entity="Department", doctype="Accounting Dimension", directions=BOTH, order_key=41)
register(entity="CustomerType", doctype="Customer Group", order_key=50)
register(
	entity="Customer",
	doctype="Customer",
	directions=BOTH,
	depends_on=("Term", "CustomerType", "CompanyCurrency"),
	order_key=51,
)
register(
	entity="Vendor", doctype="Supplier", directions=BOTH, depends_on=("Term", "CompanyCurrency"), order_key=52
)
register(entity="Employee", doctype="Employee", directions=BOTH, order_key=53)
register(entity="Item", doctype="Item", directions=BOTH, depends_on=("Account", "TaxCode"), order_key=60)
