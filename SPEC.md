# QuickBooks Integration: Build Specification

Version 1.0, 21 November 2026.

This file is the single source of truth for the build. A coding agent executes it one phase at a time with the `/goal` command. Read sections 1 to 4 at the start of each phase. Then read the section of the phase.

**Terms.** QBO is QuickBooks Online. A *realm* is one QBO company. A *connection* links one realm to one ERPNext Company. *Inbound* is QBO to ERPNext. *Outbound* is ERPNext to QBO. CDC is the QBO Change Data Capture endpoint. The *site* is `quickbooks.localhost`. The *app* is `quickbooks_integration`.

---

## 1. Rules for the loop

1. Do one phase for each `/goal`. Do not start work from a later phase.
2. A phase is complete only when its gate passes (section 12). Do not declare a phase complete on your own judgment.
3. Do not change a decision in section 3. If a decision is not possible, stop and write the reason in the phase report.
4. Do not weaken a check to make it pass. Do not delete or relax an assertion from an earlier phase. If an earlier test is wrong, correct it and record the reason in the phase report.
5. Each acceptance scenario in a phase has an ID, for example `P3-S04`. Each ID must be in the name or docstring of one test or more. The gate script counts them.
6. Section 5 marks some API facts as **VERIFY**. Confirm each one against a recorded sandbox response before you depend on it. Record the result in `docs/api-notes.md`.
7. When this spec does not cover a detail, select the simplest design that obeys sections 3 and 4. Record the choice in the phase report.
8. Never write a secret to a file in the repository, a log, a test, or a recorded response.
9. Use `bench --site quickbooks.localhost` for all site commands. Start the bench before `migrate`, `execute`, or tests.
10. The run is unattended. Do not ask the owner a question and do not wait for the owner. Section 14 says what to do when something is missing.
11. After each phase gate passes, start the next phase immediately. Read sections 1 to 4 again and the earlier phase reports before you start it.

---

## 2. Purpose

The app moves a business from QBO to ERPNext and keeps the two systems equal during the assessment period.

A user selects one mode for each connection. The modes are steps of one path.

| Mode | What it does |
|---|---|
| **Migrate** | Brings all master data and all opening data from QBO into ERPNext, as of an opening date. Optional: imports older transactions as real documents. |
| **One-way sync** | Migrate, plus: each change that a user makes in QBO comes into ERPNext. |
| **Two-way sync** | One-way sync, plus: each document that a user submits in ERPNext goes to QBO. |

The app must also:

- Show the sync status and the reason for each record on a tracking page.
- Show each data structure that the other system cannot represent on a review page, with actions.
- Prove with a reconciliation report that the ledgers, the party balances, and the stock agree.
- Support all countries through a region setting, and many companies on one site.
- Let a user map more fields, including custom fields.

**Not in version 1:** QBO Payments, payroll data, time activity, a central OAuth service, the paid QBO custom field API. Section 15 says how the design keeps a place for them.

---

## 3. Decisions

These decisions come from the owner. They are final for version 1.

### Scope and modes

| ID | Decision |
|---|---|
| D1 | The source is QuickBooks Online only. QuickBooks Desktop is not in scope. |
| D2 | The mode sequence for a connection is: Not Started, Migrate, One-way Sync, Two-way Sync. Sync cannot start before the migration is complete and reconciled. A user can go to a lower mode or pause at any time. |
| D3 | One connection links one realm to one ERPNext Company. A site can have many connections. Shared ERPNext masters (Customer, Supplier, Item) can map to records in more than one realm. |
| D4 | The user selects a **cutover date** for each connection. The default is the last day of the last closed fiscal year. |
| D5 | The user can also set an optional **history start date**. The **opening date** is then the day before the history start date. Without a history start date, the opening date is the cutover date. |
| D6 | Opening balances are as of the opening date. All QBO transactions dated after the opening date become real ERPNext documents. There is no "history to date". Live sync continues from the last imported change. |
| D7 | If the opening date is in the middle of a fiscal year, the opening entry includes the year-to-date balance of each income and expense account. Earlier years go to retained earnings. |

### Migration content

| ID | Decision |
|---|---|
| D8 | Migrate brings all master data that exists in QBO (section 6.1). |
| D9 | Ledger opening balances come in for all balance sheet accounts, plus the profit and loss balances from D7. |
| D10 | Each open customer invoice and supplier bill comes in as an opening invoice with: invoice number, posting date, due date, item name, quantity, currency, and outstanding amount. The invoice has the original item lines, no stock update, and posts income or expense to the temporary opening account. For a part-paid invoice, one more line reduces the total to the outstanding amount. |
| D11 | Unapplied customer payments, supplier payments, and credits come in as opening advances for the party. |
| D12 | Employee advances and employee payables come in as opening Journal Entries with the Employee as the party. The app does not depend on the HRMS app. |
| D13 | Stock comes in with quantity and valuation rate for each item, through a Stock Reconciliation on the opening date. QBO items with quantity tracking become ERPNext stock items with the FIFO valuation method. Each connection has one default warehouse. |
| D14 | The app reads quantity and asset value from the QBO inventory valuation report. Rate = asset value / quantity. Quantity must agree exactly. Stock value must agree within a tolerance that the user sets. The app reports the difference and does not force agreement. |

### Sync behavior

| ID | Decision |
|---|---|
| D15 | Change detection uses CDC polling as the source of data. Webhooks are only a signal to poll sooner. The app must work with polling only. |
| D16 | Each connection counts its metered QBO read calls. The tracking page shows the count against a monthly budget that the user sets. The app slows polling when the count gets near the budget. |
| D17 | The conflict rule is a setting for each connection. Values: "QuickBooks wins" (default), "ERPNext wins", "Latest change wins", "Hold for manual review". The app records each conflict. |
| D18 | When a synced QBO transaction changes, the app cancels and amends the ERPNext document automatically. A setting can change this to "Hold all edits for review". If the period is closed in ERPNext, the change always goes to review. |
| D19 | The app never posts a document automatically for a structure that the other system cannot represent. The item goes to the review page. Actions: "Post as Journal Entry", "Link to an existing document", "Ignore with a reason", "Try again". |
| D20 | The app never posts a rounding difference automatically. If the totals of a document differ between the two systems after a write, in any region, the document goes to review with the two totals. |
| D21 | A tax with no mapping holds the document in review until the user maps the tax. |
| D22 | Outbound: only a submitted ERPNext document goes to QBO. A draft does not. |
| D23 | Outbound: only documents made after the user enables two-way sync go to QBO. The app records a sync status and a reason for every transaction, including each one it excludes, and shows them on the tracking page. |
| D24 | A cancel in ERPNext becomes a void in QBO, or a delete where void does not exist. A delete in QBO becomes a cancel in ERPNext. A void in QBO becomes a cancel in ERPNext. |
| D25 | A document from QBO uses the QBO document number as its ERPNext name when the number is present and unique. A custom field always stores the QBO ID and number. A document made in ERPNext keeps its ERPNext name and sends it to QBO as the document number. |
| D26 | A QBO class maps to a Cost Center. A QBO location (Department) maps to an Accounting Dimension. A QBO project maps to a Project. The user can change the class target and the location target in the connection. |

### Transactions in scope

| ID | Decision |
|---|---|
| D27 | Sync covers: Invoice, SalesReceipt, CreditMemo, RefundReceipt, Payment, Estimate, Bill, VendorCredit, BillPayment, Purchase, PurchaseOrder, JournalEntry, Deposit, Transfer, CreditCardPayment, InventoryAdjustment. |
| D28 | Budgets go one-way, QBO to ERPNext Budget with a monthly distribution. |
| D29 | Each QBO recurring template becomes a draft ERPNext document with an Auto Repeat that is **disabled**. Sync is one-way. The guided setup tells the user about this and gives a step to enable the Auto Repeat records at the final move to ERPNext. |
| D30 | Attachments go in the two directions for synced documents. The connection has a size limit and a switch to turn attachments off. |
| D31 | Time activity and payroll are not in scope. |

### Regions and taxes

| ID | Decision |
|---|---|
| D32 | One region module exists for each tax model. Version 1 proves four with tests: US, GB, CA, AU. All other countries use a generic module with manual tax mapping. QBO is discontinued for India, so there is no India module. |
| D33 | No regional app is a hard dependency. A region module can use a regional app when it is installed. |
| D34 | TaxJar Integration is an optional app for US companies. When it is active for the company: (1) an inbound document keeps the QBO tax amount, and TaxJar does not calculate it again; (2) a document made in ERPNext gets its tax from TaxJar, and the app sends that amount to QBO as an override; (3) a setting controls if inbound documents also go to TaxJar for filing, default off. |
| D35 | The migration maps each QBO tax code to ERPNext tax templates. For outbound, the app always sends the ERPNext tax amounts to QBO as an override. |

### Setup, credentials, user interface

| ID | Decision |
|---|---|
| D36 | In version 1, each customer creates an Intuit developer app and enters the client ID and client secret in the connection. The design has an auth provider interface, so that a central OAuth service can replace this later with no change to the sync engine. |
| D37 | The setup wizard offers two paths. Path 1 (default) creates a new ERPNext Company from the QBO company, with the QBO chart of accounts. Path 2 uses an existing Company, with a match step that pairs accounts, customers, suppliers, and items by name before the app creates the rest. |
| D38 | Version 1 syncs the free QBO text custom fields through a field mapping table. The same table lets a user map standard fields that the default mapping does not cover. |
| D39 | The app uses only standard desk parts: DocType forms, list views, script reports, and desk pages made from the components in the component explorer. No separate Vue application. No new components. |
| D40 | The TaxJar Integration app in this bench is the quality reference for the user interface, error messages, and tracking pages. |

---

## 4. Constraints on the build

### 4.1 Environment

| Item | Value |
|---|---|
| Bench | `/Users/raghav/launchpad/projects/benches/stable` |
| App | `apps/quickbooks_integration`, branch `develop`, installed on the site |
| Site | `quickbooks.localhost`, port 8012, MariaDB |
| Versions | Frappe 16.60, ERPNext 16.60, Python 3.14 |
| Second site | `quickbooks-taxjar.localhost`: Frappe, ERPNext, the app, and `taxjar_integration`. Use it only for the TaxJar scenarios. Tests are enabled. It has no sandbox keys, so use the replay transport there. Its site config has TaxJar keys for a live check: see "TaxJar keys on the second site" in section 13, phase 7. |
| Quality reference | `apps/taxjar_integration` (branch `develop`, read only). It is **not installed** on `quickbooks.localhost`. Do not install it there, so that the main site proves the app works without it. |
| Component explorer | `http://quickbooks.localhost:8012/desk/system/component-explorer`, source `apps/frappe/frappe/core/page/component_explorer/component_explorer.js` |
| Command tool | `bench`. Do not use `pilot`. |

