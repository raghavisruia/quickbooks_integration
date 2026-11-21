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
| 5 | `BookCloseDate` is readable | Verified in part in phase 2 | `Preferences.AccountingInfoPrefs` is readable in all four sandboxes (`tests/fixtures/<region>/company.json`). None of them has a book close date, and the key `BookCloseDate` is absent in that case. The app reads the key when it is present and treats an absent key as no close date. A sandbox with a set close date is needed to see the value format. |
| 6 | Text encoding of US responses | Verified in part in phase 1 | The recorded US, GB, CA, and AU `CompanyInfo` responses (`tests/fixtures/<region>/company_info.json`) have `Content-Type: application/json` with no charset. The `requests` library (2.33) assumes UTF-8 for `application/json` without a charset, so the app decodes these bodies as UTF-8. No recorded response carried an accented character yet. Phase 8 (P8-S15) records a non-US company with accents and checks the decoding again. If a response declares ISO-8859-1 while the bytes are UTF-8, `response.text` would decode it wrongly, so the phase 8 check must look at the raw bytes too. |
| 7 | `InventoryValuationSummary` accepts a past `report_date` | Not verified | Phase 4. |
| 8 | `Item.AvgCost` comes back in a read | Verified in phase 2: it does not | The four recorded Inventory items of the US sandbox (`tests/fixtures/US/masters.json`) have `QtyOnHand`, `PurchaseCost`, and `InvStartDate`, and no `AvgCost` key. The opening stock rate must come from the `InventoryValuationSummary` report (D14), not from the item. |
| 9 | Maximum entities in one CDC call | Not verified | Phase 6. |
| 10 | How a merge shows in CDC with no webhook | Not verified | Phase 6. |
| 11 | Maximum operations in one batch request | Not verified | Phase 5. |
| 12 | Attachment upload limits | Not verified | Phase 9. |
| 13 | Auto Repeat accepts a draft reference while disabled | Not verified | Phase 9. |
| 14 | A Sales Invoice name from a QBO number beside the naming series | Not verified | Phase 5. |

## Facts seen in phase 2 recordings

- `Preferences.SalesFormsPrefs.CustomField` holds the three legacy custom field switches (`SalesFormsPrefs.UseSalesCustom1` to `3`) as `BooleanType` entries. The sandboxes have them off. The field names appear only when a switch is on.
- `Preferences.TaxPrefs.UsingSalesTax` is true in all four sandboxes. The US one also has `TaxGroupCodeRef`.
- A query with `where Active in (true, false)` is refused for `CompanyCurrency`, `CustomerType`, and `TaxAgency`. `api/query.py` leaves the filter out for them.
- `CompanyCurrency` returns no rows when multi-currency is off.

## Facts seen in phase 1 recordings

- `CompanyInfo.NameValue` has `OfferingSku` (`QuickBooks Online Plus` for the US sandbox), `PayrollFeature`, `ItemCategoriesFeature`, and `SubscriptionStatus`.
- The token endpoint returns `expires_in: 3600` and `x_refresh_token_expires_in` for a refresh. The refresh token in the response was the same value as the one sent, so the token did not rotate on this call.
- Every response has an `intuit_tid` header. The app stores it on each API Log row.
