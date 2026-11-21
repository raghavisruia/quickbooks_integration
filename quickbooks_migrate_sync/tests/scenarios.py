"""Recorder scenarios. Each step takes the client and a context dict."""


def read_company_info(client, context):
	context["company_info"] = client.get("CompanyInfo", context["realm_id"])


SCENARIOS = {
	"company_info": [read_company_info],
}
