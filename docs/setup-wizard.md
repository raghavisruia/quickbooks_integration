# Setup wizard

QuickBooks Setup is the guided setup of a connection. Open it at `/desk/quickbooks-setup`, or from the link at the top of a QuickBooks Connection form.

The wizard has nine steps: Connect, Company, Dates and Mode, Readiness, Mapping, Migrate, Reconcile, Sync Mode, and Final Move. You need the role QuickBooks Manager or System Manager to save a step.

## How the wizard works

- Each step saves through its own action. You can run a step again. A second run does not make a second copy of a record.
- The wizard opens the first step that is not complete. A filled segment of the progress bar shows each step that you reached.
- You can open each earlier step from its caption. A later step stays locked until the steps before it are complete.
- The **Connection** field at the top selects the connection. **Open connection form** opens the QuickBooks Connection form.
- When a step is not ready, **Save & continue** shows what to do first.
- The migration, the readiness check, the tax code load, and the reconciliation run as background jobs. The step reads the state again until the job ends.

## Connect

**What it does:** The step stores the keys of your Intuit app and gets the consent of QuickBooks Online. See the [Intuit app setup in the README](../README.md#set-up-the-intuit-app).

**What you enter:**

| Field | Value |
| :- | :- |
| Environment | **Sandbox** or **Production**. The environment is fixed after the first save. |
| Client ID | The client ID of the Intuit app. |
| Client Secret | The client secret of the Intuit app. When a value is stored, the field shows its last four characters. Leave the field empty to keep the stored value. |
| Webhook Verifier Token | Optional. The webhooks need it. |

**Steps:**

1. Enter the keys.
2. Click **Save & continue**. The step shows the redirect URI.
3. Add the redirect URI to the Intuit app.
4. Optional: click **Test connection**. The test uses the keys on the screen and saves nothing.
5. Click **Connect to QuickBooks**, and give consent on the Intuit page.

**Complete when:** the connection status is **Connected**.

**When it fails:**

- The red alert "The last QuickBooks call failed" shows the reason of the last failure.
- "QuickBooks refused the keys" means that the client ID or the client secret is wrong. Check the keys and the environment. Development keys work only with Sandbox.
- A status of **Reconnect Needed** means that QuickBooks refused the stored token. Click **Reconnect to QuickBooks**.
- A realm that is linked to another connection is refused. Disconnect it there first. A connection that is set up for one realm does not accept a second realm. Create a new connection for the second realm.

## Company

**What it does:** The step reads the QuickBooks company profile and links the connection to one ERPNext Company.

**What you enter:**

1. Click **Read QuickBooks company**. The card shows the name, the country, the region module, the product, the currency, and the multi-currency setting.
2. Select the company path:
   - **New company** (default): the app creates an ERPNext Company with the QuickBooks name, country, and currency. Enter another name in **New company name** if you need to. The migration then brings the QuickBooks chart of accounts.
   - **Existing company**: select a Company in **Existing company**. Its currency must be the QuickBooks currency. The Migrate step then pairs the existing records by name.
3. Click **Save & continue**.

**Complete when:** the connection has a company.

**When it fails:**

- **Currency Differs**: select a company with the QuickBooks currency.
- **Company Exists**: a company with that name exists. Select it on the path **Existing company**, or enter another name.
- **Company Already Linked**: another connection uses the company. One company has one connection.
- **Company Fixed**: the migration started, so the company cannot change.
- **Company Permission Missing**: ask a System Manager for the permission on Company.

The region module comes from the QuickBooks country: US, GB, CA, AU, or Generic for each other country. On the connection form, you can change the region module to Generic only. Generic needs a manual tax mapping.

## Dates and Mode

**What it does:** The step sets the dates of the migration and sets the mode to Migrate.

**What you enter:**

| Field | Value |
| :- | :- |
| Cutover date | Required. The default is the last day of the last closed fiscal year. |
| History start date | Optional. Each QuickBooks transaction from this date comes in as a real ERPNext document. It must be on or before the cutover date. |

The step shows the opening date. With a history start date, the opening date is the day before it. Without one, the opening date is the cutover date. The opening balances are as of the opening date.

**Complete when:** the connection has a cutover date. The save sets the mode from Not Started to Migrate.

**When it fails:**

- **Cutover Date Missing**: select a cutover date.
- **Invalid History Start Date**: move the history start date to the cutover date or before.
- **Dates Fixed**: the migration started from the opening date, so the dates cannot change.

## Readiness

**What it does:** The check reads the customers, suppliers, employees, and items of QuickBooks and lists what needs attention. It runs in the background.

The check shows these items:

| Item | Color | Meaning |
| :- | :- | :- |
| Name collision | Red | A party name exists as another party type, in QuickBooks or in ERPNext. Rename one side, or link the two in the match step. |
| Tax IDs are masked | Yellow | The API masks every tax ID. Enter the supplier tax IDs in ERPNext by hand. |
| Stock value tolerance | Yellow or blue | Items track quantity. QuickBooks reports a rounded stock value. |
| Book close date | Yellow or blue | A write before the QuickBooks book close date goes to review. |
| Multi-currency | Yellow or blue | The parties use other currencies than the home currency. |
| Payroll is not included | Blue | Payroll data does not move. |
| Bundles are one-way | Blue | QuickBooks bundles become Product Bundles. A change in ERPNext does not go back. |

**What you enter:**

1. Click **Run readiness check**. Wait until the items show.
2. Act on each red item.
3. Enter the **Stock value tolerance**. It is the largest stock value difference that the reconciliation accepts.
4. Click **Save & continue**.

**Complete when:** you accepted the readiness report. **Run again** clears the report and the acceptance.

**When it fails:**

- "The readiness check failed" shows when the check could not read QuickBooks. See the Error Log, then click **Run again**.
- **Readiness Not Run**: run the check first.

## Mapping

**What it does:** The step sets the defaults of the migration and maps each QuickBooks tax code to ERPNext templates.

**What you enter:**

| Field | Value |
| :- | :- |
| Temporary opening account | Required. The opening entries post against this account. Its balance is zero after the migration. The default is the Temporary account of the company. |
| Default warehouse | The warehouse of the opening stock and of each stock line. Without a value, the app uses the first warehouse of the company. |
| Class maps to | Cost Center (default), Accounting Dimension, or Project. |
| Location maps to | Accounting Dimension (default), Cost Center, or Project. |
| Default item group, customer group, supplier group | The groups of the new masters. |

Then map the tax codes:

1. Click **Load tax codes from QuickBooks**. The load runs as a job. Wait until it ends.
2. For each tax code, select a **Sales template** and a **Purchase template**, or select **Ignore**.
3. Click **Save & continue**.

The US, GB, CA, and AU modules make the templates from the QuickBooks tax codes. The Generic module makes no template, so you select each one.

**Complete when:** the temporary opening account has a value, the tax codes are loaded, and no tax code has the status **Needs Mapping**.

**When it fails:**

- **Tax Codes Not Loaded**: read the message, then click **Reload tax codes**.
- **Migration Running**: a migration job runs. Load the tax codes after it ends.
- **Wrong Company**: select an account or a warehouse of the connection company. A group is not allowed.
- **Template Missing**: the tax code applies to sales and purchases. Select a template for each side.

## Migrate

**What it does:** The step migrates the masters, then the opening balances, then the optional history.

**Steps:**

1. Path **Existing company** only: click **Find matches**. Select the pairs to keep and click **Accept selected pairs**. With no pair, click **Create all as new**.
2. Click **Migrate masters**. The app reads each QuickBooks list in dependency order. Each row shows the records created, updated, skipped, and failed.
3. Wait for the counts check (R1). It runs at the end of each masters run.
4. When R1 shows **PASS**, click **Migrate opening balances**.

The opening balances run these parts in sequence:

1. The ledger.
2. The open invoices and the open bills.
3. The other party balances.
4. The stock.
5. The history import, with a history start date only.
6. The budgets, the recurring templates, and the attachments.

**Complete when:** the card shows "The migration is complete. Continue to Reconcile."

**When it fails:**

- "The last job stopped" shows the error of the job. Fix the cause, then run the same action again. A second run does not make a second copy of a record.
- "A run stopped before its end" means that a worker stopped. Click **Migrate masters** to resume.
- **Match Not Accepted**: on the path **Existing company**, accept the pairs first.
- **Masters Not Complete**: R1 has not passed. Read the rows that differ, fix them, and migrate the masters again.
- A record that the app cannot post goes to the [review page](review.md). It does not stop the migration.

## Reconcile

**What it does:** The reconciliation compares QuickBooks and ERPNext with six checks. It runs as a job.

| Check | Rule |
| :- | :- |
| R1 Counts | For each entity, the QuickBooks count equals the rows with the status Synced, In Review, or Excluded. |
| R2 Ledger | For each account, the QuickBooks balance less the amount in review equals the ERPNext balance. The stock accounts use the stock value tolerance. |
| R3 Parties | For each customer and supplier, the QuickBooks open balance less the amount in review equals the ERPNext outstanding amount. |
| R4 Stock | For each stock item, the quantity is equal, and the value is within the tolerance. |
| R5 Opening account | The temporary opening account has a zero balance. |
| R6 Idempotency | A second run of the opening steps makes 0 documents. |

With a history start date, R2, R3, and R4 also run as of today.

**Steps:**

1. Click **Run reconciliation**.
2. Read the result of each check. The step shows up to five rows that differ for each check.
3. Open the QuickBooks Reconciliation report to see every row.

**Complete when:** each check shows **PASS**. A PASS after a complete migration marks the connection reconciled.

**When it fails:** Find the cause in the rows that differ. An open review item often explains a difference. Fix it on the [review page](review.md), then click **Run reconciliation** again. **Migration Not Complete** means that the opening balances are not migrated yet.

## Sync Mode

The wizard has no screen for this step. The caption shows the step as locked. You set the sync mode on the QuickBooks Connection form:

1. Click **Open connection form**.
2. Open the tab **Mode**.
3. Set **Mode** to **One-way Sync** or **Two-way Sync**.
4. Save the form.

**Complete when:** the mode is One-way Sync or Two-way Sync.

**When it fails:** **Sync Not Available** means that the migration is not complete and reconciled. Finish the Migrate and Reconcile steps first.

Read [the modes](modes.md) before you select a mode.

## Final Move

**What it does:** The step helps you move the recurring work to ERPNext. The migration made each QuickBooks recurring template a draft document with a disabled Auto Repeat. The step lists these Auto Repeat records.

The step opens after the Sync Mode step is complete.

**Steps:**

1. Stop the recurring templates in QuickBooks Online that ERPNext must run.
2. Select the matching rows in the table.
3. Click **Enable selected**.

In a sync mode, the step asks you to confirm. If QuickBooks and ERPNext run the same template, both systems make the same documents.

Each enabled Auto Repeat keeps its start date. ERPNext makes no document for a date in the past.

**Complete when:** the step has no complete state. It stays open, so you can enable more Auto Repeat records later. When each Auto Repeat is enabled, **Enable selected** shows "Each Auto Repeat is enabled."

**When it fails:** **Unknown Auto Repeat** means that a selected record is not from this connection. Reload the page and select again.
