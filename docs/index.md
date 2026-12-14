# QuickBooks Integration documentation

QuickBooks Integration moves a business from QuickBooks Online to ERPNext. It keeps the two systems equal until you stop QuickBooks Online.

These pages are for the person who sets up the connection and runs the migration. That person has the role QuickBooks Manager or System Manager. An Accounts Manager can read the tracking pages and the reports, but cannot run an action.

## Start here

- [Getting started](getting-started.md): a tutorial from the install to the first sync, with a sandbox company.

## Do a task

- [Setup wizard](setup-wizard.md): the six steps of QuickBooks Setup and the summary, what to enter, and what each message means.
- [Review page](review.md): each review category, what causes it, and which action fixes it. Also the Activity page.

## Understand the app

- [Modes](modes.md): Migrate, One-way Sync, and Two-way Sync, how to choose them, the pause, the QuickBooks row on a document, and the move to ERPNext only.

## Look up a fact

- [Messages](messages.md): each error message of the app, its cause, and its fix.
- [Limits](limits.md): the QuickBooks Online API limits, the records that one system cannot represent, and the known limits of the app.

## The screens of the app

The sidebar of the QuickBooks workspace has three groups, the same as the cards of the workspace: **Manage**, **Reports** and **Other**. **Other** has the raw lists: API Logs, Sync Runs and Webhook Events.

| Screen | Sidebar | Use |
| :- | :- | :- |
| Connections | **Connections** | The company list, and the guided setup in six steps, from **Before you start** to **Move data**. The Company step also has the custom fields. |
| Activity | **Activity** | The sync status and the reason of each record, the alerts, and **Retry**. |
| Exceptions | **Exceptions** | The records that the app did not post, grouped by cause, with the fix of each group. |
| Reconciliation | **Reconciliation** | Does ERPNext agree with QuickBooks? The verdict, then one tab for each group of checks: the QuickBooks value, the ERPNext value, and the difference of each row. **Check again** runs the check again. |
| QuickBooks Connection | Search, or **Connections** in the menu of Activity | The settings of each connection, the mode, and the actions Connect, Test Connection, Pause, Sync Now, and Disconnect. |
| QuickBooks API Log | **QuickBooks API Logs** in the sidebar group Other, or **API log** in the menu of Activity | One row for each call to QuickBooks. Each connection sets on its **Sync Rules** tab if it logs the calls that work, and how many days the rows stay. |

The form of a synced document also shows a **QuickBooks** row with the sync status. See [the modes](modes.md#the-quickbooks-row-on-a-document).
