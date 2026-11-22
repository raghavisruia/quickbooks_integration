# Setup wizard

QuickBooks Setup is the guided setup of one QuickBooks company. It has six steps and a summary. This page tells you what each step shows, what to do, and what each message means.

Open **QuickBooks Setup** from the **Setup** group of the QuickBooks sidebar. The route is `/desk/quickbooks/quickbooks-setup`. To save a step, you need the role QuickBooks Manager or System Manager.

## How the setup works

- The head of the page has a progress bar and six captions: **Before you start**, **Connect**, **Company**, **Map taxes**, **Move data**, and **Go live**.
- Click a caption to open its step. A later step stays disabled until the earlier steps are complete. Its tooltip says "Complete the earlier steps first."
- Each step has a title, one sentence, one or more cards, and a footer. The footer has **Back** on the left and one button on the right.
- When a step is not ready, the button on the right stays clickable. A click shows an orange message that says what is missing.
- Each step saves its own values. You can open a step again and save it again. A second save does not make a second copy of a record.
- The tax code load, the check of your data, and the migration run as background jobs. The step reads the state again until the job ends. You can leave the page while a job runs.
- When one or more companies are set up, the head also shows **All companies** and the name of the QuickBooks company. **All companies** opens the summary.

If the page cannot read the setup state, it shows "The setup could not load". Read the message, then click **Try again**.

## Before you start

**Title:** "Move your books from QuickBooks to ERPNext"

The step shows four things to do before you connect:

