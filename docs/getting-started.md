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

The setup opens on the **Welcome** screen.

## 3. Go through the setup screens

1. **Welcome**: click **Get Started**.
2. **Books**: select **Sandbox**. Click **Continue**.
3. **Intuit App**:
   1. Click **Copy** to copy the redirect URI, and add it to the Redirect URIs of the Intuit app.
   2. Enter the development **Client ID** and **Client Secret** of the Intuit app.
   3. Optional: copy the webhook **Endpoint URL** to the Webhooks page of the Intuit app, and paste the verifier token of that page into **Webhook Verifier Token**. Without the token, ERPNext checks QuickBooks every 15 minutes.
   4. Click **Continue**.
4. **Sign In**: click **Sign in with Intuit**. In the new tab, select the sandbox company and give consent. When the box shows **Connected to {company}**, click **Continue**.
5. **Company**: keep **Create a new company**. Click **Continue**.
6. **After the Move**: keep **Sync QuickBooks to ERPNext**. Click **Continue**.
7. **Accounts**: accept or change each card. Click **Review Structure**, check the tree, then click **Apply Structure**.
8. **History**: keep the default **Go-live date**, and leave **Copy QuickBooks transactions from** empty. Click **Continue**.
9. **Taxes**: wait until the tax codes load. Select a template for each tax code, or select **— Do not map —**. Keep the default account of **Opening balances**. Click **Continue**.
10. **Custom Fields**: click **Continue**. You can map fields later.
11. **Review**: wait until the check of your data ends. Read each row. Click **Start Migration**.
12. **Moving Data**: wait until the screen shows that the books match. Then click **Start Sync**.

Open **Connections** in the sidebar. The card of your company shows **Syncing from QuickBooks**.

The banner of the QuickBooks workspace is now green: **QuickBooks Integration is set up**. Click **Review configuration** in the banner to open the company list again.

If a screen shows a message, see [the setup wizard](setup-wizard.md). It describes each screen and each message.

The redirect URI has this form:

```text
https://your-site.example.com/api/method/quickbooks_integration.api.oauth.callback
```

Intuit needs HTTPS for production. A sandbox app also accepts `http://localhost`.

If the screen shows **Books do not match**, click **See check** to see the rows that differ. Click **Review** to fix the records on the [Exceptions page](review.md). Until the books match, the sync stays off.

## 4. See the first sync

1. In the QuickBooks sandbox company, make an invoice dated today for a customer that the migration moved.
2. Open the QuickBooks Connection form, and click **QuickBooks** > **Sync Now**. Without this click, ERPNext finds the change at the next check: at once with webhooks, else within 15 minutes.
3. In the sidebar, open **Activity**.
4. Wait one or two minutes. The page reads the data again every 30 seconds, and at once when a sync ends.

The Invoice row shows the status **Synced** and a link to the new ERPNext Sales Invoice. If the row shows **In Review**, open the [review page](review.md) and read the summary of the item.

Open the Sales Invoice. The sidebar of the form shows the **QuickBooks** row with the badge **Synced**. Hold the pointer on the badge to see when it synced, and to open the invoice in QuickBooks.

Do not use an invoice that the migration moved for this test. Those invoices are dated on or before the opening date, and the opening balances hold them. A change to one goes to review.

## Next steps

- Read [the modes](modes.md) before you select **Sync both ways** on the After the Move screen.
- Read [the setup wizard](setup-wizard.md) before you connect a production company.
- Read [the review page](review.md) to learn the Activity page and the review items.
- Read [the limits](limits.md) to know which records go to review.
