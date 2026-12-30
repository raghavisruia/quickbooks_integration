# Review page

The app never posts a record that the other system cannot represent. The record goes to the QuickBooks Review page as a review item. This page tells you how to find the cause of each item and which action fixes it. It also describes the Activity page, which shows the sync status of each record.

Open **Exceptions** in the QuickBooks sidebar. You need the role QuickBooks Manager or System Manager to run an action. An Accounts Manager sees the items but not the actions. A blue alert says so.

## Use the review page

1. Select the connection in the **Connection** field.
2. Select a category tab. Each tab shows its count of open items. A tab shows only when its category has open items.
3. Read the **Summary** of the item. It names the cause in one sentence. Hold the pointer on a cut summary to read all of it.
4. Open the record from the **Document** column. It links the ERPNext document, the QuickBooks record, or both.
5. Compare **QuickBooks Total** and **ERPNext Total**. A dash means that the item has no such total.
6. Click the action that fits the cause.

Each action records the user and the time. A toast tells you the result. For example, "The record is still in review." shows the new summary. A closed item leaves the list. While the page is visible, it reads the items again every 30 seconds.

To act on many items:

1. Tick the rows.
2. Click **Ignore selected** or **Try selected again** above the table.
3. Confirm. The question gives the number of rows that take the action. A ticked row that does not take the action is left out.

The app checks your permission on each row first. Then the action runs as a background job. When the job ends, a toast gives the counts, for example "2 items went through. 1 item failed.", and the page reads the items again. Each failure also adds a comment to its review item.

The form of a review item has the button **Open in QuickBooks Review**. It opens the page on that one item. Click **Show all items** to see the rest.

A yellow alert at the top counts the custom fields that do not sync. Click **Show the fields** to list them. To sync one, click **Map fields**. It opens the custom fields of the Company step, where **Map** opens the dialog for that field.

## The actions

The row shows only the actions that fit the item. The buttons **Link…** and **Ignore…** open a dialog first. **Keep QuickBooks** and **Keep ERPNext** ask you to confirm, because each one replaces the change of the other system.

| Action | What it does | Use it when |
| :- | :- | :- |
| Post as Journal Entry | Posts the amounts of the item on their accounts, with the party on the party line. An opening item posts against the opening balance account on the opening date. | The item has amounts, and a Journal Entry is a correct record of them. |
| Link to an existing document | Maps the QuickBooks record to a submitted ERPNext document that you made. | You posted the record by hand in ERPNext. |
| Ignore with a reason | Closes the item. The record gets the status Excluded with your reason. A held edit keeps the current document. | The record must not come in, or you fixed it another way. |
| Try again | Reads the record again and maps it again. For an ERPNext document, it sends the document again. | You removed the cause, for example you mapped a tax code. |
| Keep QuickBooks | Maps the QuickBooks version over the ERPNext document. | Conflict items only. The QuickBooks version is correct. |
| Keep ERPNext | Sends the ERPNext version to QuickBooks. | Conflict items only. The ERPNext version is correct. |

Which actions show:

- An inbound item (a QuickBooks record): **Ignore**, and each of **Try again**, **Post as Journal Entry**, and **Link** that the rules below allow.
- An outbound item (an ERPNext document): **Try again** and **Ignore**.
- A Conflict item: **Keep QuickBooks** and **Keep ERPNext**. Decide each conflict on its own. A bulk action does not accept them.

Rules of the actions:

- **Link** accepts the document type of the record, a Journal Entry, or a Payment Entry. Opening stock accepts a Stock Reconciliation or a Journal Entry. The dialog lists only these types. The document must be submitted, in the connection company, and not mapped to another QuickBooks record. **Link** is refused for an Edit Held item, for an item of an opening document, and for a budget, a recurring template, or an attachment.
- **Try again** works only for a transaction. An opening item cannot be tried again. Use **Post as Journal Entry** for it.
- **Post as Journal Entry** shows only when the item has amounts that balance. It does not post opening stock. Enter the stock in a Stock Reconciliation, then link it. It also refuses an account in another currency. Post that item by hand.
- A budget, a recurring template, or an attachment links to no posting. Make it by hand, then ignore the item.

