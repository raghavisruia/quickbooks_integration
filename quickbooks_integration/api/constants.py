"""Constants for the QuickBooks Online API. Keep each value in one place."""

MINOR_VERSION = 75
SCOPE = "com.intuit.quickbooks.accounting"

AUTHORIZE_URL = "https://appcenter.intuit.com/connect/oauth2"
TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
REVOKE_URL = "https://developer.api.intuit.com/v2/oauth2/tokens/revoke"

BASE_URLS = {
	"Sandbox": "https://sandbox-quickbooks.api.intuit.com",
	"Production": "https://quickbooks.api.intuit.com",
}

OAUTH_CALLBACK_PATH = "/api/method/quickbooks_integration.api.oauth.callback"
# The Endpoint URL to paste on the Webhooks page of the Intuit app.
WEBHOOK_PATH = "/api/method/quickbooks_integration.api.webhooks.receive"
OAUTH_STATE_TTL_SECONDS = 600

REQUEST_TIMEOUT_SECONDS = 120
# The token endpoint answers fast. A short timeout keeps the OAuth callback request short.
TOKEN_REQUEST_TIMEOUT_SECONDS = 30
TOKEN_REFRESH_MARGIN_SECONDS = 60

# Limits from the Intuit documentation (SPEC section 5.2).
MAX_REQUESTS_PER_SECOND = 10
MAX_REQUESTS_PER_MINUTE = 500
THROTTLE_WAIT_SECONDS = 60
MAX_REQUEST_ID_LENGTH = 50
MAX_QUERY_RESULTS = 1000

# Headers that must never reach a log or a fixture.
SECRET_HEADERS = ("authorization",)
