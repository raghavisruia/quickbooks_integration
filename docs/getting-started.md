# Getting started

In this tutorial, you connect a QuickBooks Online sandbox company to ERPNext, migrate it, reconcile it, and start One-way Sync. At the end, a change that you make in QuickBooks Online shows in ERPNext.

Use a sandbox company for the first run. A sandbox company has test data, and its API calls do not count against the Intuit monthly limit.

## Before you start

You need:

- A bench with Frappe v16 and ERPNext, and a site.
- A user with the role System Manager, or QuickBooks Manager with the permission to create a Company.
- An account on the [Intuit Developer portal](https://developer.intuit.com) with a sandbox company.
- A working scheduler and background workers on the site. The migration, the checks, and the sync run as background jobs.

## 1. Install the app

1. Get the app and install it on the site:

   ```bash
   cd /path/to/your/bench
   bench get-app <repository-url> --branch develop
   bench --site your-site.example.com install-app quickbooks_migrate_sync
   bench --site your-site.example.com migrate
   ```

2. Open the site. Make sure that the sidebar shows the QuickBooks workspace.

## 2. Make the Intuit app

1. In the Intuit Developer portal, create an app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`.
2. Copy the development client ID and client secret of the app.

Keep the portal open. You add the redirect URI in step 3.

## 3. Connect the sandbox company

1. Open QuickBooks Setup at `/desk/quickbooks-setup`.
2. Click **Start setup**.
3. Keep the environment **Sandbox**.
4. Enter the client ID and the client secret.
5. Click **Save & continue**. The step shows the redirect URI.
6. Add the redirect URI to the Intuit app.
7. Click **Connect to QuickBooks**.
8. On the Intuit page, select the sandbox company and give consent.

Intuit sends you back to QuickBooks Setup, and the Company step opens. If the Connect step opens again, read the red alert on it. Then see [Connect](setup-wizard.md#connect).

## 4. Set up the company

1. Click **Read QuickBooks company**. The card shows the name, the country, the region module, and the currency.
2. Keep the company path **New company**.
3. Click **Save & continue**. The app creates the ERPNext Company with the chart of accounts of QuickBooks.

## 5. Choose the dates

1. Keep the default cutover date. It is the last day of the last closed fiscal year.
2. Leave the history start date empty for this tutorial.
3. Click **Save & continue**. The mode of the connection is now Migrate.

The opening date is the cutover date. The opening balances are as of that date.

## 6. Check the readiness

1. Click **Run readiness check**. The check reads the QuickBooks lists in the background.
2. Read each item. A red item asks you to act, for example to rename a party. A yellow item is a warning.
3. Enter a stock value tolerance, for example `1`.
4. Click **Save & continue**.

## 7. Map the defaults and the taxes

1. Make sure that the temporary opening account has a value. The default is the Temporary account of the company.
2. Click **Load tax codes from QuickBooks**. Wait until the tax codes show.
3. For each tax code, select a sales template and a purchase template, or select **Ignore**.
4. Click **Save & continue**.

## 8. Migrate

1. Click **Migrate masters**. The rows show the progress of each list.
2. Wait until the counts check (R1) shows **PASS**.
3. Click **Migrate opening balances**.
4. Wait until the card shows "The migration is complete. Continue to Reconcile."

## 9. Reconcile

1. Click the step caption **Reconcile** at the top of the wizard. Do not click **Migrate masters** again.
2. Click **Run reconciliation**.
3. Wait until the Reconciliation card shows **PASS**.

If a check shows FAIL, read the rows that differ. Then fix the cause on the [review page](review.md), and run the reconciliation again.

## 10. Start One-way Sync

The wizard has no screen for the sync mode. You set the mode on the connection form.

1. Click **Open connection form** at the top of QuickBooks Setup.
2. Open the tab **Mode**.
3. Set **Mode** to **One-way Sync**.
4. Save the form.

## 11. See the first sync

1. In the QuickBooks sandbox company, create an invoice dated today for a customer that the app migrated.
2. On the connection form, click **QuickBooks** > **Sync Now**.
3. Open the QuickBooks Sync Monitor at `/desk/quickbooks-sync-monitor`.
4. Click **Refresh** after one or two minutes.

The Invoice row shows the status **Synced** and a link to the new ERPNext Sales Invoice. If the row shows **In Review**, open the [review page](review.md) and read the summary.

Do not use an invoice that the migration brought in for this test. Those invoices are dated on or before the opening date, and the opening balances hold them. A change to one goes to review.

## Next steps

- Read [the modes](modes.md) before you turn on Two-way Sync.
- Read [the setup wizard](setup-wizard.md) before you connect a production company.
- Read [the limits](limits.md) to know which records go to review.
