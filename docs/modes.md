# Modes

Each QuickBooks Connection has one mode. The mode decides which data moves, and in which direction. This page explains each mode, how to move between them, the pause, and the Final Move.

The modes are steps of one path:

```text
Not Started -> Migrate -> One-way Sync -> Two-way Sync
```

A connection can go to a higher mode only in this sequence. It can go to a lower mode at any time.

## Why the modes are steps

A business that leaves QuickBooks Online usually keeps it for some weeks. The accountants compare the two systems, and the users learn ERPNext. During this assessment period, the two systems must show the same numbers.

The app starts from a fixed point: the opening balances on the opening date. Each later change then moves from one system to the other. If the opening balances are wrong, each later change keeps the error. So a sync mode starts only after the migration is complete and the reconciliation passes.

## Migrate

The Dates and Mode step of the wizard sets this mode. The migration runs once, from the Migrate step.

**What Migrate does:**

- It brings each master that exists in QuickBooks Online: accounts, customers, suppliers, employees, items, classes, locations, terms, payment methods, tax codes, and the other lists.
- It posts the opening balance of each balance sheet account as of the opening date. If the opening date is in the middle of a fiscal year, it also posts the year-to-date balance of each income and expense account. Earlier years go to retained earnings.
- It brings each open customer invoice and supplier bill as an opening invoice, with the outstanding amount.
- It brings the unapplied payments and credits as advances of the party.
- It brings the employee advances and payables as opening Journal Entries.
- It brings the stock with a Stock Reconciliation on the opening date. Each QuickBooks item that tracks quantity becomes a stock item with the FIFO valuation method.
- With a history start date, it brings each transaction after the opening date as a real ERPNext document.
- It brings the budgets, the recurring templates, and the attachments.

**What Migrate does not do:**

- It does not read the changes that users make in QuickBooks Online after the migration.
- It sends nothing to QuickBooks Online.

At the end, the app marks the migration complete. It stores the time when the migration read its data. The first poll of a sync mode reads only what changed after that time.

## One-way Sync

One-way Sync is Migrate, plus each change in QuickBooks Online comes into ERPNext.

**How the app finds a change:**

- A poll reads the QuickBooks change feed (CDC) at the poll interval of the connection. The default interval is 5 minutes.
- A webhook from Intuit, when you set one up, makes the next poll start sooner. The app works without webhooks.
- A daily full pass reads the lists that the change feed does not carry, for example the tax codes and the tax rates.
- **Sync Now** on the connection form queues a poll at once.

**What happens to each change:**

| Change in QuickBooks Online | Result in ERPNext |
| :- | :- |
| A new transaction | A new submitted document. The QuickBooks document number is its name when the number is free. |
| An edit of a synced transaction | The app cancels the document and posts an amended document. The edit rule can hold each edit for review. |
| A void or a delete | The app cancels the document. |
| A change of a master | The app updates the master. A deactivated master is disabled. |
| A record that ERPNext cannot represent | A review item. The app posts nothing. |

The edit rule is a setting on the tab **Sync Rules** of the connection:

- **Cancel and amend** (default): the app cancels and amends the document.
- **Hold all edits for review**: each edit goes to the review page as Edit Held. A void still cancels the document.

Under each edit rule, these edits go to review: an edit in a closed ERPNext period, an edit of an invoice with payments, and an edit of a document that other documents link to.

**What One-way Sync does not do:**

- It sends nothing to QuickBooks Online. A document that a user makes in ERPNext stays in ERPNext.
- It does not post or amend a record dated on or before the opening date. The opening balances hold those records. A change to one goes to review.

A failed record that QuickBooks marks as temporary, for example a throttle, gets up to 5 retries. The retry job runs each 15 minutes.

## Two-way Sync

Two-way Sync is One-way Sync, plus each document that a user submits in ERPNext goes to QuickBooks Online.

**What goes to QuickBooks Online:**

- Each submitted document of a type that QuickBooks can keep. Examples: Sales Invoice, Purchase Invoice, Payment Entry, and Journal Entry. A draft does not go.
- Each change of a master, for example a customer, a supplier, an item, or an account.
- A cancel in ERPNext. It becomes a void in QuickBooks, or a delete where QuickBooks has no void.
- The attachments of synced documents, when **Sync Attachments** is on.

The app sends the ERPNext tax amounts to QuickBooks as an override, so QuickBooks does not calculate the tax again.

**What does not go to QuickBooks Online:**

- A document made before you enabled Two-way Sync. The field **Two-way Sync Enabled On** keeps that time. The Sync Monitor shows such a document as Excluded, with the reason.
- A document type with no QuickBooks form and no ledger effect, for example a Sales Order or a Material Request. Its status is Excluded, with the reason.
- A document that QuickBooks cannot represent, for example a Delivery Note or a row with a batch number. It goes to the review page. See [the limits](limits.md#what-quickbooks-online-cannot-represent).

**Conflicts:** In Two-way Sync, one record can change in both systems before a sync. The conflict rule of the connection decides which version stays. See [the conflict rules](review.md#conflict-rules-d17).

## Move to a higher mode

You set the mode on the connection form. The Sync Mode step of the wizard has no screen of its own.

1. Complete the Migrate step and the Reconcile step of [the setup wizard](setup-wizard.md).
2. Open the QuickBooks Connection form.
3. Open the tab **Mode**.
4. Set **Mode** to **One-way Sync**, or later to **Two-way Sync**.
5. Save the form.

The app refuses a sync mode with **Sync Not Available** until the migration is complete and reconciled.

Before you select Two-way Sync, decide the conflict rule on the tab **Sync Rules**. Also tell the users which system to use for new documents.

## Move to a lower mode

Set **Mode** to a lower value and save the form.

- From Two-way Sync to One-way Sync: the app stops sending documents. A document that waits to go gets the status Excluded with the reason "Two-way sync was off when the document was to go to QuickBooks."
- From a sync mode to Migrate: the poll stops.
- A later move back to Two-way Sync sets a new **Two-way Sync Enabled On** time. The documents made between the two times do not go to QuickBooks Online.

## Pause

A pause stops the jobs of one connection and keeps its mode.

1. Open the QuickBooks Connection form.
2. Click **QuickBooks** > **Pause**.

While the connection is paused:

- No poll runs. The Sync Monitor shows "The connection is paused, so no poll runs."
- No retry runs, and the daily full pass skips the connection.
- A document that must go to QuickBooks gets the status Failed with a retry. It goes after you resume.

To resume, click **QuickBooks** > **Resume**.

## Final Move

The Final Move is the end of the assessment period. ERPNext becomes the only system.

1. Open the Final Move step of the wizard. The step opens when the connection is in a sync mode.
2. Stop the recurring templates in QuickBooks Online that ERPNext must run.
3. Select the matching Auto Repeat records and click **Enable selected**.
4. Make sure that the review page has no open item that you need.
5. Click **Run reconciliation** in the Reconcile step, or use the command in the next section. Read the result in the QuickBooks Reconciliation report.
6. To stop the sync, set the mode to **Migrate**.
7. Optional: click **QuickBooks** > **Disconnect** on the connection form. The app revokes the token at Intuit and removes the stored tokens.

The migrated documents stay in ERPNext after a disconnect.

### Run the reconciliation from the command line

A system administrator can run the reconciliation with bench. The command exits with a non-zero code when a check fails.

```bash
bench --site your-site.example.com execute quickbooks_migrate_sync.reconcile.run.run --kwargs "{'connection': 'QBC-0001'}"
```

Replace `QBC-0001` with the name of your connection.
