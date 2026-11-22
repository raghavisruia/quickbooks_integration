# QuickBooks Online API notes

Each **VERIFY** fact from SPEC section 5 and section 16 gets one entry. An entry states the
method, the evidence, and the result. "Not verified" means no recorded response proves it yet.

## Section 16 facts

| # | Fact | Status | Evidence |
|---|---|---|---|
| 1 | Redirect URI form that the sandbox accepts | Not verified | The redirect URI needs a browser consent step in the Intuit portal, which the loop cannot do (SPEC 14.1). The recorder uses refresh tokens from the OAuth playground and never needs the redirect. The app sends `http://quickbooks.localhost:8012/api/method/quickbooks_migrate_sync.api.oauth.callback`. The owner adds it to the Intuit app before the first browser connect. |
| 2 | CDC counts as a metered call | Not verified | Phase 6 records CDC calls. Until then the app counts CDC as metered (SPEC 5.2). |
| 3 | How a void shows in CDC for each entity | Not verified | Phase 6. |
| 4 | Which entities support sparse update | Verified in part in phase 7 | A sparse update (`"sparse": true` with `Id` and `SyncToken`) worked on Invoice, SalesReceipt, Payment, BillPayment (the void), Customer, Vendor, and Item (`tests/fixtures/US/outbound.json`). The push sends a sparse update for each entity; the entities above are the recorded ones. An inactive Account refuses it (fault 2010). |
| 5 | `BookCloseDate` is readable | Verified in part in phase 2 | `Preferences.AccountingInfoPrefs` is readable in all four sandboxes (`tests/fixtures/<region>/company.json`). None of them has a book close date, and the key `BookCloseDate` is absent in that case. The app reads the key when it is present and treats an absent key as no close date. A sandbox with a set close date is needed to see the value format. |
| 6 | Text encoding of US responses | Verified in phase 8 | The GB customer `QMS-TEST Café Müller Ångström` (ID 68, `tests/seed_regions.py`) came back from the GB sandbox with the same text, and the import keeps it (P8-S15). The responses have `Content-Type: application/json` with no charset, and `requests` decodes them as UTF-8. The US sandbox has no record with an accented character, so the US ISO-8859-1 note of SPEC 5.5 is not seen in a response; the app decodes each region as UTF-8. |
| 7 | `InventoryValuationSummary` accepts a past `report_date` | Verified in phase 4: not as `report_date` | With `report_date`, `end_date`, or `as_of_date` alone, the US sandbox answered with `DateMacro: today` and today's values. With `start_date` and `end_date` both set to the past date, the header shows that period (`StartPeriod` = `EndPeriod` = 2026-10-31) and the values as of that date (`tests/fixtures/US/opening.json`). For 2026-09-30 the report had no data, because the stock items start later. `api/reports.inventory_valuation` sends both dates. |
| 8 | `Item.AvgCost` comes back in a read | Verified in phase 2: it does not | The four recorded Inventory items of the US sandbox (`tests/fixtures/US/masters.json`) have `QtyOnHand`, `PurchaseCost`, and `InvStartDate`, and no `AvgCost` key. The opening stock rate must come from the `InventoryValuationSummary` report (D14), not from the item. |
| 9 | Maximum entities in one CDC call | Not verified | Phase 6. |
| 10 | How a merge shows in CDC with no webhook | Not verified | Phase 6. |
| 11 | Maximum operations in one batch request | Verified in phase 10: 30 | In the AU sandbox a `POST /batch` with 30 `BatchItemRequest` queries answered 30 items; 31 gave HTTP 400 with fault 1040, "The Batch Limit is 30 BatchItemRequests". A fault of one operation (an invalid query) comes back in its own item with its `bId` and a `Fault` (code 4001), while the other items answer. The app uses 10 to 30 operations (`batch_size`) for its reads (`api/batch.py`). |
| 12 | Attachment upload limits | Verified in part in phase 9 | A multipart `POST /upload` took a text file of 44 bytes, a PNG of 70 bytes, and a text file of 1,260,000 bytes, each on the invoice QMS-H01 (`tests/seed_extras.py`; the Attachable `Size` has the byte count, `tests/fixtures/US/extras.json`). The Intuit documentation gives 100 MB for each file and a list of file types; the loop did not upload a file of that size or a refused type. The app checks the connection size limit (10 MB by default) before each upload and each download. |
| 13 | Auto Repeat accepts a draft reference while disabled | Verified in phase 9 | Outside the test mode, a disabled Auto Repeat inserts on a draft Purchase Invoice with the status Disabled and no next date; enabled, it gets the status Active and a next date, and the invoice gets the `auto_repeat` link. ERPNext sets `allow_auto_repeat` to 0 on Sales Invoice and Purchase Invoice, and Auto Repeat then refuses them, so the app sets a Property Setter on install (`setup/auto_repeat.py`). The tests skip this check (`frappe.in_test`), so the check ran on the site with a rollback. |
| 14 | A Sales Invoice name from a QBO number beside the naming series | Not verified | Phase 5. |