## Unsupported Structure

The page calls this category **Cannot copy as is**. The review item form shows **Unsupported Structure**.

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
- An address of a customer, supplier or employee that the site refuses, for example a state or a ZIP that TaxJar or USA Compliance cannot read. The party moves without it. Correct the address in QuickBooks, or add it in ERPNext and click **Ignore with a reason**. An address that moves later closes its item.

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

The page calls this category **Tax code not mapped**. The review item form shows **Tax Not Mapped**.

**Cause:** The record uses a tax code or a tax rate with no mapping. The app holds the record until you map the tax. Summaries:

- "The QuickBooks tax code {0} has no mapping, so map it in the Map taxes step."
- "The QuickBooks tax rate {0} has no account in the mapped tax codes."
- "The tax {0} has no QuickBooks tax code, so map it in the Map taxes step." (an ERPNext document)

In these summaries, "the Mapping step" is the **Map taxes** step of QuickBooks Setup.

**Fix:**

1. Open the **Map taxes** step of QuickBooks Setup.
2. Click **Load again** if the code is new.
3. Select the templates for the tax code. For a rate, make sure that the template has a row with the account of the rate.
4. Click **Save & continue**.
5. On the review page, tick the items and click **Try selected again**.

## Total Mismatch

The page calls this category **Totals differ**. The review item form shows **Total Mismatch**.

**Cause:** The total of the document differs between the two systems after the app built it. The app never posts a rounding difference. The item shows the two totals.

A Total Mismatch from the opening balances means that QuickBooks holds more on an account than its report rows show. The summary ends with "QuickBooks has {0} more on {1} than its report rows." The check of the books subtracts the amount of an open item.

**Fix:**

- For a transaction, find the line that rounds. For example, a price with more decimals than ERPNext keeps. Post the document by hand with the QuickBooks total, then click **Link to an existing document**.
- For an ERPNext document, correct the amount in QuickBooks Online by hand. Then click **Ignore with a reason**.
- For an opening difference, post the amount with a party or a stock document. Then click **Ignore with a reason**. This item does not show **Post as Journal Entry**.

## Conflict

The page calls this category **Changed on both sides**. The review item form shows **Conflict**.

**Cause:** One record changed in QuickBooks Online and in ERPNext after the last sync. The conflict rule decides which version stays. The app makes a Conflict item for each conflict. Only the rule **Hold for manual review** leaves the item open.

The summary of an open Conflict item: "{0} {1} changed in QuickBooks and in ERPNext, so keep one of the two versions." A closed item names the rule and its result, for example "QuickBooks wins: The QuickBooks version stays, and the ERPNext change is replaced."

**Fix:**

1. Compare the two versions. Open the ERPNext document and the QuickBooks record from the **Document** column.
2. Click **Keep QuickBooks** or **Keep ERPNext**.

While a conflict is open, the record does not sync in either direction.

## Edit Held

The page calls this category **Changed after posting**. The review item form shows **Edit Held**.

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

The page calls this category **Closed period**. The review item form shows **Closed Period**.

**Cause:** The date of the record is in a closed period. Summaries:

- "The date {0} is in a closed ERPNext period, so the document cannot post." A period is closed on or before the frozen date of the company. It is also closed on or before the last Period Closing Voucher, and in a closed Accounting Period.
- "{0} {1} is in a closed ERPNext period, so QuickBooks cannot change it."
- "The document is dated on or before the QuickBooks book close date {0}, so QuickBooks refuses it." (an ERPNext document)

**Fix:**

- If the period must stay closed, post a correction in an open period by hand. Then click **Ignore with a reason**.
- If you can open the period, open it. Then click **Try again**.

## Missing Mapping

The page calls this category **Account not mapped**. The review item form shows **Missing Mapping**.

**Cause:** An ERPNext document refers to a record that has no QuickBooks record. This category is for Two-way Sync. Summaries:

