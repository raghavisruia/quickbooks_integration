# Modes

Each QuickBooks Connection has one mode. The mode decides which data moves, and in which direction. This page explains each mode, how to choose it, the pause, the QuickBooks row on a document, and how to move to ERPNext only.

The modes are steps of one sequence:

```text
Not Started -> Migrate -> One-way Sync -> Two-way Sync
```

A connection can go to a higher mode only in this sequence. It can go to a lower mode at any time.

## Why the modes are steps

A business that leaves QuickBooks Online usually keeps it for some weeks. The accountants compare the two systems, and the users learn ERPNext. During this assessment period, the two systems must show the same numbers.

The app starts from a fixed point: the opening balances on the opening date. Each later change then moves from one system to the other. If the opening balances are wrong, each later change keeps the error. So a sync mode starts only after the migration is complete and the books match.

## Choose the mode

You choose the mode on the **Go live** step of [QuickBooks Setup](setup-wizard.md#go-live):

| Choice on the Go live step | Mode |
| :- | :- |
| **Keep QuickBooks in sync** off | Migrate |
| **Keep QuickBooks in sync** on, **Direction** **QuickBooks → ERPNext** | One-way Sync |
| **Keep QuickBooks in sync** on, **Direction** **Both ways** | Two-way Sync |

Click **Activate** to save the choice.

Before the books match, **Keep QuickBooks in sync** is read-only and says "Sync can start only when the books match." Fix the differences first. See the Move data step in [the setup wizard](setup-wizard.md#move-data).

To change the mode later:

1. Open **QuickBooks Setup**. The summary opens.
2. On the row of the company, click **Edit**.
3. Click the caption **Go live**.
4. Change the choice and click **Activate**.

The row on the summary shows the sync: **Sync is off**, **QuickBooks → ERPNext**, or **Both ways**.

Before you select **Both ways**, open **Sync rules** and decide the rule **When both systems change a record**. Also tell the users which system to use for new documents.

## Migrate

The Company step sets this mode when it saves the start date. The migration runs once, from the Move data step.

**What Migrate does:**

- It brings each list that exists in QuickBooks Online: accounts, customers, suppliers, employees, items, classes, locations, terms, payment methods, tax codes, and the other lists.
- It posts the opening balance of each balance sheet account on the opening date. If the opening date is in the middle of a fiscal year, it also posts the year-to-date balance of each income and expense account. Earlier years go to retained earnings.
- It brings each open customer invoice and supplier bill as an opening invoice, with the outstanding amount.
- It brings the unapplied payments and credits as advances of the party.
- It brings the employee advances and payables as opening Journal Entries.
- It brings the stock with a Stock Reconciliation on the opening date. Each QuickBooks item that tracks quantity becomes a stock item with the FIFO valuation method.
- With **Bring older transactions** on, it brings each transaction after the opening date as a real ERPNext document.
- It brings the budgets, the recurring templates, and the attachments.

**What Migrate does not do:**

- It does not read the changes that users make in QuickBooks Online after the migration.
- It sends nothing to QuickBooks Online.

At the end, the app marks the migration complete. It stores the time when the migration read its data. The first check of a sync mode reads only what changed after that time.

A document shows no QuickBooks row in Migrate mode.

## One-way Sync

One-way Sync is Migrate, plus each change in QuickBooks Online comes into ERPNext. Select **QuickBooks → ERPNext** on the Go live step.

**How the app finds a change:**

- **With webhooks** (the Webhook Verifier Token is entered): QuickBooks tells ERPNext about each change, and ERPNext reads only that record, at once. ERPNext also reads the QuickBooks change feed every 6 hours, as a safety net.
- **If the webhooks miss changes:** when the safety net finds a change that no webhook announced, ERPNext reads the change feed every 15 minutes, and the Activity page shows an alert, until the webhooks bring each change again.
- **Without webhooks:** ERPNext reads the change feed every 15 minutes.
- **After a failed check**, the next check waits longer: the wait doubles after each failed check, up to 6 hours.
- **If QuickBooks refuses the sign-in**, no check and no retry runs until you connect to QuickBooks again. The Activity page shows one alert with **Reconnect**.
- A weekly full pass reads the lists that the change feed does not carry, for example the tax codes and the tax rates.
- **QuickBooks** > **Sync Now** on the QuickBooks Connection form starts a check at once.

**What happens to each change:**

| Change in QuickBooks Online | Result in ERPNext |
| :- | :- |
| A new transaction | A new submitted document. The QuickBooks document number is its name when the number is free. |
| An edit of a synced transaction | The app cancels the document and posts an amended document. The edit rule can hold each edit for review. |
| A void or a delete | The app cancels the document. |
| A change of a customer, a supplier, an item, or an account | The app updates the record. A record that QuickBooks makes inactive is disabled in ERPNext. |
| A record that ERPNext cannot represent | A review item. The app posts nothing. |

The edit rule is **When a synced document changes in QuickBooks** in **Sync rules**:

- **Cancel and amend** (default): the app cancels and amends the document.
- **Hold all edits for review**: each edit goes to the review page as Edit Held. A void still cancels the document.

Under each edit rule, these edits go to review: an edit in a closed ERPNext period, an edit of an invoice with payments, and an edit of a document that other documents link to.

**What One-way Sync does not do:**

- It sends nothing to QuickBooks Online. A document that a user makes in ERPNext stays in ERPNext.
- It does not post or amend a record dated on or before the opening date. The opening balances hold those records. A change to one goes to review.

A failed record that QuickBooks marks as temporary, for example a throttle, gets up to 5 retries, with a longer wait after each try: 5 minutes, 30 minutes, 2 hours, 6 hours, and a day. One run tries at most 50 records of a connection. After the fifth try, a person clicks **Resync** or **Try again**.

## Two-way Sync

Two-way Sync is One-way Sync, plus each document that a user submits in ERPNext goes to QuickBooks Online. Select **Both ways** on the Go live step.

**What goes to QuickBooks Online:**

- Each submitted document of a type that QuickBooks can keep. Examples: Sales Invoice, Purchase Invoice, Payment Entry, and Journal Entry. A draft does not go. Its QuickBooks row shows **Submit to sync**.
- Each change of a customer, a supplier, an item, or an account.
- A cancel in ERPNext. It becomes a void in QuickBooks, or a delete where QuickBooks has no void.
- The attachments of synced documents, when **Copy attachments** is on.

The app sends the ERPNext tax amounts to QuickBooks as an override, so QuickBooks does not calculate the tax again.

**What does not go to QuickBooks Online:**

- A document made before you turned on Two-way Sync. The field **Two-way Sync Enabled On** on the connection form keeps that time. The Activity page shows such a document as **Excluded**, with the reason.
- A document type with no QuickBooks form and no ledger effect, for example a Sales Order or a Material Request. Its status is **Excluded**, with the reason.
- A document that QuickBooks cannot represent, for example a Delivery Note or a row with a batch number. It goes to the review page. See [the limits](limits.md#what-quickbooks-online-cannot-represent).

**Conflicts:** In Two-way Sync, one record can change in both systems before a sync. The rule **When both systems change a record** decides which version stays. See [the conflict rules](review.md#conflict-rules-d17).

## Move to a lower mode

On the Go live step, select **QuickBooks → ERPNext**, or turn off **Keep QuickBooks in sync**. Then click **Activate**.

- From Two-way Sync to One-way Sync: the app stops sending documents. A document that waits to go gets the status **Excluded** with the reason "Two-way sync was off when the document was to go to QuickBooks."
- From a sync mode to Migrate: the checks of QuickBooks stop.
- A later move back to Two-way Sync sets a new **Two-way Sync Enabled On** time. The documents made between the two times do not go to QuickBooks Online.

The field **Mode** on the tab **Mode** of the QuickBooks Connection form also sets the mode. A sync mode on the form shows **Sync Not Available** until the migration is complete and the books match.

## Pause

A pause stops the jobs of one connection and keeps its mode.

1. Open the QuickBooks Connection form.
2. Click **QuickBooks** > **Pause**.

While the connection is paused:

- No check of QuickBooks runs. The Activity page shows the alert "Sync is paused." The card of the company on the Connections page shows **Paused**.
- No retry runs, and the weekly full pass skips the connection.
- A document that must go to QuickBooks gets the status **Failed** with a retry. It goes after you resume.

To resume, click **Resume** on the alert of the Activity page. You can also click **QuickBooks** > **Resume** on the connection form.

## The QuickBooks row on a document

In a sync mode, the form of a synced document shows a **QuickBooks** row in its sidebar. The row has the QuickBooks logo and a status badge. Hold the pointer on the badge to read the reason, or the time of the last sync, with one link. For a failed document, the hover card also has **Retry** when you can change the connection.

The row shows on these forms: Sales Invoice, Payment Entry, Quotation, Purchase Invoice, Purchase Order, Journal Entry, Stock Reconciliation, and Stock Entry. The row does not show when the company has no QuickBooks connection, or when the connection is in Migrate mode.

| Status | Meaning |
| :- | :- |
| **Synced** | The document is the same in the two systems. The hover card says "Synced" and the time, with **Open in QuickBooks**. |
| **Queued** | The document waits to sync. The hover card says "Waiting to sync with QuickBooks." |
| **Failed** | The sync failed. The hover card gives the reason. Fix the cause, then click **Retry** on the hover card, or **QuickBooks** > **Retry** in the toolbar. |
| **In review** | The document is on the review page. The hover card has **Open the review item**. |
| **Conflict** | The document changed in the two systems. The hover card has **Open the review item**. Decide the conflict there. |
| **Excluded** | The document does not sync. The hover card gives the reason, for example a document made before Two-way Sync. |
| **Submit to sync** | A draft in Two-way Sync. Submit the document to send it to QuickBooks. |
| **Cancelled** | The document is cancelled. The hover card says "Cancelled in both systems." or "Cancelled in ERPNext only." |
| **Failed to cancel** | QuickBooks did not void the record. The hover card gives the reason. Click **Retry** on the hover card, or **QuickBooks** > **Retry**. |

The **QuickBooks** group of the toolbar has two buttons:

- **Retry**: tries a failed document again. It shows only for a **Failed** status, and only for a user who can change the connection. Other users read "A QuickBooks Manager can try it again." in the hover card.
- **View Log**: opens the QuickBooks API Log list of the connection.

The row changes when a job changes the status. You do not reload the form.

## Move to ERPNext only

At the end of the assessment period, ERPNext becomes the only system.

1. Stop the recurring templates in QuickBooks Online that ERPNext must run.
2. Open the Go live step. Under **Recurring documents**, select the matching documents.
3. Make sure that the review page has no open item that you need.
4. Run the check of the books with the command in the next section. Read the result on the Reconciliation page.
5. To stop the sync, turn off **Keep QuickBooks in sync**.
6. Click **Activate**.
7. Optional: click **QuickBooks** > **Disconnect** on the QuickBooks Connection form. The app revokes the token at Intuit and removes the saved tokens.

Each recurring document keeps its start date. ERPNext makes no document for a date in the past.

The migrated documents stay in ERPNext after a disconnect.

### Run the check of the books from the command line

A system administrator can run the check with bench. The command exits with a non-zero code when the books do not match.

```bash
bench --site your-site.example.com execute quickbooks_integration.reconcile.run.run --kwargs "{'connection': 'QBC-0001'}"
```

Replace `QBC-0001` with the name of your connection.