Site config keys that already exist (never print the secret):

- `qbo_sandbox_client_id`, `qbo_sandbox_client_secret`: the Intuit development keys.
- `qbo_sandbox_realms`: a map of region to sandbox realm ID, with keys `US`, `GB`, `CA`, `AU`.
- `qbo_sandbox_refresh_tokens`: a map of region to refresh token. The owner adds it before the run starts (section 14). The token rotates, so write the newest value back to this key after each refresh.

These keys are for tests only. Production credentials live in Password fields on the connection.

### 4.2 Skills

Load each skill when its situation occurs. Its rules are mandatory.

| Situation | Skill |
|---|---|
| Any work in the app | `frappe-app-dev` (the local copy with the `references/` folder). Read the reference file for the area you change: doctypes, controllers, hooks, api, database, background-jobs, permissions, testing, frontend-desk. |
| Any code edit | `code-style` |
| A whitelisted method | `frappe-whitelist-api-gotchas` |
| Workspace, sidebar, or desk page JSON | `frappe-v16-workspace-internals` |
| Any screen | `ui-design`. Do not add its floating tweak panel. |
| Phase review | `frappe-code-review`. If it is not installed, use `quality-code-review`. |
| Documents, commit messages, phase reports | `technical-writing`, and `product-docs-writing` for user documents |
| Screen review in phases 2, 6, 7, 10 | `review-ui-states` when it is installed |

`frappe-code-review`, `technical-writing`, and `review-ui-states` are in `/Users/raghav/launchpad/projects/benches/stable/.agents/skills/`. If the Skill tool does not list one of them, read its `SKILL.md` file from that folder and obey it.

The rule files of the `deep-app-audit` skill are a checklist for phase 10. A person starts the full audit. The loop cannot.

### 4.3 Code rules

These rules come from the skills. The gate checks them.

1. Each `@frappe.whitelist` has `methods=[...]` and a type hint on each parameter. A write uses POST.
2. Each whitelisted method checks permission. A bulk action checks every name before it changes one.
3. Worker functions are not whitelisted.
4. No `frappe.db.commit()` or `rollback()` in lifecycle code. Use `frappe.db.savepoint` when you catch an error.
5. No SQL made from string concatenation or f-strings. Use `frappe.qb` or the ORM. `frappe.qb.get_query` gets `ignore_permissions=False` in user-facing code.
6. A `has_permission` hook returns `True` or `False`, never `None`.
7. Each `frappe.enqueue` has a `job_id`, `deduplicate=True`, and `enqueue_after_commit=True`. Long work uses `queue="long"`.
8. A check-then-insert is a race. Use a unique database index for each uniqueness rule.
9. Secrets are only in Password fields. A decrypted value never goes to the client. The client sees only the last four characters.
10. The webhook endpoint verifies the HMAC signature before it does any other work.
11. Custom fields are made in code with `create_custom_fields`, from `after_install` and `after_migrate`. Each field name starts with `qbo_`. No fixtures for Custom Field or Property Setter. `before_uninstall` removes them.
12. An optional app (TaxJar, a regional app) is never imported at module level. Guard each use with an installed-app check.
13. Never write a ledger row directly. Create or cancel the transaction document.
14. A failure in an optional step, such as an outbound push, must not fail the user's submit. Log each such failure. No bare `except: pass`.
15. Each `frappe.throw` has a specific title. An error message is one plain sentence: the cause first, then the action.
16. Keep a function small and a file under 300 lines. Split by responsibility. Do not copy the 5,000-line module or the 25,000-line test file of the TaxJar app.
17. Compare money at field precision. Compare dates as dates. Cast input with `cint` and `flt` where it enters.
18. All user-facing text uses `_()` or `__()`.

### 4.4 User interface rules

1. Build each custom screen from the `frappe.ui` helpers in the component explorer: `stepper`, `progress`, `stat_card`, `tabs`, `tab_buttons`, `alert`, `toast`, `empty_state`, `badge`, `button`, `segmented_button`, `combobox`, `multi_combobox`, `dropdown`, `popover`, `hover_card`, `tooltip`, `skeleton`, `divider`, `breadcrumbs`, `optional_sections`, `bottom_sheet`, `avatar`.
2. Tables use `frappe.DataTable`. Filters use `frappe.ui.form.make_control`. Dialogs use `frappe.ui.Dialog`.
3. If a need has no component, use a standard DocType form, list view, or script report. Do not write a new component.
4. Use a Script Report where a report is sufficient, because it gives saved filters, print, and report permissions. Use a desk page only for the wizard, the tracking page, and the review page.
5. A success message is a toast. An error from a user action is a red message with a title. A state that stays is an alert or a status badge on the form.
6. A disabled control stays visible and has a tooltip that gives the reason.
7. Each screen has a loading state (`skeleton`) and an empty state (`empty_state`) with one action.
8. Use the `/desk/...` route form in all links.

### 4.5 Test rules

1. Tests use `IntegrationTestCase` from `frappe.tests` and the real site database. Do not mock Frappe or ERPNext.
2. Replace only the HTTP transport to QBO. Section 11 defines the replay transport.
3. Tests are deterministic: no `random`, no dependence on test order, `freeze_time` for time logic.
4. New code has about 85% line coverage in the phase diff.
5. Run tests with:
   ```sh
   bench --site quickbooks.localhost set-config allow_tests true
   bench --site quickbooks.localhost run-tests --app quickbooks_integration
   ```

---

## 5. QuickBooks Online API facts

Research date: 21 November 2026. The source is Intuit's static documentation host. Local copies can be read again from `https://static.developer.intuit.com/v2/quickbooks-online/llms-full.txt`.

### 5.1 Auth

- OAuth 2.0 authorization code flow. The `state` parameter is mandatory. Scope: `com.intuit.quickbooks.accounting`.
- Authorize: `https://appcenter.intuit.com/connect/oauth2`. Token and refresh: `POST https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer`. Revoke: `POST https://developer.api.intuit.com/v2/oauth2/tokens/revoke`.
- The redirect returns `realmId`. One token set for each realm.
- Access token life: 3,600 seconds. Refresh token: 100-day rolling life, rotates about each 24 hours, and has a hard limit of 5 years. Always store the latest refresh token.
- Two refresh calls at the same time with one token can revoke it. **Serialize refresh for each realm with a lock.**
- Base URL: production `https://quickbooks.api.intuit.com`, sandbox `https://sandbox-quickbooks.api.intuit.com`. Path: `/v3/company/<realmId>/<entity>?minorversion=75`.
- Minor version 75 is current. Keep the value in one constant.
- Redirect URIs: production needs HTTPS. Sandbox accepts `http://localhost`. **VERIFY** if `http://quickbooks.localhost:8012` is accepted (see H1).

### 5.2 Limits

- 500 requests each minute for one realm. 10 requests each second for one realm and app. HTTP 429 when throttled: wait 60 seconds. Request timeout: 120 seconds.
- Batch endpoint: 40 batch requests each minute. Use 10 to 30 operations in one batch, as a setting. Use batch for transactions only. Write list entities one at a time.
- Query: no OR, no JOIN. `MAXRESULTS` maximum 1,000. `STARTPOSITION` starts at 1. Inactive list records need `Active IN (true,false)`.
- **Metering:** read, query, and report calls ("CorePlus") have a monthly limit for the Intuit app. The free tier gives 500,000 calls each month, then HTTP 429. Write calls have no such limit. Sandbox calls are not metered. **VERIFY** if CDC counts as a metered call. Design as if it does.

### 5.3 Change tracking

- CDC: `GET /cdc?entities=A,B&changedSince=<ISO datetime>`. Look-back maximum 30 days. Maximum 1,000 objects in one response. It returns full records.
- CDC does not support: TaxCode, TaxRate, TaxAgency, TimeActivity, JournalCode. Read these with a daily query.
- A delete shows as `{"status":"Deleted","Id":...}` for 30 days only.
- A void is **not** marked. The record comes back with zero amounts and "Voided" in `PrivateNote`. **VERIFY** for each entity that supports void.
- Webhooks use the CloudEvents 1.0 format: a JSON array, IDs only, `intuitaccountid` is the realm, event type `qbo.<entity>.<event>.v1`. One POST can contain events for more than one realm. A merge event has `data.deletedid`.
- Webhook signature: header `intuit-signature` = base64(HMAC-SHA256(raw body, verifier token)).
- Reply 200 within 3 seconds. Store the event and return. Process it in a background job. Events can arrive out of sequence.
- No webhooks for: TaxCode, TaxRate, InventoryAdjustment, Attachable, CompanyInfo, ExchangeRate.
- Update and delete need the current `SyncToken`. A stale token gives error 5010.
- **QBO does not mark the source of a change.** The app's own writes come back through CDC and webhooks.
- Idempotency: `?requestid=<id>`, unique in the realm, maximum 50 characters. A replay returns the first response.

### 5.4 Entities

Create (C), read (R), update (U), delete (D), query (Q).

| Entity | Operations | Notes |
|---|---|---|
| Account, Vendor, Employee, Class, Department, Term, PaymentMethod, Customer, Item | C R U Q | No delete: set `Active=false`. Item bundle (`Group`) is read-only. |
| TaxCode, TaxRate | R Q | Created only through `TaxService` (C only). No update or delete. |
| TaxAgency | C R Q | |
| CompanyCurrency | C R U Q | |
| ExchangeRate | Q U | |
| CompanyInfo, Preferences | R U Q | Most preference fields are read-only. |
| Invoice, SalesReceipt, Payment, BillPayment | C R U D Q, void | |
| Estimate, CreditMemo, RefundReceipt, PurchaseOrder, Bill, VendorCredit, Purchase, JournalEntry, Deposit, Transfer, CreditCardPayment | C R U D Q | No void operation. **VERIFY** void for Purchase, CreditMemo, RefundReceipt, Transfer: the webhook list has a void event for them. |
| InventoryAdjustment | C R U D | US only, Plus and Advanced. Changes quantity, not value. No query. |
| Budget | C R U D Q | |
| RecurringTransaction | C R D Q | No update. |
| Attachable | C R U D Q | Upload: `POST /upload` (multipart). Download: `GET /download/<id>` gives a URL that is valid for 15 minutes. |

Not available through the API: payroll data, FIFO cost layers, full tax ID numbers (masked on read), a way to enable multi-currency or sales tax, a way to change the book close date.

### 5.5 Rules that affect the mapping

