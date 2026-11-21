# QuickBooks Online API notes

Each **VERIFY** fact from SPEC section 5 and section 16 gets one entry. An entry states the
method, the evidence, and the result. "Not verified" means no recorded response proves it yet.

## Section 16 facts

| # | Fact | Status | Evidence |
|---|---|---|---|
| 1 | Redirect URI form that the sandbox accepts | Not verified | The redirect URI needs a browser consent step in the Intuit portal, which the loop cannot do (SPEC 14.1). The recorder uses refresh tokens from the OAuth playground and never needs the redirect. The app sends `http://quickbooks.localhost:8012/api/method/quickbooks_migrate_sync.api.oauth.callback`. The owner adds it to the Intuit app before the first browser connect. |
| 2 | CDC counts as a metered call | Not verified | Phase 6 records CDC calls. Until then the app counts CDC as metered (SPEC 5.2). |
| 3 | How a void shows in CDC for each entity | Not verified | Phase 6. |
| 4 | Which entities support sparse update | Not verified | Phase 7. |
| 5 | `BookCloseDate` is readable | Not verified | Phase 2 reads Preferences. |
| 6 | Text encoding of US responses | Verified in part in phase 1 | The recorded US, GB, CA, and AU `CompanyInfo` responses (`tests/fixtures/<region>/company_info.json`) have `Content-Type: application/json` with no charset. The `requests` library (2.33) assumes UTF-8 for `application/json` without a charset, so the app decodes these bodies as UTF-8. No recorded response carried an accented character yet. Phase 8 (P8-S15) records a non-US company with accents and checks the decoding again. If a response declares ISO-8859-1 while the bytes are UTF-8, `response.text` would decode it wrongly, so the phase 8 check must look at the raw bytes too. |
| 7 | `InventoryValuationSummary` accepts a past `report_date` | Not verified | Phase 4. |
| 8 | `Item.AvgCost` comes back in a read | Not verified | Phase 3. |
| 9 | Maximum entities in one CDC call | Not verified | Phase 6. |
| 10 | How a merge shows in CDC with no webhook | Not verified | Phase 6. |
| 11 | Maximum operations in one batch request | Not verified | Phase 5. |
| 12 | Attachment upload limits | Not verified | Phase 9. |
| 13 | Auto Repeat accepts a draft reference while disabled | Not verified | Phase 9. |
| 14 | A Sales Invoice name from a QBO number beside the naming series | Not verified | Phase 5. |

## Facts seen in phase 1 recordings

- `CompanyInfo.NameValue` has `OfferingSku` (`QuickBooks Online Plus` for the US sandbox), `PayrollFeature`, `ItemCategoriesFeature`, and `SubscriptionStatus`.
- The token endpoint returns `expires_in: 3600` and `x_refresh_token_expires_in` for a refresh. The refresh token in the response was the same value as the one sent, so the token did not rotate on this call.
- Every response has an `intuit_tid` header. The app stores it on each API Log row.
