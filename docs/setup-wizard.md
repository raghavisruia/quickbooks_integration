# Setup wizard

QuickBooks Setup is the guided setup of one QuickBooks company. It has eleven screens in six phases, and a company list. This page tells you what each screen shows, what to do, and what each message means.

Open **Connections** in the QuickBooks sidebar. The route is `/desk/quickbooks/quickbooks-setup`. To save a screen, you need the role QuickBooks Manager or System Manager.

## How the setup works

- The page head shows **Connections** on the company list, and **Connections / {connection}** on a screen. Click **Connections** to open the company list.
- A progress bar in six parts is at the top of each screen. Under each part is the caption of its phase: **Before you start**, **Connect**, **Company**, **Migration**, **Taxes & fields**, and **Move data**. On a phone, only the caption of the open phase shows.
- Click a caption to open the first screen of its phase. A later phase stays disabled until the earlier screens are complete. Hold the pointer on it to read "Complete the earlier steps first."
- Each screen asks one question. It has its fields and a footer with **Back** on the left and one button on the right.
- When a screen is not ready, the button on the right looks inactive but stays clickable. A click shows an orange message that says what is missing.
- Each screen saves its own values. You can open a screen again and save it again. A second save does not make a second copy of a record.
- The read of the QuickBooks company, the tax code load, the check of your data, and the migration run as background jobs. The screen reads the state again until the job ends. You can leave the page while a job runs.
- The address of the page holds the connection and the screen. When you reload the page, the same screen opens again.

If the page cannot read the setup state, it shows "The setup could not load". Read the message, then click **Try again**.

| Phase | Screens |
| :- | :- |
| Before you start | Welcome |
| Connect | Books, Intuit app, Sign in |
| Company | Company, After the move |
| Migration | History |
| Taxes & fields | Taxes, Custom fields |
| Move data | Review, Moving data |

## Before You Start

### Welcome

**Title:** "Move from QuickBooks to ERPNext"

A walkthrough video is at the top. Click the play mark to play it. Nothing loads from YouTube before you click.

Three cards list what to have ready:

1. **Sign in to QuickBooks**. The card opens QuickBooks Online.
2. **Create an Intuit Developer App**, for its **Client ID** and **Client Secret**. The card opens the Intuit Developer portal. Create an app for QuickBooks Online with the scope `com.intuit.quickbooks.accounting`.
3. **Choose your go-live date**: the date from which your team works in ERPNext.

Click **Get started**. The screen saves nothing.

## Connect

### Books

**Title:** "Which books are we connecting?"

Select one card:

| Card | Use |
| :- | :- |
| **Production** | Your live QuickBooks company. Use the production keys of your Intuit app. |
| **Sandbox** | An Intuit test company. Use the development keys of your Intuit app. It is safe to do the move again. |

You can start with a sandbox. When you are ready, **Set up production** on the Sign in screen copies your settings to a production setup. After the first save, a connection keeps its environment, and the other card is disabled. Hold the pointer on it to read why.

Click **Continue**. The screen saves nothing.

### Intuit App

**Title:** "Link your Intuit app"

The screen has three boxes. **Open Intuit Developer** opens the Intuit Developer portal, where your apps and their keys are.

**1. Add the redirect URI.** The box shows the redirect URI of your site, for example:

```text
https://your-site.example.com/api/method/quickbooks_integration.api.oauth.callback
```

Click **Copy**, then add the URI to the Redirect URIs of your Intuit app. Intuit needs HTTPS for production. If the site has no host name, the box shows "The site has no host name yet." Set the host name of the site first.

**2. Set up webhooks.** The box shows the Endpoint URL of your site, for example:

```text
https://your-site.example.com/api/method/quickbooks_integration.api.webhooks.receive
```

1. Click **Copy**.
2. On the Webhooks page of your Intuit app, paste the URL as the **Endpoint URL**.
3. Select the events of the records to sync, and save.
4. Turn on **Show verifier token** on the same page, and copy the token into **Webhook Verifier Token**.

The token is optional, and it sets the sync speed:

- With the token, changes in QuickBooks come in at once. ERPNext also checks QuickBooks every 6 hours as a safety net.
- Without the token, ERPNext checks QuickBooks every 15 minutes.

Keep the field empty to keep the saved token.

**3. Paste the keys.**