- `DisplayName` is unique across Customer, Vendor, and Employee together (error 6240). No colon, tab, or newline.
- A full update sets each omitted field to null. **Use sparse update** where the entity supports it. **VERIFY** sparse support for each entity.
- `Payment.Line` must be complete on each update.
- A link between an invoice and a payment is set from the payment. A link between a bill and a purchase order is set from the bill.
- A Payment or SalesReceipt without `DepositToAccountRef` goes to Undeposited Funds.
- A payment that is in a Deposit cannot change or be voided until it leaves the Deposit (error 6540). Import order: invoices, then payments by date, then deposits.
- A write dated in a closed period gives error 6210. **VERIFY** if `Preferences.AccountingInfoPrefs.BookCloseDate` is readable.
- `UnitPrice` has 7 decimals. `Amount` has 2. QBO calculates tax again on each write unless the request has `TxnTaxDetail` overrides.
- US: line `TaxCodeRef` is `TAX` or `NON`. The rate is at transaction level. `GlobalTaxCalculation` is rejected. Send `TxnTaxDetail.TotalTax` to override.
- Other regions: each line has a real tax code. `GlobalTaxCalculation` is required (`TaxExcluded`, `TaxInclusive`, `NotApplicable`). An override needs every tax line of the code.
- Region: `CompanyInfo.Country`. Product level: `CompanyInfo.NameValue` entry `OfferingSku`. Read Preferences at run time to find enabled features. Do not hard-code a feature matrix.
- Multi-currency: `Preferences.CurrencyPrefs.MultiCurrencyEnabled` and `HomeCurrency`. One currency for each customer, vendor, and bank account. Transactions have `CurrencyRef` and `ExchangeRate`.
- Inventory: FIFO only. One location. `InventoryValuationSummary` report gives quantity and asset value as of a date.
- Reports: `TrialBalance`, `BalanceSheet`, `ProfitAndLoss`, `GeneralLedger`, `AgedReceivableDetail`, `AgedPayableDetail`, `InventoryValuationSummary`, `TransactionList`. Keep a date range to six months or less. Divide `GeneralLedger` by month.
- Legacy custom fields: up to 3 text fields on Invoice, SalesReceipt, Estimate, CreditMemo, RefundReceipt, and PurchaseOrder. Definitions are in `Preferences.SalesFormsPrefs.CustomField`.
- US companies use ISO-8859-1 text. Other regions use UTF-8. **VERIFY** and decode correctly.

### 5.6 Development aids

- The **Intuit developer plugin** (MCP connector) can create, list, and reset sandbox companies and can describe an endpoint. Use it for schema lookup when it is connected.
- The **QuickBooks Online MCP server** (`intuit/quickbooks-online-mcp-server`) can read sandbox data. Use it read-only (`QUICKBOOKS_DISABLE_WRITE`). It is **not** a runtime dependency. It rotates the refresh token, so do not give it the same token that the app uses.

---

### 5.7 Reports

- Each report call sends `accounting_method=Accrual`. The client adds it, and a caller cannot change it.
- The client raises an error when the response header `ReportBasis` is not "Accrual". The reconciliation compares accrual balances only, so a cash basis report gives wrong values.
- Verified on the US sandbox on 2026-11-21: TrialBalance sends `ReportBasis`, and its value follows `accounting_method`. InventoryValuationSummary, AgedReceivableDetail, and AgedPayableDetail send no `ReportBasis`, with or without the parameter, because they have no basis. For these three reports only, a header with no `ReportBasis` is correct. Each other report must send `ReportBasis` = "Accrual".

## 6. Mapping

Each mapper is one file with an inbound function and an outbound function. A mapper declares what it cannot represent. The engine sends such a case to review (D19).

### 6.1 Master data

| QBO | ERPNext | Outbound | Notes |
|---|---|---|---|
| CompanyInfo, Preferences | Company, connection settings | No | Read only. |
| Account | Account | Yes | Map `AccountType` and `AccountSubType` to `root_type` and `account_type`. Keep the hierarchy. |
| CompanyCurrency | Currency (enabled) | No | |
| ExchangeRate | Currency Exchange | No | |
| TaxCode, TaxRate, TaxAgency | Tax accounts, Sales Taxes and Charges Template, Purchase Taxes and Charges Template, Item Tax Template | No | A new ERPNext tax needs a manual mapping (D21). |
| Term | Payment Terms Template | Yes | |
| PaymentMethod | Mode of Payment | Yes | |
| Class | Cost Center (default target) | Yes | D26. |
| Department | Accounting Dimension value (default target) | Yes | D26. |
| CustomerType | Customer Group | No | |
| Customer | Customer, Address, Contact | Yes | A sub-customer keeps its parent. A project (`IsProject`) maps to a Project. |
| Vendor | Supplier, Address, Contact | Yes | Tax IDs are masked. Do not write a masked value in either direction. |
| Employee | Employee | Yes | No payroll fields. |
| Item (Service, NonInventory) | Item (non-stock) | Yes | |
| Item (Inventory) | Item (stock, FIFO) | Yes | D13. |
| Item (Category) | Item Group | Yes | |
| Item (Group) | Product Bundle | No | Read-only in QBO. |
| Budget | Budget with Monthly Distribution | No | D28. |
| RecurringTransaction | Draft document and a disabled Auto Repeat | No | D29. |
| Attachable | File | Yes | D30. |

### 6.2 Transactions

| QBO | ERPNext | Notes |
|---|---|---|
| Invoice | Sales Invoice | Stock items set `update_stock`. |
| SalesReceipt | Sales Invoice plus Payment Entry (Receive) | One record map row links the two documents. |
| CreditMemo | Sales Invoice with `is_return` | Can exist without an original invoice. |
| RefundReceipt | Sales Invoice with `is_return` plus Payment Entry (Pay) | |
| Payment | Payment Entry (Receive) | Applied lines become references. An unapplied amount is an advance. |
| Estimate | Quotation | |
| Bill | Purchase Invoice | |
| VendorCredit | Purchase Invoice with `is_return` | |
| BillPayment | Payment Entry (Pay) | |
| Purchase (Cash, Check, CreditCard) | Purchase Invoice with `is_paid` when it has a vendor and items. Journal Entry when it has only account lines. | |
| PurchaseOrder | Purchase Order | |
| JournalEntry | Journal Entry | |
| Deposit | Journal Entry | Moves amounts out of Undeposited Funds. |
| Transfer | Payment Entry (Internal Transfer) | |
| CreditCardPayment | Payment Entry (Internal Transfer) | |
| InventoryAdjustment | Stock Entry: Material Issue for a decrease, Material Receipt for an increase | US only. The entry holds the quantity change, so the order in which documents arrive does not matter. |

### 6.3 Structures to send to review

The lists start here. Add each new case that the build finds.

**ERPNext cannot represent (inbound):** a QBO transaction with a tax that has no mapping; a price with more decimals than the ERPNext precision when it changes the total; a bundle line that does not match a Product Bundle; a line with a negative quantity on an invoice; a Deposit line with tax (GB, AU, CA); a change in a closed ERPNext period; a currency for a party that differs from the ERPNext party currency. Found in the build (phases 8 to 10): an invoice with a deposit; a journal with tax lines; a stock item line with no quantity; a shipping line; a payment of invoices on two A/R or A/P accounts; an opening balance on an account in a second currency; an opening stock row with a quantity of zero or less and a value.

**QBO cannot represent (outbound):** Delivery Note and Purchase Receipt (QBO moves stock on the invoice or bill); Sales Order; Material Request; Stock Entry outside the US, and any transfer between warehouses; a second warehouse; batch and serial numbers; a unit of measure that is not the stock unit (send the stock quantity and flag the loss); a new tax that has no QBO tax code; a custom field with no mapping or with a type that is not text; a party name that collides with a different party type in QBO; a party that uses a second currency; asset, manufacturing, and landed cost documents; a document dated before the QBO book close date. Found in the build (phase 10): an invoice or a bill with a write-off; a paid debit note; a new party or account in a second currency.

For an ERPNext document type that has no QBO equivalent and no ledger effect, the status is "Excluded" with a reason, not a review item.

---

## 7. Architecture

### 7.1 Folder layout

```
quickbooks_integration/
  api/            client.py  transport.py  oauth.py  errors.py  throttle.py
                  budget.py  query.py  cdc.py  reports.py  webhooks.py
  auth/           base.py  own_app.py            # auth provider interface (D36)
  engine/         registry.py  mapper.py  inbound.py  outbound.py  echo.py
                  conflict.py  review.py  jobs.py  status.py
  mappers/        masters/<entity>.py  transactions/<entity>.py
  migrate/        plan.py  masters.py  opening_ledger.py  opening_parties.py
                  opening_stock.py  history.py
  regions/        base.py  us.py  gb.py  ca.py  au.py  generic.py
  integrations/   taxjar.py  payments.py         # payments.py is an empty interface
  reconcile/      run.py  counts.py  ledger.py  parties.py  stock.py
  setup/          install.py  custom_fields.py  roles.py
  quickbooks_integration/
    doctype/  page/  report/  workspace/
  public/js/      form scripts and shared page helpers
  tests/          fixtures/<region>/  replay.py  record.py  test_*.py
scripts/          phase_gate.py  audit_conventions.py
docs/             api-notes.md  phase-reports/  user documents (phase 10)
```

### 7.2 DocTypes

| DocType | Type | Purpose |
|---|---|---|
| QuickBooks Connection | Normal | One realm to one Company. Fields below. |
| QuickBooks Record Map | Normal | One row for each pair of a QBO record and an ERPNext document. |
| QuickBooks Field Map | Normal | One row maps a QBO field path to an ERPNext field, with a direction (D38). |
| QuickBooks Tax Map | Normal | One row maps a QBO tax code and its rates to ERPNext templates and tax accounts. |
| QuickBooks Sync Run | Normal | One row for each migration step, history batch, CDC poll, push batch, or reconciliation. Has counts, a cursor, and a status. |
| QuickBooks Review Item | Normal | One row for each case from D19, D20, D21, and each held conflict or edit. |
| QuickBooks Webhook Event | Normal | One row for each webhook event. Unique event ID. |
| QuickBooks API Log | Normal | One row for each API call. |

**QuickBooks Connection** fields, in tabs:

- *Connection:* company (unique), environment (Sandbox, Production), auth provider, client ID, client secret (Password), realm ID (unique with environment), access token and refresh token (Password), token expiry times, webhook verifier token (Password), status, last error.
- *Company profile (read-only):* country, region module, product level, home currency, multi-currency flag, enabled QBO features.
- *Mode:* mode (D2), paused, cutover date, history start date, opening date (calculated), setup step, setup complete.
- *Sync rules:* conflict rule (D17), edit rule (D18), poll interval, monthly call budget, batch size, attachments switch and size limit.
- *Mapping defaults:* default warehouse, class target, location target, temporary opening account, stock value tolerance, default item group, default customer group, default supplier group.
- *Tax:* TaxJar rules from D34 (shown only for a US company with TaxJar installed).
- *State (read-only):* CDC cursor, calls used this month, last successful poll, last reconciliation result.

