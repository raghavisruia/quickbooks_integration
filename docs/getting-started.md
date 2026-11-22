# Getting started

In this tutorial, you connect a QuickBooks Online sandbox company to ERPNext, move its data, and start the sync from QuickBooks to ERPNext. At the end, an invoice that you make in QuickBooks Online shows in ERPNext.

Use a sandbox company for the first run. A sandbox company has test data, and its API calls do not count against the Intuit monthly limit.

## What you need

You need:

- A bench with Frappe v16 and ERPNext, and a site. The app needs Python 3.14 or later.
- A user with the role System Manager, or QuickBooks Manager with the permission to create a Company.
- An account on the [Intuit Developer portal](https://developer.intuit.com) with a sandbox company.
- A working scheduler and background workers on the site. The migration, the checks, and the sync run as background jobs.

## 1. Install the app

1. Get the app and install it on the site:

   ```bash
   cd /path/to/your/bench
   bench get-app <repository-url> --branch develop
   bench --site your-site.example.com install-app quickbooks_integration
   bench --site your-site.example.com migrate
   ```

2. Open the site. Make sure that the sidebar shows the QuickBooks workspace.

The install adds the role QuickBooks Manager, the `qbo_` custom fields on the synced document types, and the QuickBooks workspace.

## 2. Open QuickBooks Setup

1. Open the QuickBooks workspace.
2. In the sidebar, open **Setup** > **QuickBooks Setup**. The route is `/desk/quickbooks/quickbooks-setup`.

The setup opens on the step **Before you start**.

## 3. Do the six steps

1. **Before you start**: create the Intuit app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`. Click **Copy** to copy the redirect URI, and add it to the Intuit app. Then click **Continue**.
2. **Connect**: keep **Sandbox**. Enter the development **Client ID** and **Client Secret** of the Intuit app. Click **Connect to QuickBooks**, select the sandbox company on the Intuit page, and give consent. When the card shows **Connected**, click **Save & continue**.
3. **Company**: keep **Create new** and the default **Start date in ERPNext**. Keep **Bring older transactions** off. Click **Save & continue**.
4. **Map taxes**: wait until the tax codes load. Select a template for each tax code, or select **— Do not map —**. Keep the default **Opening balance account**. Click **Save & continue**.
5. **Move data**: wait until the check of your data ends. Read each row. Click **Start migration**, and wait until the card shows **Books match**. Then click **Continue**.
6. **Go live**: turn on **Keep QuickBooks in sync**. Keep the direction **QuickBooks → ERPNext**. Click **Activate**.

The summary opens and shows **QuickBooks is connected**. The row of your company shows **QuickBooks → ERPNext**.

If a step shows a message, see [the setup wizard](setup-wizard.md). It describes each step and each message.

The redirect URI has this form:

```text
https://your-site.example.com/api/method/quickbooks_integration.api.oauth.callback
```

Intuit needs HTTPS for production. A sandbox app also accepts `http://localhost`.

If the card shows **Books do not match**, click **See the full check** to see the rows that differ. Click **Open review** to fix the records on the [review page](review.md). The Go live step keeps **Keep QuickBooks in sync** read-only until the books match.

## 4. See the first sync

1. In the QuickBooks sandbox company, make an invoice dated today for a customer that the migration moved.
2. Open the QuickBooks Connection form, and click **QuickBooks** > **Sync Now**. Without this click, ERPNext finds the change at the next check. The default interval is 5 minutes.
3. In the sidebar, open **Sync** > **QuickBooks Sync**.
4. After one or two minutes, click **Check again** at the top of the page.

The Invoice row shows the status **Synced** and a link to the new ERPNext Sales Invoice. If the row shows **In review**, open the [review page](review.md) and read the summary of the item.

Open the Sales Invoice. The sidebar of the form shows the **QuickBooks** row with the badge **Synced**. Hold the pointer on the badge to see when it synced, and to open the invoice in QuickBooks.

Do not use an invoice that the migration moved for this test. Those invoices are dated on or before the opening date, and the opening balances hold them. A change to one goes to review.

## Next steps

- Read [the modes](modes.md) before you select **Both ways** on the Go live step.
- Read [the setup wizard](setup-wizard.md) before you connect a production company.
- Read [the review page](review.md) to learn the QuickBooks Sync page and the review items.
- Read [the limits](limits.md) to know which records go to review.