| Field | Value |
| :- | :- |
| **Client ID** | The Client ID of the Intuit app. |
| **Client Secret** | The Client Secret of the Intuit app. When a secret is saved, the empty field shows its last four characters after a mask, for example "••••••••4f2a". Keep the field empty to keep the saved secret. |

Click **Continue**. ERPNext saves the keys and opens the Sign in screen.

**Messages on this screen:**

- "Enter the Client ID first." or "Enter the Client Secret first."

### Sign In

**Title:** "Sign in to QuickBooks"

The box shows the QuickBooks and ERPNext marks, and the state of the sign-in between them.

1. Click **Sign in with Intuit**. Intuit opens in a new tab. If the browser blocks the tab, this tab goes to Intuit.
2. On the Intuit page, select your QuickBooks company and give consent.
3. Go back to the setup tab. While ERPNext reads your QuickBooks company, the box shows "Reading your QuickBooks company…".
4. Wait until the box shows **Connected to {company}**, with the environment, the country, and the currency.
5. Click **Continue**.

A setup stays with the company that it read. To add another QuickBooks company, click **Add connection** on the **Connections** page.

The box can also show these states:

| State | What to do |
| :- | :- |
| **Not connected yet** | Click **Sign in with Intuit**. |
| **The access expired** | QuickBooks refused the saved access. Click **Sign In to {company}**, and pick that company on the Intuit page. |
| **The sign-in did not finish** | Intuit gave access, but the return to ERPNext failed. Click **Sign in with Intuit** again. |
| **QuickBooks did not connect**, with the reason | Check the keys and the environment. Development keys work only with a sandbox. Then sign in again, or click **Try again**. When the setup already has a company, the box shows its name and **Sign In to {company}**. |
| "You picked another QuickBooks company. Sign in to {company}, or set up the other company." | You picked a different company on the Intuit page. Click **Sign In to {company}** and pick that company. Or click **Set Up Another Company** to set up the company that you picked. |
| **ERPNext could not read your QuickBooks company** | The background job did not answer in two minutes. Make sure that the background workers of the site run, then click **Try again**. |

**Set up production:** a connected sandbox shows the alert "This is a sandbox company" at the top. Click **Set up production**, and enter the name of the new ERPNext company. Your sandbox stays as it is. ERPNext makes a new production connection, and opens its Intuit app screen.

- **Copied:** the tax mapping, the sync direction, and the custom fields. When the tax codes of the production company load, each code takes the mapping of the sandbox code with the same name, if its template belongs to the new company.
- **Set up fresh:** the production keys, the ERPNext company, and your real data.

**Messages on this screen:**

- "Sign in with Intuit first."
- "Sign in with Intuit again first."
- "Wait until ERPNext reads your QuickBooks company."
- "Click Try again to read your QuickBooks company."

## Company

### Company

**Title:** "Where Should Your Books Live?"

Your QuickBooks books go into one ERPNext company. One ERPNext company has one QuickBooks company.

| Choice | Field |
| :- | :- |
| **Create a new company** (default) | **Company name**. ERPNext makes this company in the QuickBooks currency, with the QuickBooks country and chart of accounts. The default is the QuickBooks company name. |
| **Use an existing one** | **Company**. The list shows only the companies in the QuickBooks currency that have no QuickBooks company yet. The Review screen then finds the records with the same name in the two systems. |

Click **Continue**.

**After the migration starts:** the screen shows the company as a card, with its country, currency, abbreviation, and number of accounts. **Open** opens the Company. A **Locked** badge shows. Hold the pointer on it to read "The company cannot change, because data started moving into it."

### After the Move

**Title:** "Where Will Your Team Work After the Move?"

This decides what happens to new entries from your go-live date. Select one card:

| Card | What happens | Mode after the move |
| :- | :- | :- |
| **Sync QuickBooks to ERPNext** (default) | Keep working in QuickBooks. New entries copy into ERPNext. | One-way Sync |
| **Sync both ways** | Work in either system. Changes copy across in both directions. | Two-way Sync |
| **No sync** | Work only in ERPNext. QuickBooks stays as a read-only archive. | Migrate |

The sync starts at the end of the move, and only when the books match. Read [the modes](modes.md) before you select a card.

The screen has no choice of speed. The **Webhook Verifier Token** on the Intuit app screen sets it.