## Facts seen in phase 4 recordings

- `TrialBalance` takes `start_date` and `end_date`. Balance sheet accounts are cumulative as of `end_date`. Income and expense accounts cover the period, so with the fiscal year start they give the year to date (D7). With `end_date` alone the report uses "this month-to-date".
- The trial balance columns are Account (with the account `id`), Debit, and Credit. The rows are flat, and a parent account has a row for its own balance.
- `InventoryValuationSummary` columns are the item (with its `id`), SKU, Qty, Asset Value, and Calc. Avg.
- A transaction query refuses `where Active in (true, false)`. `api/query.select_where` builds transaction queries without it.
- `select * from Invoice where Balance > '0'` works. QBO cannot filter on `UnappliedAmt` or `RemainingCredit`, so the app reads all payments and credit memos.
- QBO allows a fraction of a unit (3.5) and one item on many lines of one invoice.

## Facts seen in phase 2 recordings

- `Preferences.SalesFormsPrefs.CustomField` holds the three legacy custom field switches (`SalesFormsPrefs.UseSalesCustom1` to `3`) as `BooleanType` entries. The sandboxes have them off. The field names appear only when a switch is on.
- `Preferences.TaxPrefs.UsingSalesTax` is true in all four sandboxes. The US one also has `TaxGroupCodeRef`.
- A query with `where Active in (true, false)` is refused for `CompanyCurrency`, `CustomerType`, and `TaxAgency`. `api/query.py` leaves the filter out for them.
- `CompanyCurrency` returns no rows when multi-currency is off.

## Facts seen in phase 1 recordings

- `CompanyInfo.NameValue` has `OfferingSku` (`QuickBooks Online Plus` for the US sandbox), `PayrollFeature`, `ItemCategoriesFeature`, and `SubscriptionStatus`.
- The token endpoint returns `expires_in: 3600` and `x_refresh_token_expires_in` for a refresh. The refresh token in the response was the same value as the one sent, so the token did not rotate on this call.
- Every response has an `intuit_tid` header. The app stores it on each API Log row.

## Phase 5 facts (US sandbox, 2026-11-21)

- `CreditCardPayment`: the endpoint and the query use the name `CreditCardPayment`, but the response body and the query result use the key `CreditCardPaymentTxn`. QBO does not keep `PrivateNote` on it.
- `InventoryAdjustment`: the sandbox (US) accepts a create with `ItemAdjustmentLineDetail.QtyDiff`. The entity has no query (SPEC 5.4), so a read uses its ID or CDC.
- The sandbox has almost no transactions after 2026-10-31. `tests/seed_history.py` creates the phase 5 history records (marker `QMS-TEST-H<n>` in `PrivateNote`), dated 2026-11-02 to 2026-11-18. They stay in the sandbox.
- Void (SPEC 5.3 VERIFY, Invoice): `POST /invoice?operation=void` keeps the record. The new version has `TotalAmt` 0, `Balance` 0, each line with `Amount` 0 and `Qty` 0, and "Voided - " in front of `PrivateNote`. The history import excludes such a record (recorded: `QMS-H20`, ID 164). The other entities with a void come in phase 6.

## Phase 7 facts (US sandbox, 2026-11-21, `tests/fixtures/US/outbound.json`)