**QuickBooks Record Map** fields: connection, QBO entity, QBO ID, QBO sync token, QBO last updated time, document type, document name (Dynamic Link), second document type and name, origin (QuickBooks, ERPNext), status, reason, retryable, retry count, last synced, last written version, payload hash.

- Status values: Queued, Synced, Failed, In Review, Conflict, Excluded.
- Unique index on (connection, QBO entity, QBO ID). Unique index on (connection, document type, document name) when the document is set.

**QuickBooks Review Item** fields: connection, direction, category, QBO entity and ID, document type and name, summary (one sentence), QBO total, ERPNext total, detail (JSON), status (Open, Resolved, Ignored), action taken, reason, resolved by, resolved on.

- Categories: Unsupported Structure, Tax Not Mapped, Total Mismatch, Conflict, Edit Held, Closed Period, Missing Mapping, Region Limit.

**QuickBooks API Log** fields: connection, method, endpoint, entity, HTTP status, duration in milliseconds, Intuit transaction ID (`intuit_tid` header), request ID, metered flag, status, request and response (redacted, Long Text), error, reference document (Dynamic Link). Write error rows with `deferred_insert` so they survive a rollback. A daily job deletes rows older than the retention days.

**Custom fields** (made in code, section 4.3 rule 11) on each synced transaction DocType: `qbo_connection`, `qbo_id`, `qbo_doc_number`, `qbo_sync_status`, `qbo_sync_reason`, `qbo_last_synced`. All are read-only and `no_copy`. Masters do not get an ID field, because one master can map to many realms. Their form shows the record map rows.

**Roles:** `QuickBooks Manager` has full access to the app. `Accounts Manager` can read the tracking page, the review page, and the reports. `System Manager` has full access.

### 7.3 API client

- One class, `QuickBooksClient(connection)`. All HTTP goes through `transport.py`, so tests can replace the transport (section 11).
- The client adds `minorversion`, the bearer token, and a deterministic `requestid` on each write.
- It refreshes the token under a lock for the realm and stores the new refresh token before it uses the new access token.
- `throttle.py` keeps the request rate under the limits in 5.2. On HTTP 429 it waits and tries again.
- `budget.py` counts each metered call for the connection and month.
- `errors.py` has one function, `classify_error(error)`. It returns: status, retryable flag, user message (one sentence), log detail, and kind. Kinds: auth, throttle, validation, stale token, closed period, duplicate name, not found, connection, unknown. A traceback goes only to the log.
- Never log a token, a client secret, or an `Authorization` header.

### 7.4 Sync engine

**Registry.** Each mapper registers: the QBO entity, the ERPNext DocType, the dependency list, the supported directions, and the supported operations. The engine sorts work by dependency: accounts, taxes, terms, dimensions, parties, items, then transactions in date order.

**Inbound flow.**

1. A poll job calls CDC from the cursor for the connection. A webhook only starts this job sooner.
2. For each record, the engine finds the record map row.
3. The echo filter drops the record if its sync token and last updated time are at or below the last written version.
4. If the ERPNext document also changed after the last sync, the conflict rule decides (D17).
5. The mapper builds the document. A case that the mapper cannot represent becomes a review item (D19).
6. The engine saves and submits the document in a savepoint. It then updates the record map row and the custom fields.
7. An edit to a submitted document follows D18: cancel, amend, and move the record map row to the new document.
8. The cursor moves only after the whole batch is stored. A second run of the same batch creates no documents.
9. A daily job runs a full CDC pass and reads the entities that CDC does not support.
10. If the cursor is older than 30 days, the engine uses queries by `MetaData.LastUpdatedTime` and adds a warning.

**Outbound flow.**

1. `on_submit`, `on_cancel`, and `on_update` (masters) hooks create or update a record map row with status Queued, after the checks in D22 and D23. The hook then enqueues a push job after commit.
2. The hook must never fail the user's action (4.3 rule 14).
3. The push job builds the payload, writes it with a `requestid`, and stores the returned ID, sync token, and last updated time as the last written version.
4. After the write, the job compares the totals. A difference becomes a review item (D20).
5. A stale token error starts one read and one new attempt, under the conflict rule.
6. A scheduled job retries only retryable failures, up to 5 times. After that, the status stays Failed with the reason and a manual retry button.

**Loop prevention.** A flag marks a document that the inbound flow saves, so the outbound hook ignores it. The echo filter handles the reverse case.

**Merges.** A merge event points the record map row of the removed ID to the surviving record. The app does not merge ERPNext documents automatically. It creates a review item with a "merge in ERPNext" instruction.

### 7.5 Migration

The migration is a plan of steps. Each step is a Sync Run, can run again safely, and shows on the wizard.

1. **Read the company:** CompanyInfo, Preferences, features, region, currency.
2. **Readiness check:** list each thing that the user must do by hand or accept. Examples: masked tax IDs, payroll not included, bundles are one-way, stock value tolerance, a book close date, multi-currency state, a party name collision.
3. **Company:** path 1 or path 2 (D37). Path 2 runs the match step.
4. **Masters:** in dependency order (6.1).
5. **Opening ledger:** read the trial balance as of the opening date. Post opening Journal Entries against the temporary opening account. Exclude the receivable, payable, and stock accounts, because steps 6 to 8 post them. Apply D7.
6. **Open receivables and payables:** query documents with `Balance > 0` as of the opening date. Create opening invoices (D10) and opening advances (D11).
7. **Employee balances:** D12.
8. **Opening stock:** D13 and D14.
9. **Budgets, recurring templates, attachments:** D28 to D30 (phase 9).
10. **History import** (only with a history start date): query each transaction entity by `TxnDate`, in the order from 5.5, in batches. Use the same inbound mappers as sync.
11. **Reconcile:** run section 10. The mode can move to sync only when the result is PASS.

After step 8, the temporary opening account must have a zero balance. If it does not, the reconciliation fails and shows the difference by step.

When the opening date is in the past, QBO balances "as of" that date come from reports, and open documents come from the current state. The builder must handle a document that was open on the opening date and paid later: with a history import, the later payment comes as a real Payment Entry.

### 7.6 Regions

`regions/base.py` defines the interface. Each module gives: the tax model (transaction-level or line-level), how to build tax templates from tax codes, how to read and write tax on a document, the region-only fields, and the list of region limits.

- **US:** transaction-level sales tax, `TAX` and `NON` line codes, automated sales tax, the TaxJar rules (D34), InventoryAdjustment.
- **GB:** VAT, line tax codes, inclusive and exclusive amounts.
- **CA:** GST, HST, PST, and QST as combined tax codes with more than one rate.
- **AU:** GST, line tax codes, inclusive amounts.
- **Generic:** line tax codes with manual mapping in the wizard. No region-only fields.

The connection selects the module from `CompanyInfo.Country`. The user can change it to Generic.

---

## 8. Screens

Read the matching TaxJar screen before you build each one.

**Override (22 Nov 2026):** Phases 11 to 13 replace the rows for QuickBooks Setup, QuickBooks Sync Monitor, Synced document forms, and Workspace and sidebar. The text about `frappe.ui.stepper` and the 9-step list no longer applies. The wizard has 6 steps and a summary, with a `frappe.ui.Progress` header (Phase 11, `docs/ux-wireframes.md` W0 to W7).

| Screen | Type | Content |
|---|---|---|
| **QuickBooks Setup** | Desk page | A guided wizard with `frappe.ui.stepper`. Steps: Connect, Company, Dates and Mode, Readiness, Mapping (accounts, taxes, dimensions, warehouse), Migrate (live progress for each step), Reconcile, Sync Mode, Final Move. Each step saves through its own method and is safe to run again. The Connect step has a connection test that does not save. The Final Move step lists the disabled Auto Repeat records (D29) with an enable action. |
| **QuickBooks Sync Monitor** | Desk page | The tracking page. A summary strip of `stat_card` items, tabs by status (All, Queued, Synced, Failed, In Review, Conflict, Excluded), a table with server pagination, filters (connection, direction, entity, dates), a bulk retry, an Excel export, live refresh, and the call budget meter. Each row links to the ERPNext document, the QBO record, and the API log. |
| **QuickBooks Review** | Desk page | The review queue. Tabs by category. Each row shows the summary, the two totals, and the actions from D19. A bulk action checks permission for every row first. |
| **QuickBooks Reconciliation** | Script Report | Filters: connection, as-of date, check type. Rows: account, party, or item, with the QBO value, the ERPNext value, the amount in review, and the unexplained difference. A summary shows PASS or FAIL for each check. |
| **QuickBooks Connection** | Form | Tabs from 7.2. An intro message links to the wizard. Buttons: Connect, Test Connection, Pause, Sync Now, Disconnect. |
| **Synced document forms** | Form script | A status badge in the sidebar with a hover card: status, reason, last synced, and actions (Retry, Open in QuickBooks, View Log). A "QuickBooks" button group. |
| **Workspace and sidebar** | Workspace | Sections: Setup, Tracking, Reports, Settings. |

---

## 9. Background jobs

| Job | Schedule | Queue |
|---|---|---|
| CDC poll for each active connection | Each N minutes (the poll interval) | default |
| Webhook event processing | On event | short |
| Outbound push | After commit | short |
| Retry of retryable failures | Each 15 minutes | default |
| Full CDC pass and non-CDC entities | Daily | long |
| Token refresh for connections with no activity | Daily | short |
| API log cleanup | Daily | long |
| Migration steps and history import | On request | long |

Each job has a `job_id` that includes the connection name, so two polls for one connection never run together.

---

## 10. Reconciliation

Command:

```sh
bench --site quickbooks.localhost execute quickbooks_integration.reconcile.run.run --kwargs "{'connection': '<name>'}"
```

The function returns a result dictionary and raises an error when any check fails, so the command exits with a non-zero code.

| Check | Rule |
|---|---|
| R1 Counts | For each entity: QBO record count = record map rows with status Synced + In Review + Excluded. |
| R2 Ledger | For each account, as of the opening date and as of today: QBO balance - amounts in review = ERPNext balance, at currency precision. The stock asset and cost of goods sold accounts use the tolerance from D14. |
| R3 Parties | For each customer and supplier: QBO open balance - amounts in review = ERPNext outstanding amount. |
| R4 Stock | For each stock item: quantity is equal. Value is within the tolerance. |
| R5 Opening account | The temporary opening account has a zero balance. |
| R6 Idempotency | A second full run of the last migration or sync batch creates 0 documents and 0 QBO records. |

