# Setup wizard

QuickBooks Setup is the guided setup of one QuickBooks company. It has six steps and a company list. This page tells you what each step shows, what to do, and what each message means.

Open **Setup** in the QuickBooks sidebar. The route is `/desk/quickbooks/quickbooks-setup`. To save a step, you need the role QuickBooks Manager or System Manager.

## How the setup works

- The page head shows **QuickBooks Setup** on the company list, and **QuickBooks Setup / {company}** on a step. Click **QuickBooks Setup** to open the company list.
- A progress bar in six parts is at the top of each step. Under each part is its caption: **Before you start**, **Connect**, **Company**, **Migration**, **Taxes & fields**, and **Move data**.
- Click a caption to open its step. A later step stays disabled until the earlier steps are complete. Its tooltip says "Complete the earlier steps first."
- Each step has a title, one sentence, its fields, and a footer. The footer has **Back** on the left and one button on the right.
- When a step is not ready, the button on the right looks inactive but stays clickable. A click shows an orange message that says what is missing.
- Each step saves its own values. You can open a step again and save it again. A second save does not make a second copy of a record.
- The tax code load, the check of your data, and the migration run as background jobs. The step reads the state again until the job ends. You can leave the page while a job runs.
- The address of the page holds the company and the step. When you reload the page, the same step opens again.

If the page cannot read the setup state, it shows "The setup could not load". Read the message, then click **Try again**.

## Before you start

**Title:** "Before you start"

**What are you connecting?** Select one card:

| Card | Use |
| :- | :- |
| **A test company** | An Intuit sandbox. Use the development keys of your Intuit app. |
| **My real books** | Your live QuickBooks company. Use the production keys of your Intuit app. |

Start with a test company. When you are ready, **Set up production** on the Connect step copies your settings to a production setup. After the first save, a company keeps its environment, and the other card is disabled.

**You'll need:**

- Admin access to your QuickBooks company.
- An Intuit developer app (Client ID and Secret). Create an app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`. The row shows the redirect URI of your site. Click **Copy**, then add the URI to the Intuit app. **Open Intuit Developer** opens your workspaces on the Intuit Developer portal, where your apps and their keys are.
- The date you want to start working in ERPNext.

Click **Continue** to open the Connect step. The step saves nothing.

If the site has no host name, the row shows "The site has no host name yet." instead of the redirect URI. Set the host name of the site first.

## Connect

**Title:** "Connect your QuickBooks account"

A card at the top shows the QuickBooks company: its name, the environment, the country, and the currency. Before the first connection it shows "Not connected yet".

**What you enter:**

| Field | Value |
| :- | :- |
| **Client ID** | The Client ID of the Intuit app. |
| **Client Secret** | The Client Secret of the Intuit app. When a secret is saved, the empty field shows its last four characters after a mask, for example "••••••••4f2a". Keep the field empty to keep the saved secret. |
| **Webhook Verifier Token** | Optional. In the box **3. Set up webhooks**, copy the Endpoint URL of your site, for example `https://example.com/api/method/quickbooks_integration.api.webhooks.receive`. Paste it on the Webhooks page of the Intuit app, select the events, and save. Then turn on **Show verifier token** on that page and copy the token here. With it, changes in QuickBooks come in at once, and ERPNext also checks QuickBooks every 6 hours as a safety net. Without it, ERPNext checks QuickBooks every 15 minutes. Keep the field empty to keep the saved token. |

**What to do:**

1. Enter the Client ID and the Client Secret.
2. Click **Connect to QuickBooks** on the card. ERPNext saves the keys and opens the Intuit page.
3. On the Intuit page, select your QuickBooks company and give consent.
4. Intuit opens the Connect step again. Wait until the card shows the company name, the country, and the currency.
5. Click **Continue**.

While ERPNext reads your QuickBooks company, the card shows "Reading your QuickBooks company…". After the first connection, the button on the card is **Reconnect**. Use it when QuickBooks refuses the saved access.

**Set up production:** a test company shows "This is a test company". Click **Set up production**, and enter the name of the new ERPNext company. ERPNext makes a new production setup, and copies these settings from the test company: the sync direction and speed, the sync rules, the attachment settings, the TaxJar options, and the defaults of Map taxes. When the tax codes of the production company load, each code takes the mapping of the test code with the same name, if its template belongs to the new company. The keys, the ERPNext company, the dates, and the data start fresh. The test company stays as it is.

**Messages on this step:**

