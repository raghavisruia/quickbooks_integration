# QuickBooks Migrate Sync

QuickBooks Migrate Sync moves a business from QuickBooks Online to ERPNext and keeps the two systems equal during the assessment period.

The app is for Frappe v16 with ERPNext. It connects one QuickBooks Online company (a realm) to one ERPNext Company. A site can have many connections.

## What the app does

- It migrates the master data, the opening balances, and optionally the older transactions from QuickBooks Online.
- It syncs each change from QuickBooks Online to ERPNext, and optionally each submitted ERPNext document back to QuickBooks Online.
- It sends each record that the other system cannot represent to a review page, with actions.
- It proves with a reconciliation that the ledgers, the party balances, and the stock agree.

The app does not move QuickBooks Payments data, payroll data, or time activity. QuickBooks Desktop is not supported.

## The three modes

Each connection has one mode. The modes are steps of one path. A connection can go to a lower mode or pause at any time.

| Mode | What it does |
| :- | :- |
| Migrate | Brings all master data and all opening balances into ERPNext, as of an opening date. Optional: imports older transactions as real documents. |
| One-way Sync | Migrate, plus: each change in QuickBooks Online comes into ERPNext. |
| Two-way Sync | One-way Sync, plus: each document that a user submits in ERPNext goes to QuickBooks Online. |

A sync mode starts only after the migration is complete and the reconciliation passes. Read [the modes](docs/modes.md) for the full rules.

## Install

You need a bench with Frappe v16 and ERPNext. The app needs Python 3.14 or later.

```bash
cd /path/to/your/bench
bench get-app <repository-url> --branch develop
bench --site your-site.example.com install-app quickbooks_migrate_sync
bench --site your-site.example.com migrate
```

The install adds the role QuickBooks Manager, the `qbo_` custom fields on the synced document types, and the QuickBooks workspace.

## Set up the Intuit app

Each site uses its own Intuit developer app. The app keeps the client ID and the client secret on the QuickBooks Connection.

1. Sign in to the [Intuit Developer portal](https://developer.intuit.com).
2. Create an app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`.
3. Copy the client ID and the client secret of the app. Use the development keys for a sandbox company. Use the production keys for a real company.
4. Open QuickBooks Setup in ERPNext and enter the keys in the Connect step.
5. Copy the redirect URI that the Connect step shows. The URI has this form:

   ```text
   https://your-site.example.com/api/method/quickbooks_migrate_sync.api.oauth.callback
   ```

6. Add the redirect URI to the Intuit app. Intuit needs HTTPS for production. A sandbox app also accepts `http://localhost`.

### Webhooks (optional)

The app finds each change with a poll. It does not need webhooks. A webhook only makes the next poll start sooner.

1. In the Intuit app, set the webhook endpoint to this URL:

   ```text
   https://your-site.example.com/api/method/quickbooks_migrate_sync.api.webhooks.receive
   ```

2. Copy the verifier token that Intuit shows for the webhook.
3. Enter the token in the field Webhook Verifier Token, in the Connect step or on the QuickBooks Connection form.

The app refuses each webhook call whose signature does not match a verifier token.

## Documentation

- [Documentation index](docs/index.md)
- [Getting started](docs/getting-started.md)
- [Setup wizard](docs/setup-wizard.md)
- [Modes](docs/modes.md)
- [Review page](docs/review.md)
- [Messages](docs/messages.md)
- [Limits](docs/limits.md)

## License

MIT