---

## 11. Test design

### 11.1 Replay transport

- `tests/replay.py` has a transport that returns recorded responses. It matches a request by method, path, query, and body hash.
- A request with no recorded response fails the test. It never goes to the network.
- For write tests, the replay transport keeps an in-memory state of the realm, so a create followed by a read returns the created record with a new sync token. Build this state model from recorded write responses, not from guesses.

### 11.2 Recorder

- `tests/record.py` runs a named scenario against a live sandbox and stores the responses in `tests/fixtures/<region>/<scenario>.json`.
- The recorder removes tokens, the client secret, and the `Authorization` header. It replaces email addresses and phone numbers with placeholder values.
- Command: `bench --site quickbooks.localhost execute quickbooks_integration.tests.record.run --kwargs "{'region': 'US', 'scenario': 'masters'}"`.
- The recorder needs `qbo_sandbox_refresh_tokens` (H1). It writes the rotated refresh token back to the site config.

### 11.3 Live check

- `bench --site quickbooks.localhost execute quickbooks_integration.tests.live.run --kwargs "{'region': 'US', 'phase': 3}"` runs the phase scenarios against the live sandbox.
- A live write test creates its own records with the prefix `QMS-TEST-` and removes them at the end.
- The live check is part of the gate only when `qbo_sandbox_refresh_tokens` has a token for the region.

### 11.4 Phase 1 responses

The recorder does not exist at the start of phase 1. The phase 1 tests use hand-written responses only for: the OAuth code exchange, an error body for each error kind, and a throttle response. Copy their shapes from the Intuit documentation and mark them `synthetic`. At the end of phase 1, use the recorder to replace each one that a sandbox can produce.

---

## 12. Phase gate

A phase is complete when all of these are true.

1. **Gate script.** `python apps/quickbooks_integration/scripts/phase_gate.py <N>` exits 0 and prints `PHASE <N> GATE: PASS`. The script runs, in this sequence:
   1. `bench --site quickbooks.localhost migrate` with no error.
   2. The full app test suite, with 0 failures and 0 errors.
   3. A check that each scenario ID of phases 1 to N is in a test.
   4. `ruff check` and `ruff format --check` on the app.
   5. The semgrep scan with the Frappe rules, with 0 findings on lines that the phase changed:
      ```sh
      R=/tmp/frappe-semgrep-rules
      git -C $R pull -q 2>/dev/null || git clone -q --depth 1 https://github.com/frappe/semgrep-rules.git $R
      uvx semgrep scan --config $R/rules <changed files>
      ```
   6. `scripts/audit_conventions.py`: each `frappe.throw` has a title; each `frappe.enqueue` has `job_id` and `enqueue_after_commit`; each whitelisted method has `methods=` and type hints; no Python file is over 400 lines; each dotted path in `hooks.py` resolves.
   7. From phase 4: the reconciliation command on the recorded US data returns PASS. From phase 8: also for GB, CA, and AU.
   8. The live check for each region that has a token (11.3).
2. **Code review.** A fresh subagent loads `frappe-code-review` for each round. The subagent that fixes a finding is not the reviewer that reported it.
   - Rounds 1 and 2 read all of the phase code. Round 3 and later read only the changes from the last fix.
   - The verdict is "Approve" when the round finds 0 blockers and 2 issues or fewer.
   - Record each open issue and nit in the phase report under "Follow-up". Correct the follow-up items of phase N at the start of phase N+1.
   - The limit is 4 rounds for each phase. After round 4 with 0 blockers, record the verdict "Approve with follow-up" and continue.
   - A blocker always needs a fix and a new round.
3. **Screen check.** For each new or changed screen: open it on the site as a user with the `QuickBooks Manager` role, do the main action, and confirm that the browser console has no error. Save one screenshot for each screen.
4. **Phase report.** `docs/phase-reports/phase-<N>.md` exists and has: the scenario IDs with their test names, the gate output, the review verdict ("Approve" or "Approve with follow-up") with the findings and the follow-up list, the screenshot paths, each design choice (rule 7), each VERIFY result, and each known limit.
5. **Commit.** The work is committed on `develop` with a message that names the phase.

Phase 1 builds `phase_gate.py` and `audit_conventions.py`. After phase 1, a change to either script needs a note in the phase report, and the change must not remove a check.

### 12.1 Loop rules for phases 11 to 13

These rules add to SPEC sections 1 and 12. They do not replace them.

- **Phase order:** for each phase, do the work in this order.
  1. Fix the follow-up items of the last phase report.
  2. Do the work.
  3. Write the scenario tests (`P11-Sxx` and so on).
  4. Write the screen check `scripts/screen_checks/phase_<N>.py`.
  5. Run the gate: `python apps/quickbooks_integration/scripts/phase_gate.py <N> --save`.
  6. Run the review rounds.
  7. Write the report `docs/phase-reports/phase-<N>.md`.
  8. Commit on `develop` with the message "Phase <N>: …". Commit at a gate pass without asking. Never push.
- **Review rounds:** the same rules as phases 1 to 10.
  - Rounds 1 and 2 read all of the phase code. Round 3 and later read only the last fix.
  - "Approve" means 0 blockers and 2 issues or fewer. After round 4 with 0 blockers, the verdict is "Approve with follow-up".
  - A blocker always needs a fix and a new round.
- **UX review:** each round also has one fresh subagent for UX. It gets the following, and no conclusion of the loop:
  - the new screenshots
  - `docs/ux-wireframes.md`
  - the TaxJar screenshots in `/Users/raghav/launchpad/projects/benches/v16-erpnext/apps/taxjar_integration/docs/src/public/images/` (`guided-setup-start`, `setup-step2-connect` to `setup-step6-nexus`, `setup-summary`, `transaction-sync-page`, `sync-summary-strip`, `invoice-sync-status-hover`, and `.github/images/workspace.png`)

  It checks five things:
  - The screen matches the wireframe.
  - The screen matches the TaxJar look: spacing, card style, title size, and the footer.
  - No jargon shows (see the copy table).
  - Each screen has one primary button.
  - The empty, loading, and error states exist.

  A missing state or a jargon word is an issue. A screen that does not match its wireframe is a blocker.
- **Components:** use only components of the component explorer (`apps/frappe/frappe/core/page/component_explorer/component_explorer.js`), plus:
  - `frappe.ui.form.make_control`
  - `frappe.ui.Dialog`
  - `frappe.DataTable`
  - `frappe.confirm`

  These parts may use minimal CSS, as TaxJar does. Each one gets a comment that names the gap.
  - the card shell
  - the setting row (the label and description on the left, the control on the right)
  - the numbered checklist
  - the step captions

  If a screen needs any other new component, use the closest explorer component. Write the gap under "Owner questions" in the phase report. Do not stop the run.
- **Copy:** all user text is in ASD-STE100. Do not use these words in the UI:

  | Old word | New word |
  |---|---|
  | cutover | start date |
  | masters | customers, suppliers, and items |
  | R1 to R6, PASS/FAIL | Books match / Books do not match, with each check in plain words |
  | path, region module | (no replacement; do not show) |
  | temporary opening | opening balance account |

- **Secrets:**
  - Never write a token or a password to a file, a log, a test, or a fixture.
  - The screen password comes from `QMS_SCREEN_PASSWORD` (dev value `qms-manager-pass-2026`). Use it on the command line only.
  - Never print secret site config keys.
- **Live site:** QBC-0007 on `quickbooks.localhost:8012` is the live connection for the screen checks. After a check, put back any mode or flag that the check changed.
- **Restart:** the bench worker can hold old code. After a server change, run `bench restart` or tell the owner, as SPEC 14 says.

---

## 13. Phases

The US region comes first in phases 2 to 7.

**One command for the full unattended run:**

```
/goal Build apps/quickbooks_integration to the end of Phase 10 of its SPEC.md. Obey section 1.
Do the phases in sequence, 1 to 10, without a question to me. For each phase N, all five
parts of the section 12 gate must be true before you start phase N+1.
Done when: `python apps/quickbooks_integration/scripts/phase_gate.py 10` prints
"PHASE 10 GATE: PASS", docs/phase-reports/ has phase-1.md to phase-10.md and each has the
review verdict "Approve", and all work is committed on develop.
Commit each time a phase gate passes. Do not ask before a commit. Do not push.
Stop after 500 turns.
```

**Command for one phase** (use it to continue after a stop):

```
/goal Complete Phase <N> of apps/quickbooks_integration/SPEC.md and obey section 1.
Done when all five parts of the section 12 gate are true for phase <N>:
`python apps/quickbooks_integration/scripts/phase_gate.py <N>` prints "PHASE <N> GATE: PASS",
docs/phase-reports/phase-<N>.md has the review verdict "Approve" and the screen check,
and the work is committed on develop. Commit when the gate passes. Do not push.
Stop after <turn limit> turns.
```

The turn limit in each phase section is for the one-phase command.

### Phase 1: Base

**Turn limit:** 40. **Build:** the DocTypes in 7.2 (Settings, Connection, Record Map, Sync Run, Review Item, Webhook Event, API Log), roles, custom field setup, the auth provider interface and the own-app provider, the OAuth connect and callback endpoints, the API client, transport, throttle, call budget, error function, the log with cleanup, the replay transport, the recorder, `phase_gate.py`, `audit_conventions.py`, and the uninstall hooks.

| ID | Scenario |
|---|---|
| P1-S01 | The OAuth connect URL has the client ID, the scope, the redirect URI, and a `state` value. The callback refuses a wrong `state`. |
| P1-S02 | The callback stores the tokens in Password fields, sets the realm ID, and sets the status to Connected. |
| P1-S03 | An expired access token starts one refresh. The new refresh token is stored. Two calls at the same time make one refresh call. |
| P1-S04 | A refresh that fails with `invalid_grant` sets the status to "Reconnect Needed" and stops the jobs of the connection. |
| P1-S05 | `classify_error` returns the correct kind, retryable flag, and one-sentence message for: 401, 429, 5010, 6210, 6240, 610, a timeout, and an unreadable body. |
| P1-S06 | A 429 response causes a wait and one more attempt. The request rate stays under the limits. |
| P1-S07 | Each metered call increases the monthly count of its connection. A write call does not. |
| P1-S08 | Each API call writes one log row with HTTP status, duration, and `intuit_tid`. No log row and no error message has a token or the client secret. |
| P1-S09 | The client never returns a decrypted secret to the browser. The form shows only the last four characters. |
| P1-S10 | A second connection for the same company, or for the same realm and environment, is refused by a unique index. |
| P1-S11 | The custom fields exist after install and after migrate. They are gone after uninstall. |
| P1-S12 | The replay transport fails a test when a request has no recorded response. |
| P1-S13 | A user without the `QuickBooks Manager` role cannot call a write method of the app. |
| P1-S14 | The gate script fails when a scenario ID has no test, and when a `frappe.throw` has no title. |

