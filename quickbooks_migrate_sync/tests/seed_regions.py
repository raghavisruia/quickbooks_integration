"""Seed the GB, CA, and AU sandboxes for phase 8 (P8-S01 to P8-S06, P8-S15).

For each region: one invoice with exclusive tax and one with inclusive tax, dated 2026-11-15 (in the
history days of the recorded fixtures), with the marker "QMS-TEST-R<n>" in PrivateNote. GB also gets
a customer with accents, and CA a combined tax code with two rates (QBO TaxService). The records stay
in the sandboxes. A second run finds each one and creates nothing.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.seed_regions.run \\
      --kwargs "{'region': 'GB'}"
"""

DATE = "2026-11-15"
# (customer, item, tax code, tax percent) of each region, from the recorded masters.
SALES = {
	"GB": ("1", "5", "3", 20),
	"CA": ("1", "5", "5", 13),
	"AU": ("1", "5", "10", 10),
}
ACCENT_NAME = "QMS-TEST Café Müller Ångström"
COMBINED_CODE = "QMS-TEST GST PST"


def run(region: str) -> dict:
	from quickbooks_migrate_sync.api.client import QuickBooksClient
	from quickbooks_migrate_sync.tests.record import get_sandbox_connection, write_back_refresh_token

	connection = get_sandbox_connection(region)
	try:
		client = QuickBooksClient(connection)
		made = {
			"R1": invoice(client, region, "QMS-TEST-R1", "TaxExcluded"),
			"R2": invoice(client, region, "QMS-TEST-R2", "TaxInclusive"),
		}
		if region == "GB":
			made["accents"] = accent_customer(client)
		if region == "CA":
			made["combined"] = combined_code(client)
		return made
	finally:
		write_back_refresh_token(region, connection)


def invoice(client, region: str, marker: str, calculation: str) -> dict:
	from quickbooks_migrate_sync.api.query import query_where

	found = [
		r
		for r in query_where(client, "Invoice", f"TxnDate = '{DATE}'")
		if (r.get("PrivateNote") or "") == marker
	]
	if found:
		return {"Id": found[0]["Id"], "TotalAmt": found[0]["TotalAmt"]}
	customer, item, code, percent = SALES[region]
	net = 100.0
	detail = {"ItemRef": {"value": item}, "Qty": 1, "UnitPrice": net, "TaxCodeRef": {"value": code}}
	if calculation == "TaxInclusive":
		detail["TaxInclusiveAmt"] = round(net * (1 + percent / 100), 2)
	payload = {
		"CustomerRef": {"value": customer},
		"TxnDate": DATE,
		"PrivateNote": marker,
		"GlobalTaxCalculation": calculation,
		"Line": [{"DetailType": "SalesItemLineDetail", "Amount": net, "SalesItemLineDetail": detail}],
	}
	record = client.write("Invoice", payload, request_id=f"qms-seed-{region}-{marker}")["Invoice"]
	return {"Id": record["Id"], "TotalAmt": record["TotalAmt"]}


def accent_customer(client) -> dict:
	from quickbooks_migrate_sync.api.query import query_where

	found = query_where(client, "Customer", f"DisplayName = '{ACCENT_NAME}'")
	if found:
		return {"Id": found[0]["Id"], "DisplayName": found[0]["DisplayName"]}
	record = client.write("Customer", {"DisplayName": ACCENT_NAME}, request_id="qms-seed-gb-accents")[
		"Customer"
	]
	return {"Id": record["Id"], "DisplayName": record["DisplayName"]}


def combined_code(client) -> dict:
	"""A CA code with two sales rates (GST 5% and PST 7%), through the TaxService endpoint."""
	from quickbooks_migrate_sync.api.query import query_where

	found = query_where(client, "TaxCode", f"Name = '{COMBINED_CODE}'")
	if found:
		return {"Id": found[0]["Id"]}
	agency = query_where(client, "TaxAgency", "")[0]["Id"]
	payload = {
		"TaxCode": COMBINED_CODE,
		"TaxRateDetails": [
			{
				"TaxRateName": "QMS-TEST GST 5",
				"RateValue": "5",
				"TaxAgencyId": agency,
				"TaxApplicableOn": "Sales",
			},
			{
				"TaxRateName": "QMS-TEST PST 7",
				"RateValue": "7",
				"TaxAgencyId": agency,
				"TaxApplicableOn": "Sales",
			},
		],
	}
	response = client.request(
		"POST", "taxservice/taxcode", payload=payload, entity="TaxService", request_id="qms-seed-ca-combined"
	)
	return {
		"Id": response.get("TaxCodeId"),
		"rates": [r.get("TaxRateId") for r in response.get("TaxRateDetails") or []],
	}
