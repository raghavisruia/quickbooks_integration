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

2. Open the site. Make sure that the apps screen shows the **QuickBooks** app.

The install adds the role QuickBooks Manager, the `qbo_` custom fields on the synced document types, and the QuickBooks workspace.

## 2. Open QuickBooks Setup

1. On the apps screen, click **QuickBooks**. The QuickBooks workspace opens with the blue banner **Set up QuickBooks Integration**.
2. In the banner, click **Go to guided setup**. You can also click **Connections** in the sidebar.

The setup opens on the step **Before you start**.

## 3. Do the six steps

1. **Before you start**: select **A test company**. Create the Intuit app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`. Click **Copy** to copy the redirect URI, and add it to the Intuit app. Then click **Continue**.
2. **Connect**: enter the development **Client ID** and **Client Secret** of the Intuit app. Leave **Webhook Verifier Token** empty: ERPNext then checks QuickBooks every 15 minutes. Click **Connect to QuickBooks**, select the sandbox company on the Intuit page, and give consent. When the card shows the company name, click **Continue**.
3. **Company**: keep **Create new**. Keep **QuickBooks → ERPNext**. Click **Continue**.
4. **History**: keep the default **Go-live date**, and leave **Copy QuickBooks transactions from** empty. Click **Continue**.
5. **Map taxes**: wait until the tax codes load. Select a template for each tax code, or select **— Do not map —**. Keep the default account of **Opening balances**. Click **Move data**.
6. **Move data**: wait until the check of your data ends. Read each row. Click **Start migration**, and wait until the step shows **Books match**. Then click **Finish and start syncing**.

The company list opens. The card of your company shows **Syncing from QuickBooks**.

The banner of the QuickBooks workspace is now green: **QuickBooks Integration is set up**. Click **Review configuration** in the banner to open the company list again.

If a step shows a message, see [the setup wizard](setup-wizard.md). It describes each step and each message.

The redirect URI has this form:

```text
https://your-site.example.com/api/method/quickbooks_integration.api.oauth.callback
```

Intuit needs HTTPS for production. A sandbox app also accepts `http://localhost`.

If the step shows **Books do not match**, click **See check** to see the rows that differ. Click **Review** to fix the records on the [review page](review.md). Until the books match, **Finish** keeps the sync off.

## 4. See the first sync

1. In the QuickBooks sandbox company, make an invoice dated today for a customer that the migration moved.
2. Open the QuickBooks Connection form, and click **QuickBooks** > **Sync Now**. Without this click, ERPNext finds the change at the next check: at once with webhooks, else within 15 minutes.
3. In the sidebar, open **Activity**.
4. Wait one or two minutes. The page reads the data again every 30 seconds. To read it now, click the refresh icon (**Refresh**) at the top of the page.

The Invoice row shows the status **Synced** and a link to the new ERPNext Sales Invoice. If the row shows **In Review**, open the [review page](review.md) and read the summary of the item.

Open the Sales Invoice. The sidebar of the form shows the **QuickBooks** row with the badge **Synced**. Hold the pointer on the badge to see when it synced, and to open the invoice in QuickBooks.

Do not use an invoice that the migration moved for this test. Those invoices are dated on or before the opening date, and the opening balances hold them. A change to one goes to review.

## Next steps

- Read [the modes](modes.md) before you select **Both ways** on the Company step.
- Read [the setup wizard](setup-wizard.md) before you connect a production company.
- Read [the review page](review.md) to learn the Activity page and the review items.
- Read [the limits](limits.md) to know which records go to review.
