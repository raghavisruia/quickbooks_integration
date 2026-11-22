# Review page

The app never posts a record that the other system cannot represent. The record goes to the QuickBooks Review page as a review item. This page tells you how to find the cause of each item and which action fixes it.

Open the page at `/desk/quickbooks-review`. You need the role QuickBooks Manager or System Manager to run an action. An Accounts Manager sees the items but not the actions.

## Use the review page

1. Select the connection in the **Connection** field.
2. Select a category tab. Each tab shows its count of open items.
3. Read the **Summary** of the item. It names the cause in one sentence.
4. Compare **QuickBooks Total** and **ERPNext Total** when the item has them.
5. Click the action that fits the cause.

Each action records the user and the time. A closed item leaves the list.

To act on many items, select the rows and click **Ignore selected** or **Try selected again**. The app checks your permission on each row first. Then the action runs as a background job. Click **Refresh** to see the result.

A yellow alert at the top lists each custom field that does not sync. To sync one, add a QuickBooks Field Map row for it.

## The actions

The row shows only the actions that fit the item.

| Action | What it does | Use it when |
| :- | :- | :- |
| Post as Journal Entry | Posts the amounts of the item on their accounts, with the party on the party line. An opening item posts against the temporary opening account on the opening date. | The item has amounts, and a Journal Entry is a correct record of them. |
| Link to an existing document | Maps the QuickBooks record to a submitted ERPNext document that you made. | You posted the record by hand in ERPNext. |
| Ignore with a reason | Closes the item. The record gets the status Excluded with your reason. A held edit keeps the current document. | The record must not come in, or you fixed it another way. |
| Try again | Reads the record again and maps it again. For an ERPNext document, it sends the document again. | You removed the cause, for example you mapped a tax code. |
| Keep QuickBooks | Maps the QuickBooks version over the ERPNext document. | Conflict items only. The QuickBooks version is correct. |
| Keep ERPNext | Sends the ERPNext version to QuickBooks. | Conflict items only. The ERPNext version is correct. |

Which actions show:

- An inbound item (a QuickBooks record): **Post as Journal Entry**, **Link**, **Ignore**, and **Try again**.
- An outbound item (an ERPNext document): **Ignore** and **Try again**.
- A Conflict item: **Keep QuickBooks** and **Keep ERPNext**. Decide each conflict on its own. A bulk action does not accept them.

Rules of the actions:

- **Link** accepts the document type of the record, a Journal Entry, or a Payment Entry. The document must be submitted, in the connection company, and not mapped to another QuickBooks record. **Link** is refused for an Edit Held item, for an item of an opening document, and for a budget, a recurring template, or an attachment.
- **Try again** works only for a transaction. An opening item cannot be tried again. Use **Post as Journal Entry** for it.
- **Post as Journal Entry** does not post opening stock. Enter the stock in a Stock Reconciliation, then link it. It also refuses an account in another currency. Post that item by hand.
- A budget, a recurring template, or an attachment links to no posting. Make it by hand, then ignore the item.

## Unsupported Structure

**Cause:** The record has a structure that the other system cannot hold. The summary names the structure. Examples from QuickBooks Online:

- A bundle line with no matching Product Bundle in ERPNext.
- A line with a negative quantity on an invoice.
- A deposit line with tax.
- A party whose ERPNext currency differs from the document currency.
- A discount line when discount accounting is off in Selling Settings.
- A ledger entry that no API record carries, for example a sales tax payment.
- A merge of two records in QuickBooks.
- A budget or a recurring template with a form that ERPNext does not have.
- An invoice with a deposit, a journal with tax lines, a stock item line with no quantity, or a shipping line.
- A payment of invoices on two A/R or A/P accounts.
- An opening balance on an account in a second currency, or an opening stock row with a quantity of zero or less.

Examples from ERPNext, in Two-way Sync:

- A Delivery Note, a Purchase Receipt, an asset document, or a Landed Cost Voucher.
- A row with a batch or serial number, a second warehouse, or a unit that is not the stock unit.
- A party name that QuickBooks has for another party type.
- A document in a second currency, or a new party or account in a second currency.
- An invoice or a bill with a write-off, or a paid debit note.

**Fix:**

1. If you can remove the cause in ERPNext, remove it. For example, make the Product Bundle, or turn on discount accounting. Then click **Try again**.
2. If the item has amounts and a Journal Entry is correct, click **Post as Journal Entry**.
3. If you post the record by hand in ERPNext, click **Link to an existing document**.
4. For an ERPNext document, post it in QuickBooks Online by hand. Then click **Ignore with a reason**.
5. For a merge, merge the two ERPNext records by hand. Then click **Ignore with a reason**.

## Tax Not Mapped

**Cause:** The record uses a tax code or a tax rate with no mapping. The app holds the record until you map the tax. Summaries:

- "The QuickBooks tax code {0} has no mapping, so map it in the Mapping step."
- "The QuickBooks tax rate {0} has no account in the mapped tax codes."
- "The tax {0} has no QuickBooks tax code, so map it in the Mapping step." (an ERPNext document)

**Fix:**