1. **Create an Intuit developer account**. The link opens the Intuit Developer portal.
2. **Create an app and copy its Client ID and Client Secret**. The link opens the app list of the portal. Create an app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`.
3. **Add this redirect URI to the app**. The step shows the redirect URI of your site. Click **Copy**, then add the URI to the Intuit app.
4. **Choose the date you start in ERPNext**. This is usually the last day of your last closed year.

Click **Continue** to open the Connect step. The step saves nothing.

If the site has no host name, the step shows "The site has no host name yet." instead of the redirect URI. Set the host name of the site first.

## Connect

**Title:** "Connect your QuickBooks account"

**What you enter:**

| Field | Value |
| :- | :- |
| **Environment** | **Sandbox** or **Production**. The environment stays the same after the first save. Use the development keys of the Intuit app with Sandbox. |
| **Client ID** | The Client ID of the Intuit app. |
| **Client Secret** | The Client Secret of the Intuit app. When a secret is saved, the field says "The saved secret ends with" and the last four characters. Keep the field empty to keep the saved secret. |
| **Live updates from QuickBooks** | Optional. When it is on, QuickBooks tells ERPNext about each change at once. ERPNext also checks QuickBooks at an interval, so sync works with this switch off. |
| **Webhook verifier token** | Shows only when **Live updates from QuickBooks** is on. Copy it from the Webhooks page of your Intuit app. |

**What to do:**

1. Select the environment.
2. Enter the Client ID and the Client Secret.
3. Click **Connect to QuickBooks**. ERPNext saves the keys and opens the Intuit page.
4. On the Intuit page, select your QuickBooks company and give consent.
5. Intuit opens the Connect step again. Wait until the card shows **Connected** with the company name, the country, and the currency.
6. Click **Save & continue**.

While ERPNext reads your QuickBooks company, the card shows "Reading your QuickBooks company…".

After the first connection, the button is **Connect again**. Use it when QuickBooks refuses the saved access.

**What the button does:** **Save & continue** saves the environment, the keys, and the webhook token, and shows "Connection saved". Then the Company step opens.

**Messages on this step:**

- "Enter the Client ID first." You clicked **Connect to QuickBooks** with no Client ID.
- "Connect to QuickBooks first." You clicked **Save & continue** before the connection.
- "Wait until ERPNext reads your QuickBooks company." The read of the company is not complete.
- "QuickBooks did not connect", with the reason. Check the keys and the environment. Development keys work only with Sandbox. Then click **Connect again**.
- "Connect again to give ERPNext access to QuickBooks." QuickBooks refused the saved access. Click **Connect again**.
- "ERPNext could not read your QuickBooks company". Click **Try again**.

## Company

**Title:** "Set up your company"

Your QuickBooks books go into one ERPNext company. One ERPNext company has one QuickBooks company.

**What you enter:**

| Field | Value |
| :- | :- |
| **ERPNext company** | **Create new** (default) or **Use existing**. |
| **Company name** | Shows with **Create new**. ERPNext makes this company with the QuickBooks country and currency, and with the QuickBooks chart of accounts. The default is the QuickBooks company name. |
| **Company** | Shows with **Use existing**. The company must use the QuickBooks currency. The Move data step then finds the records with the same name in the two systems. |
| **Start date in ERPNext** | Required. ERPNext takes your balances on this date. The QuickBooks balances on this date become the opening balances in ERPNext. The default is the last day of the last closed fiscal year. |
| **Bring older transactions** | Optional. When it is on, ERPNext also copies the invoices, bills, and other transactions from the **From** date. Each one becomes a real ERPNext document. |
| **From** | Shows only when **Bring older transactions** is on. The first date of the older transactions. |

The opening balances are on the opening date:

- Without older transactions, the opening date is the start date.
- With older transactions, the opening date is the day before the **From** date.

**What the button does:** **Save & continue** saves the company and the dates in one save, and shows "Company saved". Then the Map taxes step opens. When **Bring older transactions** is off, the save clears the **From** date.

**After the migration starts:** the company and the dates stay the same. The step shows **ERPNext company**, **Start date in ERPNext**, and **Older transactions from**. It says "The company and the dates stay the same after the migration starts." The button is **Continue**.

## Map taxes

**Title:** "Map your taxes"

Each QuickBooks tax code becomes an ERPNext tax template.

When the step opens the first time, ERPNext loads the tax codes from QuickBooks by itself. The card shows "ERPNext reads your tax codes from QuickBooks…" until the load ends.

**What you enter:**

1. For each tax code, select a template, or select **— Do not map —**. A code for sales and purchases has two fields, **Sales** and **Purchase**.
2. Make sure that **Opening balance account** has a value. The opening entries post against this account. Its balance is zero after the migration. The default is the Temporary account of the company.
3. Optional: click **More options** to change the other defaults.

The badge on each tax code shows its state:

| Badge | Meaning |
| :- | :- |
| **Mapped** | Each field of the code has a template. |
| **To map** | A field has no template. The step does not continue. |
| **Not mapped** | You selected **— Do not map —**. A document with this code goes to the review page. |

**More options:**

| Field | Value |
| :- | :- |
| **Warehouse** | The warehouse of the opening stock and of each stock line. |
| **Customer group**, **Supplier group**, **Item group** | The groups of the new customers, suppliers, and items. |
| **QuickBooks classes become** | **Cost Center** (default), **Accounting Dimension**, or **Project**. |
| **QuickBooks locations become** | **Accounting Dimension** (default), **Cost Center**, or **Project**. |
| **Stock value tolerance** | The largest stock value difference that is allowed when ERPNext checks the books. |

Click **Load again** on the card to read the tax codes from QuickBooks again, for example after you add a tax code in QuickBooks.

**What the button does:** **Save & continue** saves the tax map and the defaults, and shows "Taxes saved". Then the Move data step opens.

**Messages on this step:**

- "Select a template for {code}, or select Do not map." A tax code shows **To map**.
- "Wait until the tax codes load." The load runs.
- "The tax codes did not load", with the reason. Click **Try again**.
- "The tax codes are not loaded". Click **Load tax codes**.
- "No tax codes". QuickBooks has no tax code for this company, so there is nothing to map. You can continue.

## Move data

**Title:** "Move your data to ERPNext"

ERPNext copies your records and balances, then checks that the books match.

### Before the migration

When the step opens the first time, ERPNext checks your data by itself. The card **Check your data** shows "ERPNext reads your QuickBooks lists. This takes a minute." until the check ends.

The card then shows:

- One row for each item that needs your action, for example a customer with the same name as a supplier. Click **See names** to see the records.
- "Nothing needs your attention." or "Nothing else needs your attention."
- A count of notes, for example "4 notes". Hold the pointer on the count to read the notes. A note tells you about a limit, for example that payroll does not move.

To run the check again, click **Check again** at the top of the card.

**Existing company only:** the card **Records that are already in ERPNext** shows. ERPNext looks for customers, suppliers, items, and accounts with the same name in the two systems.

1. Click **Find matching records**. The result shows on the card.
2. Click **Review pairs**.
3. In the dialog, select the pairs that are the same record.
4. Click **Use selected pairs**. ERPNext links these pairs and makes each other record new. The card shows **Reviewed**.

If no record matches, the card says "No QuickBooks record matches an ERPNext record. ERPNext makes each record new."

**What the button does:** **Start migration** starts the migration and shows "The migration started."

### During the migration

The step shows four rows:

1. **Customers, suppliers, and items**
2. **Opening balances**
3. **Older transactions**. The row shows "Not selected" when **Bring older transactions** is off.
4. **Check that the books match**

Each row shows its state. A running row shows "Moving…". A complete row shows the number of records. The step says "You can leave this page. The migration continues."

If a job stops, a red alert "The migration stopped" shows the reason. The button changes to **Resume**. Fix the cause, then click **Resume**. The migration continues from the part that stopped. A second run does not make a second copy of a record.

### After the migration

A card shows the result of the check:

- **Books match**: "ERPNext agrees with QuickBooks on the opening date". With older transactions, the check also runs on the day of the check.
- **Books do not match**: "Some values in ERPNext differ from QuickBooks". The card lists each check that differs, with its number of differences.

ERPNext does these checks:

- Each list has the same number of records.
- Each account has the same balance.
- Each customer and supplier owes the same amount.
- Each item has the same stock quantity and value.
- The opening balance account is zero.
- A second run makes no new documents.

The card also says how many records need review. Click **Open review** to open the [review page](review.md). Click **See the full check** to open the QuickBooks Reconciliation report with each row of each check.

A record that ERPNext cannot post goes to the review page. It does not stop the migration.

**What the button does:** **Continue** opens the Go live step.

**Messages on this step:**

- "Wait until the check of your data ends."
- "Your data is not checked yet". Click **Check my data**.
- "The check of your data did not end". ERPNext could not read QuickBooks. Click **Try again**.
- "Find the matching records first." or "Review the pairs first." Existing company only.
- "A job of this step stopped", with the reason. Fix the cause, then try again.
- "Wait until the migration ends."
- "Wait until the tax codes load. Then resume." A tax code load runs.

## Go live

**Title:** "Choose how you work after the move"

Keep QuickBooks in sync, or work in ERPNext only.

**What you enter:**

| Field | Value |
| :- | :- |
| **Keep QuickBooks in sync** | On: changes move between the two systems. Off: you work in ERPNext only. Before the books match, the switch is read-only and says "Sync can start only when the books match." |
| **Direction** | Shows when sync is on. **QuickBooks → ERPNext** or **Both ways**. Both ways also sends new ERPNext documents to QuickBooks. |
| **Sync rules** | Optional. Click to open the rules. |
| **Recurring documents** | Shows only when QuickBooks has recurring templates. Select the templates that ERPNext runs from now on. |

**Sync rules:**

| Rule | Value |
| :- | :- |
| **When both systems change a record** | The conflict rule. See [the conflict rules](review.md#conflict-rules-d17). |
| **When a synced document changes in QuickBooks** | The edit rule. See [the edit rule](review.md#edit-rule-d18). |
| **Check QuickBooks every (minutes)** | The interval of the check for changes. |
| **Copy attachments** | Copy the attachments of synced documents. |
| **Largest attachment (MB)** | The size limit of one attachment. |
| **Keep the QuickBooks tax on documents from QuickBooks** | Shows only when TaxJar Integration is installed. |
| **Send documents from QuickBooks to TaxJar for filing** | Shows only when TaxJar Integration is installed. |

The choice sets the mode of the connection:

| Choice | Mode |
| :- | :- |
| **Keep QuickBooks in sync** off | Migrate |
| **QuickBooks → ERPNext** | One-way Sync |
| **Both ways** | Two-way Sync |

Read [the modes](modes.md) before you select a direction.

**Recurring documents:** the migration made each QuickBooks recurring template a draft document with a disabled Auto Repeat. Stop the template in QuickBooks first. If the two systems run the same template, both make the same documents.

**What the button does:** **Activate** saves the mode and the sync rules, turns on the selected recurring documents, and completes the setup. Then the summary opens. With recurring documents selected, a dialog asks "Stop these {n} templates in QuickBooks first. Turn them on in ERPNext now?" first.

## The summary

When a setup is complete, QuickBooks Setup opens on the summary. The summary has no progress bar and no footer.

- The head says **QuickBooks is connected**. If no setup is complete yet, it says **Your QuickBooks companies**.
- **Add another company** starts a new setup at the Before you start step.
- The card **Companies** lists each QuickBooks company, with the count at the top.

Each row of a complete setup shows:

- The QuickBooks company name.
- The environment, the sync, and when ERPNext last checked QuickBooks. The sync is **Sync is off**, **QuickBooks → ERPNext**, or **Both ways**.
- A badge: **Connected**, **Paused**, or **Books do not match**.
- The number of records to review, for example "3 to review". Click it to open the review page.
- **Edit**. It opens the Connect step of that company. Each step is open, so you can change each setting.

A row of an unfinished setup shows the environment and the next step, for example "Next step: Company". Click **Continue setup** to open that step.

With no QuickBooks company, the summary shows "No QuickBooks company yet" and **Start setup**.

## Messages of the setup

The server shows these message titles. The [messages page](messages.md) has the cause and the fix of each one.

| Title | Step | What to do |
| :- | :- | :- |
| **Reconnect Needed** | Connect, Map taxes | QuickBooks refused the saved access. Click **Connect again** on the Connect step. |
| **QuickBooks Error** | Connect, Map taxes | Read the QuickBooks message, fix the cause, and try again. |
| **QuickBooks Not Reachable** | Connect, Map taxes | Check the network of the server, then try again. |
| **Connection Not Found** | Connect | The connection does not exist. Open QuickBooks Setup again. |
| **Profile Missing** | Company | ERPNext has not read the QuickBooks company. Go back to the Connect step and wait for **Connected**. |
| **Currency Differs** | Company | Select a company with the QuickBooks currency. |
| **Company Exists** | Company | Select the company with **Use existing**, or enter another name. |
| **Company Already Linked** | Company | Another QuickBooks company uses this ERPNext company. Select another company. |
| **Company Not Available** | Company | You cannot read the company. Select another company. |
| **Company Permission Missing** | Company | Ask a System Manager for the permission on Company. |
| **Company Fixed** | Company | The migration started, so the company stays the same. |
| **Country Missing** | Company | Connect again, so ERPNext reads the QuickBooks company again. |
| **Unknown Country** | Company | Select **Use existing** and select a company. |
| **Start Date Missing** | Company | Select a start date. |
| **Invalid History Start Date** | Company | Move the **From** date to the start date or before. |
| **Company Missing** | Map taxes | Complete the Company step first. |
| **Migration Running** | Map taxes | Load the tax codes after the migration ends. |
| **Tax Code Not Mapped** | Map taxes | Select a template for the code, or select **— Do not map —**. |
| **Opening Balance Account Missing** | Map taxes | Select the opening balance account. |
| **Wrong Company** | Map taxes | Select an account or a warehouse of the connected company. A group is not allowed. |
| **Setup Not Complete** | Move data | Complete the steps up to Map taxes. |
| **Check Your Data First** | Move data | Run the check of your data again. |
| **No Matches** | Move data | Click **Find matching records** first. |
| **Review the Matching Records** | Move data | Click **Review pairs** and select the pairs. |
| **Records Not Moved** | Move data | Some customers, suppliers, or items are not in ERPNext. Read the reason, then click **Resume**. |
| **Sync Running** | Move data | The connection syncs. Turn off **Keep QuickBooks in sync** on the Go live step, then resume. |
| **Migration Not Complete** | Move data, Go live | Complete the Move data step first. |
| **Direction Missing** | Go live | Select a direction. |
| **Unknown Auto Repeat** | Go live | Open the step again and select the recurring documents again. |