- "Enter the Client ID first." or "Enter the Client Secret first." You clicked **Connect to QuickBooks** with an empty key.
- "Connect to QuickBooks first." You clicked **Continue** before the connection.
- "Click Reconnect first." QuickBooks refused the saved access.
- "Wait until ERPNext reads your QuickBooks company." The read of the company is not complete.
- "Click Try again to read your QuickBooks company." The read of the company failed. Click **Try again** on the card.
- "QuickBooks did not connect", with the reason. Check the keys and the environment. Development keys work only with a test company. Then click **Reconnect**.
- "ERPNext could not read your QuickBooks company". The background job did not answer in two minutes. Make sure that the background workers of the site run, then click **Try again**.

## Company

**Title:** "Set up your company"

Your QuickBooks books go into one ERPNext company. One ERPNext company has one QuickBooks company.

**ERPNext company:**

| Field | Value |
| :- | :- |
| **ERPNext company** | **Create new** (default) or **Use existing**. |
| **Company name** | Shows with **Create new**. ERPNext makes this company with the QuickBooks country and currency, and with the QuickBooks chart of accounts. The default is the QuickBooks company name. |
| **Company** | Shows with **Use existing**. The list shows only the companies that use the QuickBooks currency and have no QuickBooks company yet. The Move data step then finds the records with the same name in the two systems. |

**Where will your team work after the move?** This decides what happens to new entries from your go-live date. Select one card:

| Choice | What happens | Mode after Finish |
| :- | :- | :- |
| **QuickBooks → ERPNext** (default) | Keep working in QuickBooks. New entries copy into ERPNext. | One-way Sync |
| **ERPNext → QuickBooks** | Disabled. This direction comes in a later version. Choose **Both ways** to send ERPNext documents to QuickBooks. | — |
| **Both ways** | Work in either. Changes copy across in both directions. | Two-way Sync |
| **Don't sync** | Stop using QuickBooks. It stays as a read-only archive. | Migrate |

The choice waits on the connection. The **Finish** button of Move data turns on the sync, but only when the books match. Read [the modes](modes.md) before you select a direction.

**Sync speed:** this screen has no choice of speed. The **Webhook Verifier Token** on the Intuit app screen sets it: with the token, the sync is instant; without it, ERPNext checks QuickBooks every 15 minutes.

**What syncs** lists the record types that sync, with the direction of each.

**More options:**

