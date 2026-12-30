# Limits

This page lists the limits that the app works within: the limits of the QuickBooks Online API, the records that one system cannot represent, and the known limits of version 1.

## QuickBooks Online API limits

Intuit sets these limits. The app works within each one.

| Limit | Value | What the app does |
| :- | :- | :- |
| Requests for one company | 500 each minute, 10 each second | The app waits for a free slot before each call. |
| Throttle (HTTP 429) | Intuit asks for a wait of 60 seconds | The app waits for the time that Intuit gives, or 60 seconds, and tries once more. |
| Request timeout | 120 seconds | The app stops a call after 120 seconds. A failed call gets a retry. |
| Monthly read calls | Intuit meters the read, query, and report calls of the Intuit app. Sandbox calls are not metered. Write calls are not metered. | The app counts its metered calls against the **Monthly Call Budget** of the connection (default 400,000). At 90%, the poll interval doubles. At 100%, the poll stops until the next month. |
| Batch request | 40 batch requests each minute | The app reads lists in batch requests of 10 to 30 queries. The setting **Batch Size** sets the number (default 30). The app does not count the batch requests of a minute. A migration sends a few. The app writes one record at a time. |
| Query results | 1,000 records in one response | The app reads each list page by page. |
| Change feed (CDC) look-back | 30 days | If the last poll is older than 30 days, the app reads the changes with queries. |
| Change feed size | 1,000 records in one response | The app reads each entity again from its newest change time. |
| Change feed coverage | No TaxCode, TaxRate, TaxAgency, or CompanyCurrency | A weekly full pass reads these lists. |
| Deletes in the change feed | A delete shows for 30 days only | Keep the poll running. A delete older than 30 days does not reach ERPNext. |
| Voids | QuickBooks does not mark a void. The record keeps a zero total and "Voided" in its private note. | The app reads this form as a void and cancels the ERPNext document. |
| Webhooks | IDs only, out of sequence, and no events for TaxCode, TaxRate, InventoryAdjustment, Attachable, CompanyInfo, or ExchangeRate | A webhook only makes the next poll start sooner. The app works without webhooks. |
| Record version (SyncToken) | An update needs the current version. A stale version gives error 5010. | The app reads the record again. |
| Request ID | Unique in the company, up to 50 characters | The app sends a request ID with each write. A repeated push gets the first answer, so QuickBooks makes no second record. |
| Access token | 1 hour | The app refreshes it before it expires. |
| Refresh token | 100 days from its last use, 5 years at most | The app refreshes the token of each idle connected connection once a day. The token expires only if that refresh fails, or if the scheduler stops for 100 days. Then click **Reconnect to QuickBooks**. |
| Reports | The app needs the accrual basis | The app asks each report for the accrual basis and refuses a report on the cash basis. |

## What the QuickBooks Online API cannot do

| API fact | Effect in the app |
| :- | :- |
| No delete for accounts, customers, suppliers, employees, classes, locations, terms, payment methods, and items. A record becomes inactive. | An inactive QuickBooks record becomes a disabled ERPNext record. |
| Item bundles are read-only. | QuickBooks bundles become Product Bundles. A change in ERPNext does not go to QuickBooks. |
| Tax codes and tax rates have no update or delete. | You map each tax code in the Map taxes step. A new ERPNext tax with no QuickBooks tax code goes to review. |
| Inventory adjustments exist only for US companies on Plus and Advanced, and have no query. | The move reads the adjustments of the last 29 days from the change feed. It reads each older adjustment by its ID from the inventory valuation detail report. If QuickBooks does not return the report or an adjustment, the run shows a warning. Outside the US, an adjustment is a Region Limit. |
| Item receipts are not in the API. | When the QuickBooks company uses item receipts, a bill moves no stock in ERPNext. Enter a Purchase Receipt for each item receipt. The app finds this mode by the QuickBooks account "Inventory Offset". |
| Recurring templates have no update. | Recurring templates come in one way only. |
| An attachment download link is valid for 15 minutes. | The app downloads each file just after it reads the link. An expired link gets one more read. |
| Tax ID numbers are masked. | The check of your data on the Move data step warns. Enter the tax IDs in ERPNext by hand. |
| No payroll data, no FIFO cost layers, no way to turn on multi-currency or sales tax, and no way to change the book close date. | Payroll does not move. The stock comes in with one valuation rate for each item. |
| A name is unique across customers, suppliers, and employees together (error 6240). | The check of your data on the Move data step lists each collision. An ERPNext party with such a name goes to review. |
| QuickBooks keeps only 3 legacy custom fields, all text, on Invoice, SalesReceipt, Estimate, CreditMemo, RefundReceipt, and PurchaseOrder. | A QuickBooks Field Map row can sync these fields. A legacy field gets 31 characters at most. |

## What ERPNext cannot represent

These QuickBooks records go to the [review page](review.md). The app posts nothing for them.