| P1-S15 | The recorder reads a refresh token from the site config, gets an access token, reads `CompanyInfo` from the US sandbox, stores the response with no secret in it, and writes the rotated refresh token back. This scenario is BLOCKED, not failed, when no token exists (section 14). |

### Phase 2: Setup wizard and mapping base

**Turn limit:** 40. **Build:** the recorder scenarios for company and masters, the recorded US responses, the Setup page (steps Connect, Company, Dates and Mode, Readiness, Mapping), the connection test, company profile read, region selection, the readiness check, Field Map and Tax Map DocTypes, the mapper registry, the workspace and sidebar, and the Connection form.

| ID | Scenario |
|---|---|
| P2-S01 | The connection test returns a clear result for: success, wrong keys, and no network. It does not save. |
| P2-S02 | The company profile read sets country, region module, product level, home currency, and enabled features from recorded US data. |
| P2-S03 | The opening date equals the cutover date with no history start date, and the day before the history start date with one. A history start date after the cutover date is refused. |
| P2-S04 | Path 1 creates a Company with the QBO name, country, and currency. Path 2 selects an existing Company and refuses a currency that differs. |
| P2-S05 | The readiness check lists masked tax IDs, payroll, bundles, the stock tolerance, and each party name collision that is in the recorded data. |
| P2-S06 | Each wizard step saves, and the wizard opens at the first step that is not complete. A step can run again with no duplicate. |
| P2-S07 | The mode cannot change to a sync mode before the migration is complete and reconciled. |
| P2-S08 | The registry returns the entities in dependency order and refuses a circular dependency. |
| P2-S09 | A Field Map row for a legacy custom field passes validation. A row for a field that does not exist is refused. |
| P2-S10 | The wizard screens have no console error, and each has a loading state and an empty state. |

### Phase 3: Migrate masters

**Turn limit:** 50. **Build:** each master mapper in 6.1 except Budget, RecurringTransaction, and Attachable (inbound only in this phase), the match step for path 2, the tax mapping step, the Migrate step of the wizard with live progress, and check R1.

| ID | Scenario |
|---|---|
| P3-S01 | All QBO accounts become ERPNext accounts with the correct root type, account type, parent, and currency. Inactive accounts become disabled. |
| P3-S02 | Customers, suppliers, and employees come in with addresses, contacts, terms, and currency. A sub-customer keeps its parent. |
| P3-S03 | A masked tax ID is not stored. |
| P3-S04 | A QBO name that exists as a customer and as a vendor creates the two ERPNext records and no error. |
| P3-S05 | Service and non-inventory items become non-stock items. Inventory items become stock items with FIFO. Categories become item groups. A bundle becomes a Product Bundle. |
| P3-S06 | Terms, payment methods, classes, and locations come in with the targets from D26. |
| P3-S07 | Each US tax code has a Tax Map row and the tax templates. A tax code that the module cannot map goes to the mapping step, not to an error. |
| P3-S08 | Path 2: the match step pairs records by exact name, shows the pairs for review, and creates only the records with no pair. |
| P3-S09 | A second run of the masters step creates 0 documents and updates 0 documents (R6). |
| P3-S10 | A step that fails in the middle continues from the last stored record on the next run. |
| P3-S11 | Check R1 passes for all master entities on the recorded US data. |
| P3-S12 | A master that maps to records in two connections has two record map rows and one ERPNext document. |

### Phase 4: Migrate opening balances

**Turn limit:** 50. **Build:** migration steps 5 to 8 and 11 from 7.5, the report reader for TrialBalance, aging, and inventory valuation, checks R2 to R6, the Reconciliation report, and the Reconcile step of the wizard.

| ID | Scenario |
|---|---|
| P4-S01 | The opening Journal Entries make each balance sheet account equal to the QBO trial balance as of the opening date. |
| P4-S02 | With an opening date in the middle of a fiscal year, each income and expense account has its year-to-date balance, and earlier years are in retained earnings (D7). |
| P4-S03 | Each open invoice and bill becomes an opening invoice with number, posting date, due date, item lines, quantity, currency, and an outstanding amount equal to the QBO balance (D10). |
| P4-S04 | A part-paid invoice has the original item lines and a reducing line. Its outstanding amount equals the QBO balance. |
| P4-S05 | An unapplied payment and an open credit memo become opening advances for the party (D11). |
| P4-S06 | An employee advance and an employee payable become opening Journal Entries with the Employee party (D12). |
| P4-S07 | A foreign currency invoice keeps its currency and exchange rate. The receivable in the company currency equals the QBO home balance. |
| P4-S08 | The Stock Reconciliation sets quantity and rate for each stock item. Quantity equals QBO exactly (D13, D14). |
| P4-S09 | The temporary opening account has a zero balance after all steps (R5). |
| P4-S10 | Checks R2, R3, and R4 pass on the recorded US data. The report shows PASS. |
| P4-S11 | A changed fixture with one wrong balance makes the reconciliation fail and name the account. |
| P4-S12 | A second run of each opening step creates 0 documents. |
| P4-S13 | The mode can change to One-way Sync only after a PASS. |

### Phase 5: Transaction mappers and history import

**Turn limit:** 60. **Build:** the inbound side of each mapper in 6.2, the review item flow for unsupported structures, the history import step, and the record of new transactions in the sandbox for fixtures.

| ID | Scenario |
|---|---|
| P5-S01 to P5-S16 | One scenario for each entity in D27: the recorded QBO record becomes the ERPNext document from 6.2, submitted, with equal totals, tax, party, dates, and dimensions. |
| P5-S17 | A payment that covers two invoices and one credit memo becomes one Payment Entry with three references. |
| P5-S18 | A payment to Undeposited Funds and its later Deposit leave the correct bank and undeposited balances. |
| P5-S19 | A document uses the QBO number as its name. A duplicate number gets a suffix, and the custom field keeps the true number (D25). |
| P5-S20 | A transaction with a tax that has no mapping becomes a review item with category "Tax Not Mapped", and no document (D21). |
| P5-S21 | A transaction with a structure from 6.3 becomes a review item with category "Unsupported Structure". No Journal Entry is posted automatically (D19). |
| P5-S22 | A total that differs after mapping becomes a review item with the two totals. No rounding entry is posted (D20). |
| P5-S23 | With a history start date, the import creates each transaction after the opening date in the order from 5.5, in batches, and can continue after a stop. |
| P5-S24 | After the history import, R2 and R3 pass as of today on the recorded US data, with the review amounts as explained differences. |
| P5-S25 | An invoice for a stock item reduces the stock quantity. R4 quantity passes. |

### Phase 6: One-way sync

**Turn limit:** 60. **Build:** the CDC poll, the cursor, the webhook endpoint with signature check, the echo filter base, edits (D18), deletes and voids (D24), merges, the daily full pass, the retry job, the budget slow-down, the Sync Monitor page, the Review page with its actions, and the form status badge.

| ID | Scenario |
|---|---|
| P6-S01 | A new QBO invoice comes in on the next poll. The cursor moves forward. |
| P6-S02 | The same CDC response processed two times creates one document. |
| P6-S03 | An edited QBO invoice causes a cancel and an amended document. The record map row points to the new document (D18). |
| P6-S04 | With the edit rule "Hold all edits for review", the edit becomes a review item and the document does not change. |
| P6-S05 | An edit in a closed ERPNext period becomes a review item with category "Closed Period". |
| P6-S06 | A QBO delete and a QBO void each cancel the ERPNext document (D24). |
| P6-S07 | A deactivated QBO master disables the ERPNext master. |
| P6-S08 | A merge event moves the record map row and creates a review item. |
| P6-S09 | A webhook with a wrong signature gets 401 and stores nothing. A correct one stores one event and returns 200 before any API call. |
| P6-S10 | The same webhook event ID two times stores one event. |
| P6-S11 | With no webhook, the poll alone brings all changes. |
| P6-S12 | A cursor older than 30 days uses queries, and the page shows a warning. |
| P6-S13 | A retryable failure is tried again up to 5 times. A failure that is not retryable is not tried again. |
| P6-S14 | At 90% of the call budget, the poll interval doubles and the page shows an alert. At 100%, polling stops with a clear message. |
| P6-S15 | Each review action works: "Post as Journal Entry", "Link to an existing document", "Ignore with a reason", "Try again". Each one records the user and the time. |
| P6-S16 | The Sync Monitor shows the correct count on each tab, filters on the server, and exports to Excel. |
| P6-S17 | A paused connection runs no poll. |
| P6-S18 | A user with only `Accounts Manager` can read the pages and cannot run an action. |
| P6-S19 | After a recorded series of 20 mixed QBO changes, R1 to R4 pass. |

### Phase 7: Two-way sync

**Turn limit:** 70. **Build:** the outbound side of each mapper, the document hooks, the push job, the full echo filter, the conflict rules, the tax override, the TaxJar integration, the outbound review cases from 6.3, and the status and reason for each ERPNext transaction (D23).

| ID | Scenario |
|---|---|
| P7-S01 to P7-S14 | One scenario for each outbound document type: the submitted ERPNext document becomes the QBO record from 6.2 with equal totals and tax. |
| P7-S15 | A draft is not sent. A document made before two-way sync was enabled gets the status "Excluded" with the reason (D22, D23). |
| P7-S16 | A new ERPNext customer, supplier, and item go to QBO. A name that collides with a different party type becomes a review item. |
| P7-S17 | The app's own write does not come back as an inbound change (echo filter). |
| P7-S18 | A change that the app made in ERPNext from an inbound sync is not sent back to QBO (loop prevention). |
| P7-S19 | For each of the four conflict rules: the same record changes in the two systems, and the result obeys the rule. A conflict record exists in each case (D17). |
| P7-S20 | A cancel in ERPNext voids the QBO record, or deletes it where void does not exist (D24). |
| P7-S21 | The QBO record has the ERPNext tax amount (override). A total that still differs becomes a review item with category "Total Mismatch" (D20, D35). |
| P7-S22 | A document with a tax that has no QBO mapping stays in review and is not sent (D21). |
| P7-S23 | A Delivery Note, a Sales Order, and a warehouse transfer get the correct status and reason from 6.3. |
| P7-S24 | An outbound failure does not stop the user's submit. The document shows status Failed with a one-sentence reason and a retry button. |
| P7-S25 | A stale sync token causes one read and one new attempt. |
| P7-S26 | The same push job run two times creates one QBO record (`requestid`). |
| P7-S27 | With TaxJar not installed, the app loads and all tests pass. |
| P7-S28 | With TaxJar active for a US company: an inbound document keeps the QBO tax; an ERPNext document sends the TaxJar tax to QBO; the filing switch controls if inbound documents go to TaxJar (D34). |
| P7-S29 | A write dated before the QBO book close date becomes a review item with category "Closed Period". |
| P7-S30 | After a recorded series of 20 mixed changes in the two systems, R1 to R4 pass. |