| Rule | Value |
| :- | :- |
| **When both systems change a record** | Shows with **Both ways**. The conflict rule. See [the conflict rules](review.md#conflict-rules-d17). |
| **When a synced document changes in QuickBooks** | The edit rule. See [the edit rule](review.md#edit-rule-d18). |

**Custom fields:** copy the values of your own fields between QuickBooks and ERPNext. One list shows three kinds of rows:

- A field map: the QuickBooks field and its record, an arrow for the direction, and the ERPNext field and its document. The **⋯** menu has **Edit** and **Remove**.
- A QuickBooks custom field that is on and has no map, with **Map**.
- An ERPNext custom field of a synced document that has no map, with **Map**.

**Map** and **Map a field** open the dialog **Map a field**:

| Field | Value |
| :- | :- |
| **QuickBooks record** | The record type, for example Invoice. A row with no map fills it in. |
| **ERPNext document** | Shows only when the record goes into more than one document type, for example a sales receipt. |
| **QuickBooks field** | A custom field of the QuickBooks company, or **Another field (by name)**. QuickBooks has custom fields only on sales forms and purchase orders, and they hold text. |
| **Field path** and **Value type** | Show with **Another field (by name)**. The path is the name of the field in the QuickBooks record, for example DocNumber or BillAddr.City. |
| **ERPNext field** | Only the fields that a person can fill in and that can hold the value type. |
| **Copy** | **Into ERPNext**, **Into QuickBooks**, or **Both ways**. |

Each map saves at once, and the next sync uses it. It does not wait for **Continue**. **Remove** asks first. The values that were already copied stay. **Map fields** on the [Exceptions page](review.md) opens this section.

**What the button does:** **Continue** saves the company and the sync choice. Then the History step opens.

**After the migration starts:** the company stays the same. The step shows the company as text, with "The company stays the same after the migration starts." The sync choice stays open.

**Messages on this step:**

- "Select where your team works after the move."

## History

**Title:** "What comes over from QuickBooks"

Choose how much history to copy and when you go live.

A timeline shows three parts. It changes when you change a date:

| Part | What comes over |
| :- | :- |
| **Before {copy date}** | The QuickBooks totals become the opening balances. |
| **{copy date} – {day before go-live}** | Each QuickBooks transaction is copied over. Each one becomes a real ERPNext document. |
| **From {go-live date}** | The sync of the Company step runs. |

**What you enter:**

| Field | Value |
| :- | :- |
| **Copy QuickBooks transactions from** | Optional. The first date of the transactions to copy. Leave it empty, or the same as the go-live date, to copy no transactions. Then the timeline has two parts. |
| **Go-live date** | Required. The default is the day after the last closed fiscal year. |

The opening balances are on the opening date: the day before the copy date. With no copy date, it is the day before the go-live date.

**What the button does:** **Continue** saves the two dates. Then the Map taxes step opens.

**After the migration starts:** the dates are locked. The step says "These dates are locked, because data started moving."

**Messages on this step:**

- "The start date is empty, so select one." The go-live date is empty.
- "The copy date is after the go-live date, so select an earlier copy date."

## Map taxes

**Title:** "Map your taxes"

Each QuickBooks tax code becomes an ERPNext tax template.

When the step opens the first time, ERPNext loads the tax codes from QuickBooks by itself. The step shows "ERPNext reads your tax codes from QuickBooks…" until the load ends.

The step is one table: **QuickBooks tax code** on the left, an arrow, and **ERPNext template** on the right.

**What you enter:**

1. For each tax code, select a template, or select **— Do not map —**. A code for sales and purchases has two fields, **Sales** and **Purchase**. A code with no template stops the step.
2. Make sure that the last row, **Opening balances**, has an account. The opening entries post against this account. Its balance is zero after the migration. The default is the Temporary account of the company.
3. Optional: click **More options** to change the other defaults.

**More options:**

| Field | Value |
| :- | :- |
| **Warehouse** | The warehouse of the opening stock and of each stock line. |
| **Customer group**, **Supplier group**, **Item group** | The groups of the new customers, suppliers, and items. |
| **QuickBooks classes become** | **Cost Center** (default), **Accounting Dimension**, or **Project**. |
| **QuickBooks locations become** | **Accounting Dimension** (default), **Cost Center**, or **Project**. |
| **Stock value tolerance** | The largest stock value difference that is allowed when ERPNext checks the books. |
| **Keep the QuickBooks tax on documents from QuickBooks** | Shows only when TaxJar Integration is installed. |
| **Send documents from QuickBooks to TaxJar for filing** | Shows only when TaxJar Integration is installed. |

Click **Reload** above the table to read the tax codes from QuickBooks again, for example after you add a tax code in QuickBooks.

**What the button does:** **Move data** saves the tax map and the defaults. Then the Move data step opens. While a code has no template, the button looks inactive, and a click names the first code to map.

**Messages on this step:**

- "Select a template for {code}, or select Do not map."
- "Wait until the tax codes load." The load runs.
- "The tax codes did not load", with the reason. Click **Try again**.
- "The tax codes are not loaded". Click **Load tax codes**.
- "No tax codes". QuickBooks has no tax code for this company, so there is nothing to map. You can continue. Click **Load again** after you add a tax code in QuickBooks.

## Move data

**Title:** "Move your data to ERPNext"

ERPNext copies your records and balances, then checks that the books match.

### Before the migration

When the step opens the first time, ERPNext checks your data by itself. The card **Check your data** shows "ERPNext reads your QuickBooks lists…" until the check ends.

The card then shows:

- One row for each item that needs your action, for example a customer with the same name as a supplier. Click **See names** to see the records.
- "Nothing needs your attention." or "Nothing else needs your attention."
- A count of notes, for example "4 notes". Hold the pointer on the count to read the notes. A note tells you about a limit, for example that payroll does not move.

To run the check again, click **Check again** at the top of the card.

**Existing company only:** the card **Records that are already in ERPNext** shows. ERPNext looks for customers, suppliers, items, and accounts with the same name in the two systems.

1. Click **Find matching records**. While the search runs, the card shows "ERPNext looks for matching records…". Then the result shows on the card.
2. Click **Review pairs**.
3. In the dialog, select the pairs that are the same record.
4. Click **Use selected pairs**. ERPNext links these pairs and makes each other record new. The card shows **Reviewed**.

If no record matches, the card says "No QuickBooks record matches an ERPNext record. ERPNext makes each record new."

**What the button does:** **Start migration** starts the migration. The step then shows the four rows below.

### During the migration

The step shows four rows:

1. **Customers, suppliers, and items**
2. **Opening balances**
3. **Older transactions**. The row shows "Not selected" when **Bring older transactions** is off.
4. **Check that the books match**

Each row shows its state. A running row shows "Moving…". A complete row shows the number of records. The step says "You can leave this page. The migration continues."

If a job stops, a red alert "The migration stopped" shows the reason. The button changes to **Resume**. Fix the cause, then click **Resume**. The migration continues from the part that stopped. A second run does not make a second copy of a record.

### After the migration

Under the checklist, one row shows the result of the check:

- **Books match on {opening date} and {today}**: ERPNext agrees with QuickBooks. Without older transactions, the check runs on the opening date only.
- **Books do not match on …**: the rows under it name each check that differs, with its number of differences.

Click **See check** to open the full check, with each row of each check.

ERPNext does these checks:

- Each list has the same number of records.
- Each account has the same balance.
- Each customer and supplier owes the same amount.
- Each item has the same stock quantity and value.
- The opening balance account is zero.
- A second run makes no new documents.

When records need review, a yellow alert says how many, for example "4 records need review." Click **Review** to open the [review page](review.md). A record that ERPNext cannot post goes to the review page. It does not stop the migration.

**More options** before the start: **Copy attachments** and **Largest attachment (MB)**. The migration copies the attachments of the documents it makes.

**More options** at the end: shows only when QuickBooks has recurring templates. The migration made each QuickBooks recurring template a draft document with a disabled Auto Repeat. Select the templates that ERPNext runs from now on. Stop the template in QuickBooks first. If the two systems run the same template, both make the same documents.

**What the button does:** the last button finishes the setup.

- **Finish and start syncing**: the Company step chose a sync, and the books match. Finish sets the mode of that choice.
- **Finish**: the Company step chose **Don't sync**, or the books do not match. The mode is Migrate. When the books do not match, the step shows "Sync stays off for now": fix the differences, run the check again, then open the setup and finish again.

Finish also turns on the selected recurring documents and completes the setup. Then the company list opens. With recurring documents selected, a dialog asks "Stop these {n} templates in QuickBooks first. Turn them on in ERPNext now?" first.

**Messages on this step:**

- "Wait until the check of your data ends."
- "Your data is not checked yet". Click **Check my data**.
- "The check of your data did not end". ERPNext could not read QuickBooks. Click **Try again**.
- "Find the matching records first." or "Review the pairs first." Existing company only.
- "Wait until the search for matching records ends." Existing company only.
- "A job of this step stopped", with the reason. Fix the cause, then try again.
- "Wait until the migration ends."
- "Wait until the tax codes load. Then resume." A tax code load runs.

## The company list

When a setup is complete, the **Connections** page opens on the company list. It has no progress bar and no footer. **Add connection** in the page head starts a new setup at the Before you start step.

**Connected & syncing** has one card for each company with a complete setup, and the count of these companies:

- The QuickBooks and ERPNext marks, with the sync direction between them.
- The QuickBooks company name and a dot for the environment: a dashed grey ring for Sandbox, a green dot for Production. Hold the pointer on the dot to read it.
- The sync: **Not syncing**, **Syncing from QuickBooks**, **Syncing both ways**, or **Paused**. When QuickBooks refused the saved access, "access expired" follows in red, and the card shows **Reconnect**. **Reconnect** opens the Connect step.
- **Settings**. It opens the Company step of that company, where the sync choice and the custom fields are.
- The chevron opens the details. A card with expired access opens by itself.

The details have two parts:

- What to review, with the count. One row for each cause, each with the action that fixes it: "The books do not match" (**See check**), "{n} records failed to sync" (**Open**, the Failed tab of Activity), a tax code with no mapping (**Map**, the Map taxes step), and the other causes of the [Exceptions page](review.md) (**Review**). With nothing to review, the part says "Nothing to review."
- The counts: **Invoices** and **Bills** that synced, **Accounts mapped** ("91 of 91"), and **Live since**, the date the setup finished.

**Finish setting up** has one row for each unfinished setup: the name and the environment dot, the currency and when the setup started, the step it is at ("Step 3 of 6 · Company") over a progress bar, and **Continue**.

With no QuickBooks company, the page shows "Connect your first QuickBooks company" and **Add connection**.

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
| **Start Date Missing** | History | Select a go-live date. |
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
| **Sync Running** | Move data | The connection syncs. Select **Don't sync** on the Company step, finish, then resume. |
| **Migration Not Complete** | Move data | Wait until the migration ends, then click **Finish**. |
| **Sync Choice Missing** | Company | Select where your team works after the move. |
| **Dates in the Wrong Order** | History | Select a copy date before the go-live date. |
| **Not a Test Company** | Connect | Only a test company can be copied to production. |
| **Unknown Auto Repeat** | Move data | Open the step again and select the recurring documents again. |
