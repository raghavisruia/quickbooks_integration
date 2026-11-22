"""The live write check of phase 8 for GB, CA, and AU (P8-S10 to P8-S12).

One invoice in the form that the push sends outside the US: the real tax code on each line,
GlobalTaxCalculation "TaxExcluded", and the ERPNext tax as an override with one tax line for each
rate of the code (SPEC 5.5). It is dated 2026-12-10, after the history days, with the marker
"QMS-TEST-G1". The step then voids it, so the sandbox keeps no total.

  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.record.run \\
      --kwargs "{'region': 'GB', 'scenario': 'outbound_region'}"
"""

from quickbooks_migrate_sync.tests.seed_regions import SALES

DATE = "2026-12-10"
MARKER = "QMS-TEST-G1"


def payload(client, region: str, number: str = MARKER) -> dict:
	customer, item, code, _percent = SALES[region]
	tax_code = client.get("TaxCode", code)["TaxCode"]
	rates = (tax_code.get("SalesTaxRateList") or {}).get("TaxRateDetail") or []
	net = 100.0
	lines = []
	for detail in rates:
		rate = client.get("TaxRate", detail["TaxRateRef"]["value"])["TaxRate"]
		lines.append(
			{
				"Amount": round(net * float(rate.get("RateValue") or 0) / 100, 2),
				"DetailType": "TaxLineDetail",
				"TaxLineDetail": {
					"TaxRateRef": {"value": rate["Id"]},
					"PercentBased": True,
					"TaxPercent": float(rate.get("RateValue") or 0),
					"NetAmountTaxable": net,
				},
			}
		)
	return {
		"CustomerRef": {"value": customer},
		# QBO refuses a number that another invoice has, so each run has its own (GB).
		"DocNumber": number,
		"TxnDate": DATE,
		"PrivateNote": MARKER,
		"GlobalTaxCalculation": "TaxExcluded",
		"Line": [
			{
				"DetailType": "SalesItemLineDetail",
				"Amount": net,
				"SalesItemLineDetail": {
					"ItemRef": {"value": item},
					"Qty": 1,
					"UnitPrice": net,
					"TaxCodeRef": {"value": code},
				},
			}
		],
		"TxnTaxDetail": {
			"TxnTaxCodeRef": {"value": code},
			"TotalTax": round(sum(line["Amount"] for line in lines), 2),
			"TaxLine": lines,
		},
	}


def run_all(client, context):
	from frappe.utils import now_datetime

	region = context["region"]
	stamp = f"{now_datetime():%m%d%H%M%S}"
	body = payload(client, region, f"QMS-G{stamp}")
	record = client.write("Invoice", body, request_id=f"qms-test-g-{region}-{stamp}")["Invoice"]
	context["sent"] = {"total": 100 + body["TxnTaxDetail"]["TotalTax"], "qbo_total": record["TotalAmt"]}
	current = client.get("Invoice", record["Id"])["Invoice"]
	client.write(
		"Invoice", {"Id": record["Id"], "SyncToken": current["SyncToken"]}, params={"operation": "void"}
	)