- "{0} {1} is not in QuickBooks yet, so the payment waits for it."
- "{0} {1} has no QuickBooks record, so map it first."
- "{0} {1} is kept out of QuickBooks, so the document cannot go."

**Fix:**

1. Make sure that the referenced document goes to QuickBooks. Find its row on the [Activity page](#the-activity-page), and fix its own review item or failure first.
2. If you ignored the referenced customer, supplier, item, or account, it stays out of QuickBooks. Post the document in QuickBooks by hand, then click **Ignore with a reason**.
3. When the referenced record is in QuickBooks, click **Try again**.

## Region Limit

The page calls this category **Not supported in this country**. The review item form shows **Region Limit**.

**Cause:** QuickBooks keeps the record type only for US companies. Version 1 has one such case: an InventoryAdjustment in a company outside the US. Summary: "The app posts a {0} only for a US QuickBooks company, so post this one in ERPNext by hand."

**Fix:**

1. Post the stock change in ERPNext by hand, for example with a Stock Reconciliation.
2. Click **Link to an existing document**, or click **Ignore with a reason**.

## Conflict rules (D17)

Set the conflict rule in **Sync rules** on the Go live step of QuickBooks Setup, as **When both systems change a record**. The QuickBooks Connection form shows the same rule as **Conflict Rule** on the tab **Sync Rules**.

| Rule | Which version stays |
| :- | :- |
| QuickBooks wins (default) | The QuickBooks version. The ERPNext change is replaced. |
| ERPNext wins | The ERPNext version. It goes to QuickBooks. |
| Latest change wins | The version with the later change time. The app converts the QuickBooks time to the time zone of the site. |
| Hold for manual review | Neither. The record waits on the review page for **Keep QuickBooks** or **Keep ERPNext**. |

Each conflict gets a Conflict item. The first three rules close it at once, so it is a record of the decision.

## Edit rule (D18)

Set the edit rule in **Sync rules** on the Go live step of QuickBooks Setup, as **When a synced document changes in QuickBooks**. The QuickBooks Connection form shows the same rule as **Edit Rule** on the tab **Sync Rules**.

| Rule | What happens to an edit of a synced QuickBooks transaction |
| :- | :- |
| Cancel and amend (default) | The app cancels the ERPNext document and posts an amended document. |
| Hold all edits for review | The edit goes to the review page as Edit Held. The document does not change. |

With each rule, these edits go to review: an edit in a closed ERPNext period, an edit of an invoice with payments, and an edit of a document that other documents link to. Under each rule, a void or a delete in QuickBooks cancels the document, except in a closed ERPNext period.

## The Activity page

The Activity page shows the sync status of each record of one QuickBooks company. Use it to find a failed record, read its reason, and try it again.

Open **Activity** in the QuickBooks sidebar. Each user who can read a QuickBooks Connection can open the page. To retry or resume, you need the permission to change the connection, for example the role QuickBooks Manager.

While the page is open, it reads the data again every 30 seconds.

### The head

- "Checked" and a time: the last successful check of QuickBooks. Before the first check, the head says "Not checked yet".
- **Refresh** (the icon): reads the page data again.
- **Export**: downloads an Excel file with each row that matches the filters and the tab, on all pages. The file has the page columns, and also Currency, Reason, and QuickBooks ID. Its name is "QuickBooks Sync - {company} - {tab}.xlsx". One export holds at most 10,000 rows. With more rows, **Export** is disabled, and its tooltip says "This tab holds {n} records. One export holds at most 10,000. Narrow the filters first." With no rows, it says "There is nothing here to export."

The page menu also holds **Refresh** and **Export**, because a phone hides the head buttons. It also links the lists behind the page: **Record Map**, **Sync Runs**, **Review Items**, **Webhook Events**, **Tax Maps**, and **Connections**. Each list except **Connections** opens filtered to the connection.

### The alerts

An alert shows only when one of these is true:

| Alert | Cause | What to do |
| :- | :- | :- |
| "Sync is paused." | A user paused the connection. | Click **Resume**. The page says "Sync runs again." A user who cannot change the connection sees "A QuickBooks Manager can resume it." instead of the button. |
| "The last check of QuickBooks failed:" and the reason | The last check of QuickBooks did not end. | Read the reason. If QuickBooks refused the access, click **Reconnect**. It opens the Connect step of QuickBooks Setup. Then click **Connect again**. |
| "You used {n}% of this month's QuickBooks limit. ERPNext now checks QuickBooks less often." | The QuickBooks calls of this month are above 90 % of the budget. | Wait for the next month, or set a higher **Monthly Call Budget** on the QuickBooks Connection form. |

### The filters

| Filter | Use |
| :- | :- |
| **Company** | The ERPNext company of the connection. |
| **From**, **To** | The dates of the last sync. |
| **Type** | The record type in plain words, for example Invoice or Bill payment. |
| **Direction** | **All**, **To QuickBooks**, or **From QuickBooks**. |

### The stat cards

The stat cards show the number of records for each status, in three groups, as on the TaxJar Transaction Sync page. Click a card to open its tab. Each status keeps its color, also at zero.

| Group | Cards |
| :- | :- |
| **All Records** | **All Records** |
| **In Scope** | **Failed**, **In Review**, **Queued**, **Synced** |
| **Out of Scope** | **Excluded** |

### The tabs

The tabs are **All Records**, **Failed**, **In Review**, **Queued**, **Synced**, and **Excluded**. The **In Review** tab also holds each record with the status **Conflict**.

### The columns

Each column has a search box.

| Column | Content |
| :- | :- |
| **Date** | The date of the last sync. |
| **Activity** | The two logos with an arrow, in the direction of the sync. A logo opens the record in its system; a faint logo means that the record is not in that system yet. |
| **Type** | The ERPNext type of the record, for example **Sales Invoice**. Hold the mouse on it to see the QuickBooks type. |
| **Party** | The customer, the supplier, or the employee. |
| **Amount** | The total of the document, in its currency. |
| **Transaction Status** | **Draft**, **Submitted**, or **Cancelled**: the state of the ERPNext document. |
| **Sync Status** | **Synced**, **Queued**, **Failed**, **In Review**, **Conflict**, **Excluded**, **Not synced**, **Failed to cancel**, **Not sent**, or **Submit to Sync**. |

A cancelled document that reached the other system shows **Synced**. **Not sent** (orange) is a queued record that waits longer than a sync takes, so its sync job is not running. Select it and click **Resync**.

### The hover card

Hold the pointer on the status of a row. The hover card shows:

- The reason of the status. A synced row shows "Synced" and the time.
- **Open the review item**: for a record in review. It opens the review item. Its form has the button **Open in QuickBooks Review**.
- **Activity log**: opens the QuickBooks API Log of the connection, filtered to the time around the last sync.
- **Open in QuickBooks**: opens the record in QuickBooks Online.

### Retry

**Retry** shows above the table, on the tabs **All** and **Failed**. Beside it, "{n} selected" counts the ticked rows.

1. Tick the failed rows.
2. Click **Retry**.
3. Confirm "Retry {n} records with QuickBooks?". The count is the number of rows that can be tried again, not the number of ticks.

The page says "QuickBooks tries {n} records again." With no row ticked, the tooltip of **Retry** says "Select the failed records to retry." When no ticked row can be tried again, it says "Only a failed record can be tried again."

### Paging

The foot of the table has **Rows** with **20**, **50**, or **100**. It also has "Page {x} of {y}" and the arrows for the previous and the next page.

### Empty and error states

- "No records yet": the **All** tab has no row and no filter is set. Each record shows here after its first sync.
- "Nothing failed": the **Failed** tab has no row.
- "Nothing to review": the **In Review** tab has no row. No record waits for your decision.
- "No records here": no row matches the filters and the tab. Click **Show all records** to clear the filters.
- "No QuickBooks company yet", or "{company} has no QuickBooks connection": click **Open QuickBooks Setup**.
- "The page could not load": read the message, then click **Try again**.