| Case | Review category |
| :- | :- |
| A transaction with a tax code that has no mapping | Tax Not Mapped |
| A price with more decimals than ERPNext keeps, when it changes the total | The app uses the line amount. If the totals still differ: Total Mismatch |
| A bundle line with no matching Product Bundle | Unsupported Structure |
| A line with a negative quantity on an invoice | Unsupported Structure |
| A deposit line with tax | Unsupported Structure |
| A change in a closed ERPNext period | Closed Period |
| A party whose ERPNext currency differs from the document currency | Unsupported Structure |
| A journal in a second currency | Unsupported Structure |
| A purchase of a stock item with no vendor | Unsupported Structure |
| An inventory adjustment that takes the stock below zero in ERPNext | Unsupported Structure |
| A discount line when discount accounting is off | Unsupported Structure |
| An inventory adjustment outside the US | Region Limit |
| An invoice with a deposit | Unsupported Structure |
| A journal with tax lines | Unsupported Structure |
| A stock item line with no quantity | Unsupported Structure |
| A shipping line | Unsupported Structure |
| A payment of invoices on two A/R or A/P accounts | Unsupported Structure |
| An opening balance on an account in a second currency | Unsupported Structure |
| An opening stock row with a quantity of zero or less and a value | Unsupported Structure |

## What QuickBooks Online cannot represent

In Two-way Sync, these ERPNext documents do not go to QuickBooks Online.

| Case | What the app does |
| :- | :- |
| Sales Order, Material Request, Supplier Quotation, Work Order | Excluded, with the reason. These documents have no ledger effect. |
| Delivery Note, Purchase Receipt | Review. QuickBooks moves the stock on the invoice or the bill. |
| Asset documents, Landed Cost Voucher, Subcontracting Receipt | Review |
| Stock Entry outside the US, a transfer between warehouses, and a Stock Entry on more than one account | Review |
| A row in a second warehouse | Review. QuickBooks keeps one location. |
| A batch or a serial number | Review |
| A unit of measure that is not the stock unit | Review |
| A new tax with no QuickBooks tax code | Review (Tax Not Mapped) |
| A tax included in the item rates | Review |
| A document with more than one QuickBooks tax code | Review |
| A custom field with no Field Map row | Not synced. The review page lists each such field. |
| A party name that QuickBooks has for another party type | Review |
| A party or a document in a second currency | Review |
| A document dated on or before the QuickBooks book close date | Review (Closed Period) |
| A discount on a document | Review |
| A POS invoice paid into more than one account, or not paid in full | Review |
| A payment with a deduction, a write-off, or a tax | Review |
| A Stock Reconciliation that changes the valuation rate | Review. QuickBooks adjusts only the quantity. |
| An invoice or a bill with a stock item, when ERPNext moved no stock for it | Review. Submit the Delivery Note or the Purchase Receipt, and the app sends the document. |
| An invoice with a Product Bundle | Review. QuickBooks would not move the stock of the bundle items. |
| A bill that moves stock, when QuickBooks uses item receipts | Review. The QuickBooks API has no item receipt. |
| A document made before Two-way Sync was enabled | Excluded, with the reason |
| An invoice or a bill with a write-off | Review. QuickBooks would keep the balance open. |
| A paid debit note (a return with a refund) | Review. A QuickBooks vendor credit would stay open. |

## Known limits of version 1

- QuickBooks Payments data, payroll data, and time activity do not move. QuickBooks Desktop is not supported.
- Each site needs its own Intuit developer app.
- One ERPNext company has one connection.
- After the migration, QuickBooks attachments that change come in once a day, not with each poll.
- An attachment on a QuickBooks record that the app did not sync does not come in. A file over the size limit of the connection does not come in.
- A QuickBooks budget for a customer or a location goes to review. An ERPNext Budget has no such field.
- A QuickBooks budget whose dates are not whole ERPNext fiscal years goes to review.
- A history import that crosses the end of a fiscal year: the check "Each account has the same balance today" shows differences until you post the Period Closing Voucher of the earlier year in ERPNext. Post it, then [run the check of the books again](modes.md#run-the-check-of-the-books-from-the-command-line).
- An open invoice or bill dated in a year that has no ERPNext Fiscal Year goes to review. Make the Fiscal Year, then click **Try again**.
- A recurring template of a type that the app submits at once, for example a transfer, goes to review. A template must stay a draft.
- A recurring schedule by weekday, by week of the month, or with a count of runs goes to review. So does a template that makes two documents.
- A merge in QuickBooks reaches the app only through a webhook. The app does not merge ERPNext records. A review item tells you to merge them by hand.
- An old credit in a payment stays as an unallocated advance next to the invoice. Match them in Payment Reconciliation.
- In Two-way Sync, a line sends its class only when classes map to cost centers. A location and a project do not go to QuickBooks.
- An ERPNext account that a user enables again after QuickBooks made it inactive does not go to QuickBooks. The push fails, and the Activity page shows the QuickBooks error.
- The check of your data and the check of the books read whole QuickBooks lists. A company with a very large list makes them long.
