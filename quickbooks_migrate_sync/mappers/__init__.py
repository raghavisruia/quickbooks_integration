"""Mapper declarations. The registry sorts work by these dependencies (SPEC 6.1, 7.4).

`module` is the dotted path of the inbound function of the entity. Phase 3 adds the master
mappers (inbound only). Phase 5 adds transactions.
"""

from quickbooks_migrate_sync.engine.registry import INBOUND, OUTBOUND, register

BOTH = (INBOUND, OUTBOUND)
M = "quickbooks_migrate_sync.mappers.masters."

register(entity="Account", doctype="Account", directions=BOTH, module=M + "account.inbound", order_key=10)
register(entity="CompanyCurrency", doctype="Currency", module=M + "currency.inbound", order_key=11)
# ExchangeRate (Currency Exchange) reads its own endpoint. It comes with the multi-currency work.
register(
	entity="TaxAgency",
	doctype="Supplier",
	depends_on=("Account",),
	module=M + "vendor.inbound_tax_agency",
	order_key=20,
)
register(
	entity="TaxRate",
	doctype="Account",
	depends_on=("Account", "TaxAgency"),
	module=M + "tax.inbound_tax_rate",
	order_key=21,
)
register(
	entity="TaxCode",
	doctype="QuickBooks Tax Map",
	depends_on=("TaxRate",),
	module=M + "tax.inbound_tax_code",
	order_key=22,
)
register(
	entity="Term", doctype="Payment Terms Template", directions=BOTH, module=M + "term.inbound", order_key=30
)
register(
	entity="PaymentMethod",
	doctype="Mode of Payment",
	directions=BOTH,
	depends_on=("Account",),
	module=M + "payment_method.inbound",
	order_key=31,
)
register(
	entity="Class", doctype="Cost Center", directions=BOTH, module=M + "dimension.inbound_class", order_key=40
)
register(
	entity="Department",
	doctype="Accounting Dimension",
	directions=BOTH,
	module=M + "dimension.inbound_department",
	order_key=41,
)
register(entity="CustomerType", doctype="Customer Group", module=M + "customer_type.inbound", order_key=50)
register(
	entity="Customer",
	doctype="Customer",
	directions=BOTH,
	depends_on=("Term", "CustomerType", "CompanyCurrency"),
	module=M + "customer.inbound",
	order_key=51,
)
register(
	entity="Vendor",
	doctype="Supplier",
	directions=BOTH,
	depends_on=("Term", "CompanyCurrency"),
	module=M + "vendor.inbound",
	order_key=52,
)
register(entity="Employee", doctype="Employee", directions=BOTH, module=M + "employee.inbound", order_key=53)
register(
	entity="Item",
	doctype="Item",
	directions=BOTH,
	depends_on=("Account", "TaxCode"),
	module=M + "item.inbound",
	order_key=60,
)

# Transactions (phase 5, SPEC 6.2, D27). Inbound only until phase 7. The history import reads them
# in the order of migrate/history_data.HISTORY_ENTITIES; the order keys keep the same sequence.
T = "quickbooks_migrate_sync.mappers.transactions."
PARTIES = ("Customer", "Vendor", "Item", "Account", "TaxCode", "Class", "Department", "PaymentMethod")
TRANSACTIONS = (
	("Estimate", "Quotation", "sales.estimate"),
	("PurchaseOrder", "Purchase Order", "purchases.purchase_order"),
	("Bill", "Purchase Invoice", "purchases.bill"),
	("VendorCredit", "Purchase Invoice", "purchases.vendor_credit"),
	("Purchase", "Purchase Invoice", "purchases.purchase"),
	("Invoice", "Sales Invoice", "sales.invoice"),
	("SalesReceipt", "Sales Invoice", "sales.sales_receipt"),
	("CreditMemo", "Sales Invoice", "sales.credit_memo"),
	("RefundReceipt", "Sales Invoice", "sales.refund_receipt"),
	("JournalEntry", "Journal Entry", "journals.journal_entry"),
	("InventoryAdjustment", "Stock Reconciliation", "journals.inventory_adjustment"),
	("Payment", "Payment Entry", "payments.payment"),
	("BillPayment", "Payment Entry", "payments.bill_payment"),
	("Transfer", "Payment Entry", "journals.transfer"),
	("CreditCardPayment", "Payment Entry", "journals.credit_card_payment"),
	("Deposit", "Journal Entry", "journals.deposit"),
)
for n, (entity, doctype, function) in enumerate(TRANSACTIONS):
	register(
		entity=entity,
		doctype=doctype,
		depends_on=PARTIES,
		module=T + function,
		kind="transaction",
		order_key=100 + n,
	)