Run P7-S28 on `quickbooks-taxjar.localhost`, where TaxJar is installed. Run P7-S27 on `quickbooks.localhost`, where it is not. The gate script runs the TaxJar test module on the second site. Mock only the TaxJar HTTP calls.

**TaxJar keys on the second site.** The owner stored these keys in `sites/quickbooks-taxjar.localhost/site_config.json` on 21 Nov 2026. They are not in this repository. Read them with `frappe.conf.get`.

| Key | Content |
|---|---|
| `taxjar_live_token` | A TaxJar API token for live mode. The owner said that it is temporary. |
| `taxjar_api_mode` | `Live` |
| `taxjar_nexus_address` | A dict with the fields of an Address document: 6 MetroTech Center, New York, NY 11201, United States. TaxJar names the city of this ZIP code "Brooklyn". |

Rules for these keys:

1. The tests for P7-S28 mock the TaxJar HTTP calls, as stated above. They must pass with no token. The token is only for an optional live check and for the screen check.
2. The second site has no company and its setup wizard is not complete. Create the company through the test setup or the app wizard first. Do not write a credential before a company exists, because a TaxJar credential row needs a company.
3. To configure TaxJar for a US company: create an Address from `taxjar_nexus_address` and link it to the company as the company address. Then call the setup methods of the TaxJar app (`taxjar_setup.save_connection`, `taxjar_setup.save_company_accounts`). Do not insert rows in the TaxJar Settings tables directly.
4. The token is for a live TaxJar account. Use it only for read calls and tax calculation: `GET /v2/nexus/regions`, `GET /v2/rates`, `GET /v2/categories`, `POST /v2/taxes`. Keep `taxjar_create_transactions` off. Never create, update, or delete a TaxJar transaction or customer, because these go into the sales tax reports of the owner.
5. On 21 Nov 2026 the TaxJar account had one nexus region: New York (`NY`). A calculation for a sale of 100.00 to the stored address returned a tax of 8.88 at the rate 8.875%. A ship-to address in a state with no nexus returns zero tax. This is a state of the account, not a defect of the app.
6. Never write the token to a file in a repository, a log, a test, a recorded response, a phase report, or a screenshot.
7. If the token is missing, expired, or refused, mark the live check as BLOCKED in the phase report and continue. The gate does not fail for this reason (section 14.3).

### Phase 8: Regions

**Turn limit:** 60. **Build:** the GB, CA, AU, and generic region modules, the recorded data for each region, and the manual tax mapping step for the generic module.

| ID | Scenario |
|---|---|
| P8-S01 to P8-S03 | For GB, CA, and AU: all tax codes map to templates. A tax code with two rates (CA) creates two tax rows. |
| P8-S04 to P8-S06 | For GB, CA, and AU: an invoice with inclusive tax and an invoice with exclusive tax come in with equal net, tax, and total. |
| P8-S07 to P8-S09 | For GB, CA, and AU: the full migration reconciles (R1 to R5 PASS) on the recorded data. |
| P8-S10 to P8-S12 | For GB, CA, and AU: an outbound invoice has the correct tax code on each line, `GlobalTaxCalculation`, and an equal total. |
| P8-S13 | A company from a country with no module uses the generic module. The wizard asks for a manual tax mapping. A transaction comes in after the mapping. |
| P8-S14 | A region-only QBO entity (InventoryAdjustment) in a non-US company gets the reason "Region Limit". |
| P8-S15 | A non-US company decodes text with accents correctly. |
| P8-S16 | Two connections for two regions run on one site. A sync of one does not read or change the data of the other company. |

### Phase 9: Budgets, recurring templates, attachments, custom fields

**Turn limit:** 40.

| ID | Scenario |
|---|---|
| P9-S01 | A QBO budget becomes an ERPNext Budget with a monthly distribution that has the QBO amounts (D28). |
| P9-S02 | A QBO recurring template becomes a draft document and an Auto Repeat that is disabled. No transaction is created from it (D29). |
| P9-S03 | The Final Move step lists the disabled Auto Repeat records and enables the selected ones. |
| P9-S04 | A QBO attachment comes in as a File on the correct document. A file over the size limit is skipped with a reason. |
| P9-S05 | A file attached to a synced ERPNext document goes to QBO in two-way mode. The switch turns this off (D30). |
| P9-S06 | A legacy custom field with a Field Map row comes in to the mapped ERPNext field and goes out again in two-way mode (D38). |
| P9-S07 | A Field Map row for a standard field changes the default mapping in the stated direction only. |
| P9-S08 | An ERPNext custom field with no Field Map row is listed on the review page summary as "not synced", once for each field, not once for each document. |

### Phase 10: Final work

**Turn limit:** 40. **Build:** user documents, performance work, the uninstall check, and a full review against the `deep-app-audit` rule files.

| ID | Scenario |
|---|---|
| P10-S01 | The migration of the largest recorded company makes no more than 2 API calls for each 100 records, apart from report calls. |
| P10-S02 | The Sync Monitor loads its first page in under 1 second with 50,000 record map rows. Each filtered column has an index. |
| P10-S03 | Uninstall removes the custom fields, the roles, and the workspace, and leaves the ERPNext documents. |
| P10-S04 | Disconnect revokes the token at Intuit and clears the stored tokens. |
| P10-S05 | `docs/` has: getting started, each wizard step, the three modes, the review categories with the fix for each, a message list (message, cause, fix), and the limits in 5.4 and 6.3. The documents obey `technical-writing`. |
| P10-S06 | The README states the purpose, the install steps, the Intuit app setup, and the modes. |
| P10-S07 | A review against the `deep-app-audit` security and correctness rule files finds 0 open items of high severity. The phase report lists each rule group and its result. |
| P10-S08 | The full gate for phases 1 to 10 passes with the live check for all four regions. |

### Phase 11: Setup wizard (6 steps and a summary)

Files: `page/quickbooks_setup/*`, `public/js/quickbooks_setup/steps_*.js`, `setup/wizard.py`, `setup/final_move.py`, `api/oauth.py`, `migrate/jobs.py`, `migrate/opening_jobs.py`, `setup/readiness.py`.

**Shell (copy `taxjar_setup.js` lines 29–34, 144–193, 210–254, 271–313, 372–412, and the CSS):**
- The page has an 880 px panel.
- The step header is `frappe.ui.Progress({intervals: true, interval_count: 6})`. A row of clickable captions sits under it: done steps are dark, the current step is bold, and later steps are muted and disabled.
- The title is 24 px, weight 700, and one sentence follows it.
- **Footer:**
  - Back is outline and is hidden on step 1.
  - One solid primary button.
  - A gated button stays clickable and says what is missing in an orange toast.
  - While it works, the button is busy and ignores a second click.
- **State:** the page loads the state on each `on_page_show`. A finished setup always opens on the summary.
- **Step list:** it comes from the server only. The JS copy goes away.
- **Old route:** `/desk/quickbooks-setup` redirects to `/desk/quickbooks/quickbooks-setup`.

**Server:**
- **`STEPS` in `setup/wizard.py`:** start, connect, company, taxes, migrate, go_live.
  - `start` is complete once the connection exists.
  - `LOCKED_STEPS` goes away.
  - Readiness moves into `migrate`.
- **`api/oauth.py`:** the callback goes to `/desk/quickbooks/quickbooks-setup?connection=…`. It queues the profile read as a short job.
- **`start_migration(connection)`:** a new method that starts the chain or resumes it.
  - When R1 passes, the masters chain queues the opening (`opening_jobs.queue_opening`), with the same lock.
  - An existing company must have the match decision first.
- **Automatic jobs:** when the step opens, the taxes step queues the tax code load and the migrate step queues readiness, but only if no result exists. The jobs publish `qbo_setup_progress`, and the page listens to it.
- **`save_go_live(connection, sync_on, direction, rules, auto_repeats)`:**
  - It sets the mode through the controller rules: Migrate, One-way Sync, or Two-way Sync.
  - It saves the sync rules and enables the selected Auto Repeat records.
  - It sets `setup_complete`.
- **`setup_state`:** it adds `summary` (connection rows, company rows, review count, last poll).
- **Page methods:** put them in `quickbooks_setup.py`, each with `methods=` and type hints.

**Scenarios:**
- P11-S01: A new connection opens on "Before you start". The redirect URI shows with a Copy button.
- P11-S02: "Connect to QuickBooks" saves the keys and returns the Intuit URL. A changed secret saves first.
- P11-S03: After OAuth, the callback queues the profile read and redirects to the new route. The Connect step shows "Connected" with the company name, country, and currency.
- P11-S04: The webhook token field shows only when "Live updates from QuickBooks" is on.
- P11-S05: The Company step saves "Create new" or "Use existing" and the start date in one save. "Bring older transactions" off clears the history start date.
- P11-S06: Opening the Taxes step queues the tax load once. A second open does not queue it again.
- P11-S07: The Taxes step does not continue while a code is "To map". The toast names the code.
- P11-S08: Opening the Migrate step queues readiness once. Only the items with severity "action" show as rows. The other items show in a count with a hover card.
- P11-S09: `start_migration` refuses without the match decision on an existing company.
- P11-S10: R1 PASS in the masters chain queues the opening. R1 FAIL stops the chain and stores the reason. "Resume" starts again from the step that stopped.
- P11-S11: The Migrate step shows the four checklist rows with their states (waiting, running, done, failed) and "You can leave this page."
- P11-S12: At the end of the chain, a "Books match" or "Books do not match" badge shows. Each check is in plain words. The review count links to Review.
- P11-S13: Go live with sync off sets Migrate mode. Sync on with "QuickBooks → ERPNext" sets One-way Sync. "Both ways" sets Two-way Sync and keeps the D23 rules.
- P11-S14: The recurring documents card shows only when templates exist. "Activate" enables the selected ones and sets `setup_complete`.
- P11-S15: A finished setup opens on the summary. "Edit configuration" opens Connect, and each step is reachable.
- P11-S16: The wizard text has none of the forbidden words. A test scans the JS strings.
- P11-S17: Each step has a loading state, an empty state, and an error state.
- P11-S18: `has_app_permission` gives True for a QuickBooks Manager, an Accounts Manager, a System Manager, and the Administrator, and False for other users.