- Tax override (US, D35): an Invoice, SalesReceipt, CreditMemo, RefundReceipt, or Estimate with `TxnTaxDetail.TxnTaxCodeRef` and `TotalTax` 8.88 came back with `TotalTax` 8.88 and `TotalAmt` 108.88 (2 lines of 50.00 at the tax code "California"). QBO did not calculate the tax again.
- Void and delete (D24): `POST /invoice?operation=void` voids an Invoice. `operation=update&include=void` with a sparse body voids a SalesReceipt, Payment, and BillPayment. CreditMemo, RefundReceipt, Estimate, Bill, VendorCredit, Purchase, PurchaseOrder, JournalEntry, Transfer, and InventoryAdjustment take `operation=delete` with `Id` and `SyncToken`. A delete response has the `Id` and `status: "Deleted"`.
- Stale token (P7-S25): a write with an old `SyncToken` returns HTTP 400 with fault code 5010 ("Stale Object Error"). A payment of an invoice changes the `SyncToken` of the invoice (0 to 1), so a write to an invoice must use a fresh token.
- Request id (P7-S26): two creates with the same `requestid` returned the same record (ID 241, `SyncToken` 0). A request id from an earlier run returns the record of that run, also after the record was deleted, so each write needs its own id.
- Name collision (P7-S16): a Vendor with the `DisplayName` of a Customer returns HTTP 400 with fault code 6240 ("Duplicate Name Exists Error", detail `Id=3`).
- A Purchase takes the party in `EntityRef` with a `type`. `VendorRef` makes the request fail with a validation fault.
- An InventoryAdjustment takes `AdjustAccountRef`. Another key makes the request fail with fault 2010.
- Account (phase 7): a sparse update works on an active account (`Active: false`), but QBO refuses a sparse update of an inactive account with fault 2010 ("Request has invalid or unsupported property"). A full update with `Name`, `AccountType`, and `Active: true` makes it active again.

## Phase 8 facts (GB, CA, and AU sandboxes, 2026-11-22)

- Tax codes outside the US are on the lines. A record has no `TxnTaxCodeRef`; each `TaxLine` names its `TaxRateRef`.
- On a `TaxInclusive` record the line `Amount` is the net amount, and `TaxInclusiveAmt` holds the gross amount (AU invoice 192). A create with the net `Amount` 100 and `TaxInclusiveAmt` 120 gets the total 120 (GB invoice 184, `tests/seed_regions.py`).
- An invoice in the form that the push sends outside the US (the line code, `GlobalTaxCalculation` `TaxExcluded`, and `TxnTaxDetail` with `TxnTaxCodeRef`, `TotalTax`, and one `TaxLine` for each rate) is accepted, and its total is the net plus the tax: GB 120, CA 113, AU 110 (`tests/fixtures/<region>/outbound_region.json`).
- `POST /taxservice/taxcode` with two `TaxRateDetails` creates a combined code with two rates (CA code 7, rates 15 and 16).
- Some ledger entries have no API record: a "Sales Tax Payment" and an item start ("Inventory Adjust" with the number START outside the US) are in the GeneralLedger report only (CA). The report has `ReportBasis`, an account id on each account header, and the transaction id on the type cell. Each `Amount` has the natural sign of its account.
- A billable expense markup line is a `SalesItemLineDetail` with no `ItemRef`, only an `ItemAccountRef` (GB).
- The sandboxes hold differences inside QBO: the inventory report and the stock ledger disagree (GB, AU, CA), and the AU receivable ledger has 6,040.65 that no aged report row holds.
- An adjustment tax code (CA "GST/HST Adjustment", AU "Adjustment") has no rate on either side.

## Phase 9 facts (US sandbox, 2026-11-22, `tests/fixtures/US/extras.json`)

- `POST /budget` makes a budget (`tests/seed_extras.py`). A read gives `BudgetType`, `BudgetEntryType` ("Monthly"), `StartDate`, `EndDate`, and one `BudgetDetail` row for each account and month, with `BudgetDate` on the first day of the month, `Amount`, and `AccountRef`. A row can also have `CustomerRef`, `ClassRef`, or `DepartmentRef` (not in the recording).
- A `RecurringTransaction` query gives each template as an object with one key, the entity (`Bill` in the US sandbox), whose record has `RecurringInfo` (`Name`, `RecurType`, `Active`, `ScheduleInfo` with `IntervalType`, `NumInterval`, `DayOfMonth`, `NextDate`). The record has no `TxnDate` and no `DocNumber`.
- An `Attachable` has `FileName`, `Size` (bytes), `ContentType`, `AttachableRef` (each with `EntityRef` `type` and `value`), and `TempDownloadUri`. The link is signed in its query and needs no token. The same link with no query gives HTTP 401, so the recorder keeps the path and drops the query (`tests/redaction.strip_download_queries`).
- The upload answers with `AttachableResponse[0].Attachable`. A delete is `POST /attachable?operation=delete` with `Id` and `SyncToken`.
- The API does not turn on a legacy custom field: a `Preferences` update of `SalesFormsPrefs.UseSalesCustom1` answers 200 and the value stays false. An invoice write with `CustomField` `DefinitionId` "1" keeps the value all the same, and a read gives it back (`QMS-X01`, ID 619, deleted after the recording). P9-S06 uses that recorded write; the field has no name in the Preferences, so a Field Map row uses the path `CustomField[DefinitionId=1]`.

