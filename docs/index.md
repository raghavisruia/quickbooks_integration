# QuickBooks Integration documentation

QuickBooks Integration moves a business from QuickBooks Online to ERPNext. It keeps the two systems equal until you stop QuickBooks Online.

These pages are for the person who sets up the connection and runs the migration. That person has the role QuickBooks Manager or System Manager. An Accounts Manager can read the tracking pages and the reports, but cannot run an action.

## Start here

- [Getting started](getting-started.md): a tutorial from the install to the first sync, with a sandbox company.

## Do a task

- [Setup wizard](setup-wizard.md): the six steps of QuickBooks Setup and the summary, what to enter, and what each message means.
- [Review page](review.md): each review category, what causes it, and which action fixes it. Also the QuickBooks Sync page.

## Understand the app

- [Modes](modes.md): Migrate, One-way Sync, and Two-way Sync, how to choose them, the pause, the QuickBooks row on a document, and the move to ERPNext only.

## Look up a fact

- [Messages](messages.md): each error message of the app, its cause, and its fix.
- [Limits](limits.md): the QuickBooks Online API limits, the records that one system cannot represent, and the known limits of the app.

## The screens of the app

The sidebar of the QuickBooks workspace links to the main screens. The search and the menu of the QuickBooks Sync page reach the other records, for example QuickBooks Connection.

| Screen | Sidebar | Use |
| :- | :- | :- |
| QuickBooks Setup | **Setup** > **QuickBooks Setup** | The guided setup in six steps, from **Before you start** to **Go live**, and the summary of the companies. |
| QuickBooks Sync | **Sync** > **QuickBooks Sync** | The sync status and the reason of each record, the alerts, and **Retry selected**. |
| QuickBooks Review | **Sync** > **Review** | The records that the app did not post, with the actions. |
| QuickBooks Reconciliation | **Reports** > **Reconciliation** | The check that the books match, with the QuickBooks value and the ERPNext value of each row. |
| QuickBooks Connection | Search, or **Connections** in the menu of QuickBooks Sync | The settings of each connection, the mode, and the actions Connect, Test Connection, Pause, Sync Now, and Disconnect. |

The form of a synced document also shows a **QuickBooks** row with the sync status. See [the modes](modes.md#the-quickbooks-row-on-a-document).