**Screen check `phase_11.py`:**
- It takes one screenshot of each step and of the summary on QBC-0007, at 1400×900. It also takes one screenshot at 390×844 for mobile.
- It checks that the console has no errors.
- It saves the screenshots to `docs/phase-reports/screens/phase-11/`.

**Tests to change, each with its reason under SPEC 1 rule 4:**
- `test_wizard.py`
- `test_wizard_rules.py`
- `test_setup_page.py`
- `test_extras.py` (Final Move becomes Go live)

### Phase 12: Document status and the sync page

Files: `public/js/qbo_form_badge.js`, `api/document_sync.py`, `page/quickbooks_sync_monitor/*`, `engine/monitor.py`.

**Document status (copy `taxjar_utils.js` lines 2643–3000, `render_sync_status_sidebar_pill`):**
- **Placement:** one sidebar row after `.sidebar-meta-details`.
- **Content:** the QuickBooks logo (20 px), the bold muted caption "QuickBooks", and a `frappe.ui.badge` on the right.
- **Statuses:**

  | Status | Color | When |
  |---|---|---|
  | Synced | green | |
  | Queued | blue | |
  | Failed | red | |
  | In review | amber | |
  | Conflict | red | |
  | Excluded | gray | |
  | Submit to sync | amber | a draft in Two-way Sync |
  | Cancelled | gray | |
  | Failed to cancel | red | |

- **Hidden:** no row shows when the company has no connection, or when the connection is in Migrate mode.
- **Hover card:** `frappe.ui.hover_card` (side bottom, align end, open 200 ms, close 150 ms). It shows the reason, or "Synced {comment_when}", with one link: "Open in QuickBooks" or "Open the review item".
- **Toolbar:** the "QuickBooks" group keeps Retry and View Log.
- **Live update:** the realtime event `qbo_document_sync_update` repaints the row.

**Sync page "QuickBooks Sync" (copy the TaxJar `taxjar_transactions` page pattern):** see wireframe W8.
- **Title:** "QuickBooks Sync". The route stays.
- **Header:** "Checked {relative time} (↻)" and Export.
- **Alerts:** an alert shows only when sync is paused (with Resume), when the last poll failed, or when the call budget is above 90 %.
- **Filters:** Company, From, To, Type (plain words), and Direction.
- **Stat cards:** `frappe.ui.stat_cards` in four groups: All; Needs you (Failed, In review); In progress (Queued); Done (Synced, Excluded). A click on a card opens its tab.
- **Table:** Date, Document, Type, Direction (→ QB / ← QB), Amount, and Status. The status hover card holds the reason, the API log link, and "Open in QuickBooks".
- **Paging:** 20, 50, or 100 rows, with page numbers. "Retry selected" shows on the Failed and All tabs.
- **Removed:** the Entity, QuickBooks ID, Reason, and API log columns, the budget meter, and the "Last poll" card.

**Scenarios:**
- P12-S01: A synced Sales Invoice shows the logo row with the green "Synced" badge after `.sidebar-meta-details`.
- P12-S02: A draft in Two-way Sync shows "Submit to sync". A document in Migrate mode shows no row.
- P12-S03: A failed document shows the reason in the hover card, and Retry is in the toolbar.
- P12-S04: A cancelled synced document shows "Cancelled". A failed void shows "Failed to cancel".
- P12-S05: The realtime update repaints the row without a reload.
- P12-S06: `monitor.summary` gives the four group counts. A card click selects its tab.
- P12-S07: The Type column uses plain words. No raw QuickBooks entity name shows.
- P12-S08: The Direction filter and the Company filter limit the rows on the server.
- P12-S09: Paging gives 20, 50, or 100 rows.
- P12-S10: The budget alert shows only above 90 %. The paused alert has Resume.
- P12-S11: The status hover card has the reason, the API log link, and "Open in QuickBooks".

**Screen check `phase_12.py`:**
- the row on a synced, a failed, and a draft document
- the hover card
- the sync page on each tab
- the empty state

### Phase 13: Sidebar, workspace, docs, and the final UX pass

Files: `sidebar/quickbooks/quickbooks.json`, `workspace/quickbooks/quickbooks.json`, `setup/install.py`, `public/js/desk_sidebar.js` (new, from TaxJar), `hooks.py`, `patches.txt`, and `docs/*`.

**Sidebar (wireframe W9):**
- Home.
- Setup: QuickBooks Setup.
- Sync: QuickBooks Sync, Review.
- Reports: Reconciliation.
- Other: QuickBooks API Logs, Field Maps. (14 Dec 2026: the log switch, the log retention days and the call budget are fields of each QuickBooks Connection. The single QuickBooks Settings is gone.)

The "Other" group is closed by default. The install step marks it `keep_closed`, as TaxJar does. `desk_sidebar.js` is a copy of the TaxJar one: it closes the group again when the user leaves its pages, unless the user clicked it.

**Removed from the sidebar and the workspace:** Record Map, Sync Runs, Review Items, Tax Maps, Webhook Events, and Connections. Search and the links on the pages still reach them.

**Workspace:**
- Three cards that match the sidebar: Sync, Reports, and Other.
- A blue `frappe.ui.alert` "Set up QuickBooks Integration · Go to guided setup →". It shows only while no connection has `setup_complete`.

**Patch:** a patch updates the sidebar and the workspace records on the existing sites.

**Docs:**
- Rewrite `docs/setup-wizard.md` and `docs/getting-started.md` for the new steps.
- Add the new sync page and status row to `docs/review.md` and `docs/modes.md`.
- Add a row to `docs/messages.md` for each new message title.

**Final UX pass:**
- Run all screen checks again (phases 11 to 13).
- A fresh UX subagent compares every screen with `docs/ux-wireframes.md` and the TaxJar screenshots.
- Fix the blockers and issues it finds.

**Scenarios:**
- P13-S01: The sidebar has exactly the groups and links of W9, in that order.
- P13-S02: "Other" is closed on load and closes again after the user leaves an API log page.
- P13-S03: The workspace shows the setup alert until a connection has `setup_complete`.
- P13-S04: The patch updates an existing site's sidebar and workspace, and it is idempotent.
- P13-S05: The docs name each wizard step as the UI names it. A test compares the step titles.
- P13-S06: The removed doctypes stay reachable by search and by the page links.

**Screen check `phase_13.py`:** the sidebar (groups open and closed), the workspace with and without the alert, and each link in the sidebar.

**Verification at the end of Phase 13:** `phase_gate.py 13 --save` passes; `phase_11.py`, `phase_12.py`, and `phase_13.py` pass with no console errors; the reports `phase-11.md` to `phase-13.md` have the verdict "Approve" or "Approve with follow-up".

---

## 14. Unattended run

The loop does not stop for the owner. This section replaces all human checkpoints.

### 14.1 What the owner does one time, before the run

The client keys identify the Intuit app. They do not give access to a company. Each sandbox company must give consent one time in a browser, and Intuit then issues a refresh token for that company. The loop cannot do this step, because it needs the owner's Intuit sign-in.

1. Open the OAuth 2.0 Playground in the Intuit developer portal.
2. Select the app with the development keys and the scope `com.intuit.quickbooks.accounting`.
3. Get the authorization code, select one sandbox company, and get the tokens.
4. Copy the refresh token. Do steps 3 and 4 for each of the four companies.
5. Store the four tokens:
   ```sh
   bench --site quickbooks.localhost set-config -p qbo_sandbox_refresh_tokens '{"US":"...","GB":"...","CA":"...","AU":"..."}'
   ```

### 14.2 Permissions that the loop already has

- The loop may write test records with the prefix `QMS-TEST-` to the four sandbox companies, and may delete them.
- The loop may create transactions in the sandbox companies to record sync scenarios.
- The loop may commit on `develop`. It must not push.
- The loop must not reset or delete a sandbox company.

### 14.3 When a token is missing or refused

1. Do not stop and do not ask. Mark each scenario that needs that region's sandbox as `BLOCKED: no sandbox token for <region>` in the phase report.
2. A BLOCKED scenario does not fail the gate, but the gate output must list it. The phase report must state that the phase is "PASS with blocked scenarios".
3. Never replace a blocked recording with an invented response, apart from the phase 1 list in 11.4.
4. If the US token is missing, phases 2 to 10 cannot prove their main scenarios. In that case, complete phase 1, write the reason at the top of `docs/phase-reports/phase-1.md`, and end the run.
5. If a GB, CA, or AU token is missing, do all other work and leave that region blocked in phase 8.

### 14.4 What the owner reviews after the run

These items do not stop the loop. The final phase report lists them.

1. `scripts/phase_gate.py` and `scripts/audit_conventions.py`: confirm that no check is weak.
2. The Reconciliation report for the US sandbox: compare three accounts, three customers, and three items with the QBO screens.
3. The assessment flow by hand: create an invoice in QBO and see it in ERPNext; submit an invoice in ERPNext and see it in QBO; edit each one.
4. Each BLOCKED scenario and each design choice in the phase reports.
5. The `deep-app-audit` skill, which only a person can start.
6. The production Intuit app and its review by Intuit.

---

## 15. Later versions

The design keeps a place for each item. Do not build them in version 1.

| Item | Place in the design |
|---|---|
| QBO Payments | `integrations/payments.py` is an empty interface. The Payment mapper has a hook for a payment gateway reference. |
| Central OAuth service | A second class in `auth/` that implements the auth provider interface. The connection has an "auth provider" field. |
| Paid custom field API | A second source for the Field Map table. The table already has a field type column. |
| Payroll and time activity | New mappers in the registry. |
| France and other tested regions | A new module in `regions/`. |
| Sales Order outbound | A new mapper when the paid Sales Order API is available to the app. |

---

## 16. Facts to verify

Record each result in `docs/api-notes.md`.

1. The redirect URI form that the Intuit sandbox accepts for this site.
2. If a CDC call counts as a metered call.
3. How a void shows in CDC for each entity that supports void.
4. Which entities support sparse update.
5. If `BookCloseDate` is readable.
6. The text encoding of US responses.
7. If `InventoryValuationSummary` accepts a past `report_date` and returns the value as of that date.
8. If `Item.AvgCost` comes back in a read.
9. The maximum number of entities in one CDC call.
10. How a merge shows in CDC when no webhook arrives.
11. The maximum operations in one batch request (10 or 30).
12. The size and type limits of an attachment upload.
13. If an ERPNext Auto Repeat accepts a draft reference document while disabled.
14. If a Sales Invoice name from a QBO number can exist beside the naming series with no conflict.
