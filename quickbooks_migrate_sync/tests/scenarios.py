"""Recorder scenarios. Each step takes the client and a context dict.

A scenario is a list of steps. The recorder runs them in sequence against a live
sandbox and stores every request and response (tests/record.py).
"""

from quickbooks_migrate_sync.api.query import query_all, query_one

# The list entities of SPEC 6.1 that a query can read, in dependency order.
MASTER_ENTITIES = (
	"Account",
	"TaxAgency",
	"TaxRate",
	"TaxCode",
	"Term",
	"PaymentMethod",
	"Class",
	"Department",
	"CustomerType",
	"Customer",
	"Vendor",
	"Employee",
	"Item",
	"CompanyCurrency",
)


def read_company_info(client, context):
	context["company_info"] = client.get("CompanyInfo", context["realm_id"])


def read_preferences(client, context):
	context["preferences"] = query_one(client, "Preferences")


def read_all(entity: str):
	def step(client, context):
		context.setdefault("masters", {})[entity] = query_all(client, entity)

	step.__name__ = f"read_all_{entity}"
	return step


SCENARIOS = {
	"company_info": [read_company_info],
	"company": [read_company_info, read_preferences],
	"masters": [read_all(entity) for entity in MASTER_ENTITIES],
}