**More options** (not with **No sync**):

| Rule | Value |
| :- | :- |
| **When both systems change a record** | Shows with **Sync both ways**. The conflict rule. See [the conflict rules](review.md#conflict-rules-d17). |
| **When a synced document changes in QuickBooks** | The edit rule. See [the edit rule](review.md#edit-rule-d18). |

Click **Continue**. The choice stays open after the migration starts.

**Messages on this screen:**

- "Select where your team works after the move."

## Accounts

### Accounts

**Title:** "Review Your Chart of Accounts"

ERPNext reads the QuickBooks accounts, and it changes nothing in QuickBooks. It places each account in the ERPNext chart by its QuickBooks type and detail type. No rule reads an account name. A QuickBooks sub-account stays under its QuickBooks parent, which becomes a group. Nothing is made in ERPNext before you apply the structure.

**Pending to Review** shows one card for each finding:

| Finding | Suggested | Other Option |
| :- | :- | :- |
| **Deleted in QuickBooks, Not Used**: inactive accounts with no balance | **Leave Them Out** | Keep them, turned off |
| **Same Number Twice**: two accounts with one number | **Move the Entries** to one account | Give one account a new number |
| **No Number**: accounts with no number, when the others have numbers | Give the next free number of the group | Keep them with no number |
| **Company Default Accounts**: more than one receivable or payable account | The account with the largest balance | Another account |
| **Unused Standard Accounts**: standard ERPNext accounts that no QuickBooks account uses | Turn them off | Keep them |

The first card that needs you is open. The other cards show only their heading: click the arrow to open one. Click **Accept** to use the suggested option, or click **Other Option** and then **Use This Instead**. The card then closes to its heading, with **Change**. Click the arrow to see the rows and the choice.

**Preview**, next to the title, opens **Proposed Structure**: the tree of groups and accounts. Drag an account by the handle on the left of its row to another group, or click the handle to pick a group. **Add Group** adds a group under a group. **How ERPNext Places Each Account**, under the tree, shows the rules. **Back to Review** opens the cards again.

Click **Review Structure** when no card waits, then click **Apply Structure**. The accounts come in later with this structure. If the company already has the accounts, a background job moves them.

## Migration

### History

**Title:** "How much history should come over?"

A timeline shows what comes over. It changes when you change a date:

| Part | What comes over |
| :- | :- |
| **Before {opening date}** | The QuickBooks totals become the opening balances. |
| **{copy date} – {day before go-live}** | Each QuickBooks transaction is copied over. Each one becomes a real ERPNext document. |
| **From {go-live date}** | The choice of the After the move screen. |

| Field | Value |
| :- | :- |
| **Copy QuickBooks transactions from** | Optional. The first date of the transactions to copy. Leave it empty, or the same as the go-live date, to copy no transactions. Then the timeline has two parts. |
| **Go-live date** | Required. The default is the day after the last closed fiscal year. |

The opening balances are on the day before the copy date. With no copy date, they are on the day before the go-live date. For balances only, set both dates the same.

Click **Continue**.

**After the migration starts:** the dates are read-only. A **Locked** badge says "The dates cannot change, because data started moving."

**Messages on this screen:**

- "The start date is empty, so select one." The go-live date is empty.
- "The copy date is after the go-live date, so select an earlier copy date."

## Taxes & Fields

### Taxes

**Title:** "Review Tax Templates"

Each QuickBooks tax code becomes an ERPNext tax template. Each part of its rate (state, county, city, district) becomes one tax row in that template.

When TaxJar calculates the tax of the company, ERPNext disables the sales templates from QuickBooks. TaxJar adds the tax of new documents, and a second template would add the tax again. The documents from QuickBooks keep their tax rows. The purchase templates stay on. The company's default template stays on.

When the screen opens the first time, ERPNext loads the tax codes from QuickBooks by itself. The screen shows "ERPNext reads your tax codes from QuickBooks…" until the load ends. **Fetch Updates**, next to the title, reads the tax codes again, for example after you add a tax code in QuickBooks. Your choices stay.

The screen has two stat cards, **REVIEW** and **NO ACTION**. Each card shows a number and opens its list when you click it:

- **Review**: the number of cards that wait for you. The list has one card for each item that needs you. Click **Accept** to use the suggested option, or click **Other Option**. A card that is done closes to its heading, with **Change** and an arrow that shows the choice.
  - **Repeated Names**: two QuickBooks tax codes have one name. ERPNext suggests a template name with the rate, or with the code ID when the rates are equal. You can type your own names.
  - **Agency Accounts**: ERPNext did not find the payable account of a tax agency. It suggests the account that QuickBooks posts the tax of that agency to. ERPNext never makes an account for one rate unless you choose it.
  - **Older Tax Accounts**: tax accounts that no tax code uses. Keep them, or close them to new documents.
  - **Other Checks**: the checks that found nothing.
- **No Action**: the number of tax codes that need nothing. The list shows these codes by state. A code on a card that waits is in Review only. Open a state to see a card for each code: its rate and a line for each part of the rate (state, county, city, district). The card shows its template only when the template name differs from the code name. Hold the pointer on a card and click the pencil to choose another template. Search finds a code, a state or a county.

The **Opening Balance Account** row and **More options** are under the No Action list. The opening entries post against this account. Its balance is zero after the move. The default is the Temporary account of the company.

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

Click **Continue** when no card waits on **Review**. ERPNext saves the tax map and the defaults.

**Messages on this screen:**

- "Resolve the items to review first."
- "Wait until the tax codes load." The load runs.
- "The tax codes did not load", with the reason. Click **Try again**.
- "The Tax Codes Are Not Loaded". Click **Load Tax Codes**.
- "No Tax Codes". QuickBooks has no tax code for this company, so there is nothing to match. You can continue. Click **Load again** after you add a tax code in QuickBooks.

### Custom Fields

**Title:** "Bring your custom fields along"

Copy the values of your own fields between QuickBooks and ERPNext. This screen is optional.

The screen has two sections:

- **Fields in ERPNext**: the ERPNext custom fields of the synced documents.
- **Fields in QuickBooks**: the QuickBooks custom fields of the sales and purchase forms.

Each row shows the field, an arrow, and the field of the other system that it maps to, or **Not mapped**. A map joins one field of each system, so it shows in both sections. The arrow points the way that the values go. Hold the pointer on it to read **Into ERPNext**, **Into QuickBooks**, or **Both ways**.

- A row with a map has a **⋯** menu with **Edit** and **Remove**.
- A row with no map has **Map**.
- **Map another field** opens the same dialog empty.

The dialog **Map a field**:

| Field | Value |
| :- | :- |
| **Record** | The QuickBooks record type, for example Invoice. A row with no map fills it in. |
| **Field** | A custom field of the QuickBooks company, or **Another field (by name)**. QuickBooks has custom fields only on sales forms and purchase orders, and they hold text. |
| **Field path** and **Value type** | Show with **Another field (by name)**. The path is the name of the field in the QuickBooks record, for example DocNumber or BillAddr.City. |
| **Document** | Shows only when the record goes into more than one document type, for example a sales receipt. |
| **Field** (ERPNext) | Only the fields that a person can fill in and that can hold the value type. |
| **Copy** | **Into ERPNext**, **Into QuickBooks**, or **Both ways**. |

Each map saves at once, and the next sync uses it: "Field map saved. The next sync uses it." **Remove** asks first. The values that were already copied stay. **Map fields** on the [Exceptions page](review.md) opens this screen.

A note under the sections says when the values copy:

- With **Sync QuickBooks to ERPNext**: "Values keep copying into ERPNext after the move."
- With **Sync both ways**: "Values keep copying both ways after the move."
- With **No sync**: "Values copy once, during the move."

Click **Continue**.

## Move Data

### Review

**Title:** "Review before migrating"

The screen has three parts.

**Your answers.** One card shows the move: the QuickBooks company, an arrow, and the ERPNext company. Under it, one row for each answer: **Company**, **After the move**, **Go-live date**, **History**, **Taxes**, and **Custom fields**. Hold the pointer on a row and click **Edit** to open its screen.

**Check your data.** When the screen opens the first time, ERPNext checks your data by itself. The card shows "ERPNext reads your QuickBooks lists…" until the check ends. The card then shows:

- One row for each item that needs your action, for example a customer with the same name as a supplier. Click **See names** to see the records.
- **Addresses ERPNext Refuses**, when TaxJar or USA Compliance checks addresses on your site. It lists each QuickBooks address with a state, a ZIP or a missing value that the site refuses. The customer or supplier moves without that address, and the address waits on the Review page. Correct the addresses in QuickBooks before the move, or add them in ERPNext after it. A ZIP+4 that QuickBooks keeps as 9 digits moves with its dash, for example 94105-1234.
- "Nothing needs your attention." or "Nothing else needs your attention."
- A count of notes, for example "4 notes". Hold the pointer on the count to read the notes. A note tells you about a limit, for example that payroll does not move.

To run the check again, click **Check again** at the top of the card.

**More options:**

- **Copy attachments** and **Largest attachment (MB)**. The migration copies the attachments of the documents it makes.
- **Records that are already in ERPNext**: with **Use an existing one** only. ERPNext looks for customers, suppliers, items, and accounts with the same name in the two systems.
  1. Click **Find matching records**. While the search runs, the card shows "ERPNext looks for matching records…".
  2. Click **Review pairs**.
  3. In the dialog, select the pairs that are the same record.
  4. Click **Use selected pairs**. ERPNext links these pairs and makes each other record new. The card shows **Reviewed**.

  If no record matches, the card says "No QuickBooks record matches an ERPNext record. ERPNext makes each record new."

Click **Move my data** to start the migration. The Moving data screen opens. After the start, this screen opens the Moving data screen.

**Messages on this screen:**

- "Wait until the check of your data ends."
- "Your data is not checked yet". Click **Check my data**.
- "The check of your data did not end". ERPNext could not read QuickBooks. Click the refresh button in the head of **Check Your Data**.
- "Find the matching records first." or "Review the pairs first." Existing company only.
- "Wait until the search for matching records ends." Existing company only.
- "A job of this step stopped", with the reason. Fix the cause, then try again.

### Moving Data

**Title:** "Moving your books…"

#### During the migration

The screen shows a checklist of the parts of the move:

1. **Customers, suppliers, and items**
2. **Opening balances**
3. **Older transactions**. The row shows "Not selected" when you copy no transactions.
4. **Check that the books match**

Each row shows its state. A running row shows "Moving…". A complete row shows the number of records. The screen says "You can leave this page. The migration continues."

If a job stops, a red alert "The migration stopped" shows the reason. The button changes to **Resume**. Fix the cause, then click **Resume**. The migration continues from the part that stopped. A second run does not make a second copy of a record.

#### After the migration

The title changes to "Your books are in ERPNext" when the books match, or to "Your records are in ERPNext" when they do not.

Under the checklist, one row shows the result of the check:

- **Books match on {opening date} and {today}**: ERPNext agrees with QuickBooks. Without older transactions, the check runs on the opening date only.
- **Books do not match on …**: the rows under it name each check that differs, with its number of differences.

Click **See check** to open Reconciliation, with each row of each check.

ERPNext does these checks:

- Each list has the same number of records.
- Each account has the same balance.
- Each customer and supplier owes the same amount.
- Each item has the same stock quantity and value.
- The opening balance account is zero.
- A second run makes no new documents.

When records need review, an alert says how many, for example "4 records need review." Click **Review** to open the [Exceptions page](review.md). A record that ERPNext cannot post goes to Exceptions. It does not stop the migration.

**The end of the setup:** the screen has no Finish button.

- When the books match, or you selected **No sync**, the screen completes the setup by itself. The sync of the After the move screen starts.
- When the books do not match, the alert "Sync stays off for now" shows. Fix the differences, run the check again, then open the setup again.

A walkthrough video of Activity, Exceptions, and Reconciliation shows at the end.

**More options** at the end shows only when QuickBooks has recurring templates. The migration made each QuickBooks recurring template a draft document with a disabled Auto Repeat. Select the templates that ERPNext runs from now on, and click **Turn on selected**. Stop the template in QuickBooks first. If the two systems run the same template, both make the same documents. A dialog asks "Stop these {n} templates in QuickBooks first. Turn them on in ERPNext now?" first.

**Messages on this screen:**

- "Wait until the migration ends."
- "Wait until the tax codes load. Then resume." A tax code load runs.
- "Select a recurring document first."

## The company list

The **Connections** page opens on the company list when a connection exists. It has no progress bar and no footer. **Add connection** in the page head starts a new setup at the Welcome screen.

**Connections** has one card for each company with a complete setup:

- The QuickBooks and ERPNext marks, with the sync direction between them.
- The QuickBooks company name and a mark for the connection. Hold the pointer on the mark to read **Connected**, **Access expired**, or **Not connected**.
- The environment and the sync: **Not syncing**, **Syncing from QuickBooks**, **Syncing both ways**, or **Paused**. When QuickBooks refused the saved access, "access expired" follows in red, and the card shows **Reconnect**. **Reconnect** opens the Sign in screen.
- A warning icon when records wait for review. Hold the pointer on it to read the count. A click opens the details.
- The pencil (**Settings**) opens the screens of that company, where the sync choice and the custom fields are.
- The chevron (**Details**) opens the details. A card with expired access opens by itself.

The details have two parts:

- What to review, with the count. One row for each cause, each with the action that fixes it: the books do not match (**See check**), records failed to sync (**Open**, Activity), a tax code with no mapping (**Map**, the Taxes screen), and the other causes of the [Exceptions page](review.md) (**Review**). With nothing to review, the part says "Nothing to review."
- The counts: **Invoices** and **Bills** that synced, **Accounts mapped** ("91 of 91"), and **Live since**, the date the setup finished.

**Finish setting up** has one row for each unfinished setup: the name and the environment, when the setup started, the phase it is at ("Step 2 of 6 · Connect") over a progress bar, and **Continue**.

With no QuickBooks company, the page shows "Connect your first QuickBooks company" and **Add connection**.

## Messages of the setup

The server shows these message titles. The [messages page](messages.md) has the cause and the fix of each one.

| Title | Screen | What to do |
| :- | :- | :- |
| **Reconnect Needed** | Sign in, Taxes | QuickBooks refused the saved access. Click **Sign in with Intuit** on the Sign in screen. |
| **QuickBooks Error** | Sign in, Taxes | Read the QuickBooks message, fix the cause, and try again. |
| **QuickBooks Not Reachable** | Sign in, Taxes | Check the network of the server, then try again. |
| **Connection Not Found** | Sign in | The connection does not exist. Open Connections again. |
| **Profile Missing** | Company | ERPNext has not read the QuickBooks company. Go back to the Sign in screen and wait for **Connected**. |
| **Currency Differs** | Company | Select a company with the QuickBooks currency. |
| **Company Exists** | Company | Select the company with **Use an existing one**, or enter another name. |
| **Company Already Linked** | Company | Another QuickBooks company uses this ERPNext company. Select another company. |
| **Company Not Available** | Company | You cannot read the company. Select another company. |
| **Company Permission Missing** | Company | Ask a System Manager for the permission on Company. |
| **Company Fixed** | Company | The migration started, so the company stays the same. |
| **Country Missing** | Company | Sign in again, so ERPNext reads the QuickBooks company again. |
| **Unknown Country** | Company | Select **Use an existing one** and select a company. |
| **Sync Choice Missing** | After the move | Select where your team works after the move. |
| **Start Date Missing** | History | Select a go-live date. |
| **Invalid History Start Date** | History | Move the copy date to the go-live date or before. |
| **Dates in the Wrong Order** | History | Select a copy date before the go-live date. |
| **Company Missing** | Taxes | Complete the Company screen first. |
| **Migration Running** | Taxes | Load the tax codes after the migration ends. |
| **Tax Code Not Mapped** | Taxes | Select a template for the code, or select **— Do not map —**. |
| **Opening Balance Account Missing** | Taxes | Select the opening balance account. |
| **Wrong Company** | Taxes | Select an account or a warehouse of the connected company. A group is not allowed. |
| **Setup Not Complete** | Review | Complete the screens up to Taxes. |
| **Check Your Data First** | Review | Run the check of your data again. |
| **No Matches** | Review | Click **Find matching records** first. |
| **Review the Matching Records** | Review | Click **Review pairs** and select the pairs. |
| **Records Not Moved** | Moving data | Some customers, suppliers, or items are not in ERPNext. Read the reason, then click **Resume**. |
| **Sync Running** | Moving data | The connection syncs. Select **No sync** on the After the move screen, then resume. |
| **Migration Not Complete** | Moving data | Wait until the migration ends. |
| **Not a Test Company** | Sign in | Only a sandbox can be copied to production. |
| **Unknown Auto Repeat** | Moving data | Open the screen again and select the recurring documents again. |