1. Open the Mapping step of QuickBooks Setup.
2. Click **Reload tax codes** if the code is new.
3. Select the templates for the tax code. For a rate, make sure that the template has a row with the account of the rate.
4. Click **Save & continue**.
5. On the review page, select the items and click **Try selected again**.

## Total Mismatch

**Cause:** The total of the document differs between the two systems after the app built it. The app never posts a rounding difference. The item shows the two totals.

A Total Mismatch from the opening balances means that QuickBooks holds more on an account than its report rows show. The summary ends with "QuickBooks has {0} more on {1} than its report rows." The reconciliation subtracts the amount of an open item.

**Fix:**

- For a transaction, find the line that rounds. For example, a price with more decimals than ERPNext keeps. Post the document by hand with the QuickBooks total, then click **Link to an existing document**.
- For an ERPNext document, correct the amount in QuickBooks Online by hand. Then click **Ignore with a reason**.
- For an opening difference, post the amount with a party or a stock document. Then click **Ignore with a reason**. **Post as Journal Entry** refuses this item.

## Conflict

**Cause:** One record changed in QuickBooks Online and in ERPNext after the last sync. The conflict rule decides which version stays. The app makes a Conflict item for each conflict. Only the rule **Hold for manual review** leaves the item open.

**Fix:**

1. Compare the two versions. Open the ERPNext document and the QuickBooks record.
2. Click **Keep QuickBooks** or **Keep ERPNext**.

While a conflict is open, the record does not sync in either direction.

## Edit Held

**Cause:** A synced QuickBooks transaction changed, and the app did not apply the edit. Summaries:

- "QuickBooks changed this record, so check the change with {0} {1}." The edit rule is **Hold all edits for review**.
- "{0} {1} has payments, so apply the QuickBooks change by hand." The app does not cancel the invoice, because ERPNext unlinks the payments of a cancelled invoice.
- "Other documents link to {0} {1}, so cancel them first, then try again."

**Fix:**

- To apply the edit, click **Try again**. The app cancels the document and posts an amended document.
- To keep the current document, click **Ignore with a reason**. The app takes the QuickBooks version, so a later read does not post the edit.
- For an invoice with payments, apply the change by hand in ERPNext. Then click **Ignore with a reason**.
- For a document with links, cancel the linked documents first. Then click **Try again**.

## Closed Period

**Cause:** The date of the record is in a closed period. Summaries:

- "The date {0} is in a closed ERPNext period, so the document cannot post." A period is closed on or before the frozen date of the company. It is also closed on or before the last Period Closing Voucher, and in a closed Accounting Period.
- "{0} {1} is in a closed ERPNext period, so QuickBooks cannot change it."
- "The document is dated on or before the QuickBooks book close date {0}, so QuickBooks refuses it." (an ERPNext document)

**Fix:**

- If the period must stay closed, post a correction in an open period by hand. Then click **Ignore with a reason**.
- If you can open the period, open it. Then click **Try again**.

## Missing Mapping

**Cause:** An ERPNext document refers to a record that has no QuickBooks record. This category is for Two-way Sync. Summaries:

- "{0} {1} is not in QuickBooks yet, so the payment waits for it."
- "{0} {1} has no QuickBooks record, so map it first."
- "{0} {1} is kept out of QuickBooks, so the document cannot go."

**Fix:**

1. Make sure that the referenced document goes to QuickBooks. Find its row in the Sync Monitor, and fix its own review item or failure first.
2. If you ignored the referenced master, it stays out of QuickBooks. Post the document in QuickBooks by hand, then click **Ignore with a reason**.
3. When the referenced record is in QuickBooks, click **Try again**.

## Region Limit

**Cause:** QuickBooks keeps the record type only for US companies. Version 1 has one such case: an InventoryAdjustment in a company outside the US. Summary: "Region Limit: QuickBooks keeps {0} for US companies only, so post it by hand."

**Fix:**

1. Post the stock change in ERPNext by hand, for example with a Stock Reconciliation.
2. Click **Link to an existing document**, or click **Ignore with a reason**.

## Conflict rules (D17)

The **Conflict Rule** is a setting on the tab **Sync Rules** of the connection.

| Rule | Which version stays |
| :- | :- |
| QuickBooks wins (default) | The QuickBooks version. The ERPNext change is replaced. |
| ERPNext wins | The ERPNext version. It goes to QuickBooks. |
| Latest change wins | The version with the later change time. The app converts the QuickBooks time to the time zone of the site. |
| Hold for manual review | Neither. The record waits on the review page for **Keep QuickBooks** or **Keep ERPNext**. |

Each conflict gets a Conflict item. The first three rules close it at once, so it is a record of the decision.

## Edit rule (D18)

The **Edit Rule** is a setting on the tab **Sync Rules** of the connection.

| Rule | What happens to an edit of a synced QuickBooks transaction |
| :- | :- |
| Cancel and amend (default) | The app cancels the ERPNext document and posts an amended document. |
| Hold all edits for review | The edit goes to the review page as Edit Held. The document does not change. |

With each rule, these edits go to review: an edit in a closed ERPNext period, an edit of an invoice with payments, and an edit of a document that other documents link to. Under each rule, a void or a delete in QuickBooks cancels the document, except in a closed ERPNext period.
