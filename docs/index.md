# QuickBooks Migrate Sync documentation

QuickBooks Migrate Sync moves a business from QuickBooks Online to ERPNext. It keeps the two systems equal until you stop QuickBooks Online.

These pages are for the person who sets up the connection and runs the migration. That person has the role QuickBooks Manager or System Manager. An Accounts Manager can read the tracking pages and the reports, but cannot run an action.

## Start here

- [Getting started](getting-started.md): a tutorial from the install to the first sync, with a sandbox company.

## Do a task

- [Setup wizard](setup-wizard.md): each step of QuickBooks Setup, what to enter, and what to do when a step fails.
- [Review page](review.md): each review category, what causes it, and which action fixes it.

## Understand the app

- [Modes](modes.md): Migrate, One-way Sync, and Two-way Sync, how to move between them, the pause, and the Final Move.

## Look up a fact

- [Messages](messages.md): each error message of the app, its cause, and its fix.
- [Limits](limits.md): the QuickBooks Online API limits, the records that one system cannot represent, and the known limits of the app.

## The screens of the app

The QuickBooks workspace links to each screen.

| Screen | Route | Use |
| :- | :- | :- |
| QuickBooks Setup | `/desk/quickbooks-setup` | The guided setup, from Connect to Final Move. |
| QuickBooks Connection | `/desk/quickbooks-connection` | The settings of each connection, the mode, and the actions Connect, Test Connection, Pause, Sync Now, and Disconnect. |
| QuickBooks Sync Monitor | `/desk/quickbooks-sync-monitor` | The sync status and the reason of each record, the call budget, and the bulk retry. |
| QuickBooks Review | `/desk/quickbooks-review` | The records that the app did not post, with the actions. |
| QuickBooks Reconciliation | Script report | The checks R1 to R6, with the QuickBooks value and the ERPNext value of each row. |
