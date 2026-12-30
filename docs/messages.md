# Messages

This page lists the messages of QuickBooks Integration, with the cause and the fix of each. A message dialog shows the title in bold. The message text follows the title.

In the message text, `{0}` and `{1}` stand for a value, for example a document name.

## Error messages

The app shows these messages when it refuses an action or stops a step. They are in the order of the title.

| Message | Cause | Fix |
| :- | :- | :- |
| **A Fix Exists**: A fix is in QuickBooks already. Undo it first, or check your data again. | **Fix** ran while the documents of an earlier fix are still in QuickBooks. | Click **Undo** to delete the earlier fix, or click **Check again**. |
| **Account Missing**: A QuickBooks line has no account, so add one in QuickBooks, then try again. | A line of a QuickBooks transaction has no account. | Add the account to the line in QuickBooks Online. Then use **Try again** on the review item. |
| **Account Not Moved**: Only an account from QuickBooks can move in this step. | You moved a group, or a standard ERPNext account, on **Proposed Structure** of the Accounts step. | Move only an account that came from QuickBooks. |
| **Action Does Not Fit**: {0} does not fit the item {1}, so clear its tick and try again. | A bulk action on the review page included an item that the action does not fit, for example after the item changed. | Clear the tick of that item. Then run the action again. |
| **Another Currency**: The account {0} is in another currency, so post this item by hand. | **Post as Journal Entry** found an account in another currency than the company currency. | Post the Journal Entry by hand. Then use **Link to an existing document**. |
| **Budget Not Supported**: The budget entry type {0} has no ERPNext form. Other forms: a line for a customer or a location, dates that are not whole fiscal years, or a class when the class target is not Cost Center. | An ERPNext Budget cannot hold this QuickBooks budget. The budget goes to review. | Make the Budget in ERPNext by hand. Then use **Ignore with a reason** on the review item. |
| **Chart Missing**: Company {0} has no {1} root account, so create its chart of accounts first. | The ERPNext company has no root account of this type. | Make the chart of accounts of the company. Then click **Migrate masters** again. |
| **Check the Rows**: Each row needs an item, a date, and a quantity above zero. | A row of the Fix dialog has no item, no date, or a quantity of zero or less. | Enter a quantity above zero for each row. |
| **Check Your Data First**: The check of your data did not end, so run the check again before you start. | You clicked **Start migration** before the check of your data ended, or the check failed. | Click the refresh button of **Check Your Data** on the Move Data step. Wait for the result. Then click **Start Migration**. |
| **Choose a Supplier**: Choose the supplier of the bill. | The Fix dialog adds a bill and has no supplier. | Select a supplier, or use an inventory adjustment. |
| **Choose an Account**: Choose the account for the adjustment. | The Fix dialog adds an inventory adjustment and has no account. | Select the adjustment account, for example Inventory Shrinkage. |
| **Columns Missing**: The file has no columns named Vendor and Tax ID. Add the Tax ID column to the report, then export it again. | **Import Supplier Tax IDs** got a file without the Vendor or the Tax ID column. | In QuickBooks, open the Vendor Contact List, click **Customize**, add **Tax ID**, run the report, and export it again. |
| **Company Already Linked**: {0} is linked to connection {1}, so select another company or remove that link. | Another connection uses this company. One company has one connection. | Select another company, or remove the company from the other connection. |
| **Company Exists**: A company {0} exists already, so select it with Use existing, or enter another name. | **Create new** found a company with the same name. | Select **Use existing** and that company, or enter another name. |
| **Company Fixed**: The migration into {0} has started, so the company cannot change now. | The migration wrote documents into the company. | Keep the company. To use another company, make a new connection. |
| **Company Missing**: The connection has no company yet, so finish the Company step first. | You loaded the tax codes before the Company step was complete. | Complete the Company step. Then load the tax codes. |
| **Company Not Available**: No company {0} is available to you, so select another company. | The company does not exist, or you cannot read it. | Select another company, or ask for read access to it. |
| **Company Permission Missing**: This step needs the {0} permission on Company, so ask a System Manager for that access. | Your role cannot read or create a Company. | Ask a System Manager for the permission. |
| **Conflict**: A conflict needs Keep QuickBooks or Keep ERPNext, so select one of them. | You used another action on a Conflict item. | Use **Keep QuickBooks** or **Keep ERPNext**. |
| **Connection Not Found**: Connection {0} does not exist, so open the setup again. | The setup page named a connection that was deleted, for example in another tab. | Open **QuickBooks Setup** again and select the company from the list. |
| **Country Missing**: The QuickBooks company has no country, so read the profile again. | The company profile has no country, so the app cannot make the company. | Click **Read again** in the Company step. |
| **Currency Differs**: {0} uses {1} and QuickBooks uses {2}, so select a company with the same currency. | The ERPNext company and the QuickBooks company use different currencies. | Select a company with the QuickBooks currency in the Company step. |
| **Currency Missing**: The QuickBooks row has no balance in {0}, so the app cannot post it. | An opening row in a second currency has no balance in that currency and no exchange rate. | Check the row and its exchange rate in QuickBooks Online. Then run the opening balances again, or post the balance by hand. |
| **Data Check Failed**: The check of your data failed, so click Check again on the Move data step. | The last **Check your data** run on the Move data step could not read QuickBooks. | See the Error Log. Then click **Check again** on the Move data step. |
| **Data Not Checked**: Your data is not checked yet, so click Check again on the Move data step. | You started the migration before the check of your data ended. | Click **Check again** on the Move data step, then **Start migration**. |
| **Dates Fixed**: The migration has started from the opening date, so the dates cannot change now. | The migration wrote documents from the opening date. | Keep the dates. |
| **Dates in the Wrong Order**: The copy date is after the go-live date, so select an earlier copy date. | On the History step, the copy date is after the go-live date. | Select a copy date on or before the go-live date. |
| **Dependency Missing**: {0} {1} is not in ERPNext yet, so this record waits for it. | The record needs a master or a document that is not in ERPNext yet, for example a supplier. | No action: the retry job tries the record again. If the record stays Failed, find the missing record on the Activity page and fix it first. |
| **Difference in QuickBooks**: The difference is inside QuickBooks, so post it with a party or a stock document, then resolve this item. | **Post as Journal Entry** cannot post a difference that QuickBooks holds on a receivable or a stock account. | Post the amount with a party or a stock document. Then use **Ignore with a reason**. |
| **Direction Missing**: Select a direction for the sync. | **Keep QuickBooks in sync** is on, but no direction is selected. | Select **QuickBooks → ERPNext** or **Both ways**. |
| **Document Mapped**: {0} {1} is mapped to QuickBooks {2} {3} already, so select another document. | **Link to an existing document** found a document that another QuickBooks record holds. | Select another document. |
| **Document Missing**: Select a document that exists. Other form: {0} {1} of this payment is not in ERPNext yet, so the payment waits for it. | The linked document does not exist. Or a payment refers to a document that the app has not posted yet. | Select a document that exists. A waiting payment gets a retry after its document posts. |
| **Duplicate Mapper**: Entity {0} is registered two times, so remove one registration. | An app or a code change registers one QuickBooks entity two times. | Give the message to the developer of the app. |
| **Export Too Large**: This export holds more than {0} records. Narrow the filters to {0} records or fewer. | The export of the Activity page has more rows than one export carries. | Narrow the filters, for example the dates. Then click **Export** again. |
| **Field Not Mappable**: {0} is a {1} or read-only field, so choose a field that a user can enter. | A QuickBooks Field Map row points to a field that cannot hold a value. | Select a field that a user can enter. |
| **Field Set by QuickBooks**: {0} comes from QuickBooks, so load the tax codes again in QuickBooks Setup. | You changed a value of a QuickBooks Tax Map row that comes from QuickBooks. | Click **Reload tax codes** in the Map taxes step. |
| **Field Set by Setup**: {0} changes only through QuickBooks Setup, so use the matching step there. | You changed a connection field that a wizard step sets. | Use the matching step of QuickBooks Setup. |
| **Field Type Differs**: {0} is a {1} field and the QuickBooks value is {2}, so choose a matching field. | The field type of the Field Map row does not match the ERPNext field. | Select an ERPNext field of a matching type. |
| **Finding Not Found**: The finding {0} is not open, so read the accounts again. | The Accounts step changed in another tab, or the accounts were read again. | Reload the page. Then choose again. |
| **Fiscal Year Exists**: A fiscal year {0} exists already, so add the year from {1} to {2} for {3} by hand. | The migration adds a missing fiscal year before it starts, and both names it tries are taken by other fiscal years. | Make the Fiscal Year for the company by hand, with another name. Then click **Resume**. |
| **Intuit App Keys Missing**: The connection has no client ID or client secret, so enter the Intuit app keys first. | Connect started without the keys. | Enter the client ID and the client secret in the Connect step. |
| **Invalid Company Choice**: Select Create new or Use existing. | The Company step got no choice, or another value. | Select **Create new** or **Use existing**. |
| **Invalid Field Path**: A legacy custom field path looks like CustomField[DefinitionId=1], so correct the path. Other forms: a standard path looks like DocNumber or BillAddr.City, and a DefinitionId is 1, 2, or 3. | The QuickBooks field path of a Field Map row has a wrong form. | Correct the path. |
| **Invalid Field Type**: A legacy custom field is always text, so set the field type to Text. | A Field Map row for a legacy custom field has another type. | Set the field type to Text. |
| **Invalid History Start Date**: The history start date is after the cutover date, so move it to the cutover date or before. | The history start date is after the cutover date. | Move the history start date to the cutover date or before. |
| **Invalid Pairs**: The pairs must be a list of entity and QuickBooks ID, so select them again. | The selected match pairs have a wrong form. | Click **Find matches** and select the pairs again. |
| **Invalid Row**: Tax map row {0} belongs to another connection, so load the tax codes again. | The Map taxes step sent a tax map row of another connection. | Click **Reload tax codes**. |
| **Item Closed**: The review item {0} is closed already. | Another user or job closed the item. | Click **Refresh** on the review page. |
| **Items Pending**: Resolve the items to review first. | You clicked **Apply Structure** while a card on the Accounts step waits. | Accept or choose an option on each card. Then apply the structure. |
| **Items Wait for You**: Resolve the Manual Review items first. | You clicked **Continue Sync** on the Exceptions page while records wait on Manual Review. | Resolve each pattern and record on **Manual Review**. Then continue the sync. |
| **Link Not Supported**: A QuickBooks {0} links to no posting, so make it by hand, then ignore this item. | You tried to link a budget, a recurring template, or an attachment. | Make the record by hand. Then use **Ignore with a reason**. |
| **Link Not Supported**: An edit in review links to no document: try it again, or ignore it with a reason. | You tried to link an Edit Held item or an item of an opening document. Its old document stays, so a link would count the amount two times. | Use **Try again**, or **Ignore with a reason** after you change the document by hand. |
| **Master Missing**: {0} {1} is not in ERPNext yet, so run the Move data step first. | An opening step needs a customer, a supplier, an item, or an account that is not in ERPNext yet. | Click **Resume** on the Move data step. |
| **Migration Not Complete**: The opening balances are not in ERPNext yet, so move them first. | The check of the books started before the opening balances moved. | Click **Resume** on the Move data step. |
| **Migration Not Complete**: The migration is not complete, so finish the Move data step first. | You clicked **Activate** before the migration ended. | Wait until the Move data step shows **Books match** or **Books do not match**. |
| **Migration Running**: The masters migration is running, so load the tax codes after it ends. Other forms: "A migration job is running, so wait for it to end." and "The masters migration is running already, so wait for it to end." | A migration job of the connection runs now. | Wait until the job ends. Then try again. |
| **Name Missing**: Type a name for each template. Or: Type a name for the new group. | A name was empty on the Taxes step (Repeated Names) or in **Add Group** on the Accounts step. | Type the name. Then save again. |
| **Name Taken**: A template named {0} exists already, so type another name. | The name that you typed for a repeated tax code is in use. | Type another name. |
| **No Amounts**: The review item has no amounts, so it cannot post a Journal Entry. | The item has no amounts to post. | Use another action, for example **Link to an existing document**. |
| **No Connection**: No QuickBooks company is set up yet. | You exported the Activity page before any QuickBooks company was set up. | Set up a company in **QuickBooks Setup** first. |
| **No Custom Fields**: QuickBooks has legacy custom fields only on {0}, so select one of them. | The Field Map row uses a legacy custom field on an entity that has none. | Select Invoice, SalesReceipt, Estimate, CreditMemo, RefundReceipt, or PurchaseOrder. |
| **No Matches**: No match result exists yet, so find the matches first. | You accepted pairs before a match search. | Click **Find matches**. |
| **No Record**: The document has no QuickBooks record. | You used **Retry** on a document that QuickBooks Integration does not sync. | No action. The document does not go to QuickBooks. |
| **Not a Conflict**: Only a Conflict item has this action. | You used **Keep QuickBooks** or **Keep ERPNext** on another item. | Use an action that the row shows. |
| **Not A Secret**: {0} is not a secret field, so it cannot be read here. | Code asked to decrypt a field that is not a secret. | Give the message to the developer of the app. |
| **Not a Test Company**: Only a test company can be copied to production. | **Set up production** runs only on a test (Sandbox) company. | Start a new setup with **My real books**. |
| **Not a Transaction**: Only a transaction can be tried again. | You used **Try again** on a master, a budget, or a recurring template. | Use another action. |
| **Not Allowed**: Only a System Manager or a QuickBooks Manager can read QuickBooks records here. | A user with no manager role called a support lookup (`api/inspect.py`). | Ask a System Manager or a QuickBooks Manager to run the lookup. |
| **Not Balanced**: The amounts of the review item do not balance. | The debits and the credits of the item differ. | Post the item by hand. Then use **Link to an existing document**. |
| **Not Held**: The record is not held as a conflict now. | The conflict is decided already. | Click **Refresh** on the review page. |
| **Nothing to Accept**: Nothing waits for an accept: check the books first, or the sync is already on. | You clicked **Accept and start sync**, but no books check has differences, or the sync is on. | Open **Reconciliation** and click **Check again**. If the sync is on, nothing is needed. |
| **One Conflict at a Time**: Decide each conflict on its own. | A bulk action included a Conflict item. | Decide each Conflict item on its own row. |
| **Opening Account Missing**: The connection has no opening balance account, so set it in the Map taxes step. | The opening step started with no opening balance account. | Set the opening balance account in the Map taxes step. |
| **Opening Balance Account Missing**: Select the opening balance account. | The Map taxes step has no opening balance account. | Select the account. The default is the Temporary Opening account of the company. |
| **Opening Item**: An opening item cannot be tried again, so use Post as Journal Entry. | You used **Try again** on an item of the opening balances. | Use **Post as Journal Entry**. |
| **Outbound Item**: An ERPNext document in review takes Try again or Ignore with a reason. | You used another action on an ERPNext document. | Use **Try again** or **Ignore with a reason**. |
| **Pair Changed**: {0} {1} is no longer a pair, so find the matches again. | A record of the pair changed after the match search. | Click **Find matches** again. |
| **Party Missing**: The Journal Entry {0} has no amount for {1}, so post the payment by hand, then link it. | A payment applies to an opening Journal Entry with no open amount for the party. | Check the party lines of the Journal Entry. Post the payment by hand, then link it. |
| **Profile Missing**: Read the QuickBooks company first, so the currency is known. Other forms: the company name is not known, or the region cannot be selected before the read. | The QuickBooks company profile is not read yet. | Click **Read QuickBooks company** in the Company step. |
| **QuickBooks Error**: the message from QuickBooks. | QuickBooks refused the call of the step. | Read the message. Fix the cause in QuickBooks Online or in the step, then run the step again. |
| **QuickBooks Not Reachable**: QuickBooks is not reachable, so check the network. | The site cannot reach QuickBooks Online. | Check the network of the server. Then try again. |
| **Read Only Query**: Only one SELECT statement can run here. | The support query got a statement that is not one SELECT. | Send one SELECT statement, with no `;`. |
| **Reason Missing**: Enter a reason to ignore the item. | **Ignore with a reason** got no reason. | Enter a reason. |
| **Reconnect Needed**: QuickBooks refused the stored sign-in, so connect to QuickBooks again. Other form: The connection has no stored sign-in, so connect to QuickBooks again. | QuickBooks refused the stored sign-in, or it expired. The connection status is now Reconnect Needed, and its jobs stop. | Click **Reconnect to QuickBooks** and give consent again. |
| **Records Not Moved**: The customers, suppliers, and items are not all in ERPNext yet, so move them first. | The opening balances started before each customer, supplier, and item was in ERPNext. | Read the rows that differ on the Move data step, fix them in QuickBooks, and click **Resume**. |
| **Review Item Incomplete**: A review item needs a value in: {0}. | A review item was saved without its connection, direction or category. The sync sets these, so this points to a fault in the app. | See the Error Log, then report the fault. |
| **Review the Matching Records**: Some QuickBooks records match records in ERPNext, so review the pairs before you start the migration. | You use an existing ERPNext company, and the pairs are not reviewed. | Click **Review pairs**, select the pairs that are the same record, and click **Use selected pairs**. |
| **Same Name Twice**: The two names must be different. | You typed the same template name for two tax codes. | Type a different name for each code. |
| **Schedule Not Supported**: The schedule {0} every {1} of a {2} has no Auto Repeat form, so set it up by hand. Other forms: the template makes two documents, the app posts the document type at once, or the schedule day has no Auto Repeat form. | An ERPNext Auto Repeat cannot hold the schedule of the QuickBooks recurring template. The template goes to review. | Set up the recurring document in ERPNext by hand. Then use **Ignore with a reason**. |
| **Setup Not Complete**: The earlier steps are not complete, so finish the steps up to Map taxes first. | The migration started before the steps up to Map taxes were complete. | Complete each step up to Map taxes. |
| **Sign-in Link Expired**: This sign-in link is old or was used already, so sign in to QuickBooks again. | The Intuit sign-in came back after 10 minutes, was used already, or came to another user. The page has **Open Connections**. | Sign in again: click **Sign in with Intuit** on the setup page, or **Connect to QuickBooks** on the connection form. |
| **Start Date Missing**: The start date is empty, so select one. | The History step has no go-live date. | Select the go-live date. |
| **Stock Goes Below Zero**: {0} items go below zero in the copied history. Fix them on this screen, or move balances only. | QuickBooks sold stock that it did not have on that date. ERPNext never allows negative stock, so the move waits. | Click **Fix all** on the Move data step to add the missing stock in QuickBooks, then the check runs again. Or set both dates the same on the History step to move balances only. |
| **Unit Prices With More Decimals**: QuickBooks unit prices need {0} decimals. Accept the fix of the prices on this screen first. | QuickBooks keeps unit prices with more decimals than the rates in ERPNext, for example a fuel price of 3.1032. ERPNext rounds the rate when it saves a document, so the totals would differ. | Open **Unit Prices With More Decimals Than ERPNext Keeps** in Check Your Data on the Move data step, and click **Accept**. The rates of the item tables then keep that number of decimals. Amounts keep 2 decimals. |
| **Stock Item**: Opening stock posts with a Stock Reconciliation, so enter it there and link it. | **Post as Journal Entry** cannot post opening stock. | Make a Stock Reconciliation on the opening date. Then use **Link to an existing document**. |
| **Sync Choice Missing**: Select where your team works after the move. | The Company step has no sync choice. | Select a card, or **Don't sync**. |
| **Sync Not Available**: The migration is not complete and reconciled, so the mode cannot change to {0} yet. | You selected a sync mode before the migration was complete and reconciled. | Complete the Migrate and Reconcile steps. |
| **Sync Running**: A sync job of the connection runs now, so try again in a minute. Other form: A sync job of the connection held the lock, so try again later. | A poll or a push of the connection holds the sync lock. | Try again after one minute. |
| **Sync Running**: The connection syncs now, so set the mode to Migrate before you run the migration again. | You started the masters or the opening migration while the mode is One-way Sync or Two-way Sync. | Set the mode to Migrate on the connection form. Then run the step again. |
| **Tax Code Not Mapped**: Select a template for {0}, or select Do not map. | A QuickBooks tax code has no template. | Select a template for the code, or select **— Do not map —**. |
| **Template Missing**: Tax code {0} applies to {1}, so select a template for each side. | A tax code has the status Mapped with no template on one side. | Select a sales template and a purchase template, as the code needs. |
| **Template Not Supported**: The app posts a {0} at once, and a template must stay a draft, so set it up by hand. | The recurring template is of a type that the app submits at once. The template goes to review. | Set up the recurring document by hand. Then use **Ignore with a reason**. |
| **The Fix Stopped**: QuickBooks refused the fix for {0}: the reason. | QuickBooks refused one document of the fix. The documents before it are in QuickBooks. | Read the reason. Click **Undo** to delete the documents made so far, or fix that item in QuickBooks. |
| **The Move Has Started**: The move has started, so change the stock in QuickBooks by hand. | **Fix** or **Undo** ran after the move started. The copied history includes the fix. | Change the stock in QuickBooks by hand. |
| **Too Many Rows**: Select up to 500 rows to try again. | The bulk retry of the Activity page got more than 500 rows, or a value that is not a row name. | Select fewer rows, or filter the list, then click **Retry** again. |
| **Undo Stopped**: QuickBooks refused to delete the fix for {0}: the reason. | QuickBooks refused to delete one document of the fix, for example because someone changed it. | Read the reason. Delete that document in QuickBooks by hand, then click **Check again**. |
| **Unknown Action**: {0} is not a review action. | The review page sent an action name that the app does not know. | Reload the page and use an action button. |
| **Unknown Auto Repeat**: {0} is not a recurring template of this connection, so select another one. | The Final Move step got an Auto Repeat of another connection. | Reload the page and select again. |
| **Unknown Country**: No country has the code {0}, so select the company by hand. | ERPNext has no country for the QuickBooks country code. | Make or select the company by hand, and use the path **Existing company**. |
| **Unknown Custom Field**: The last profile read found no custom field {0}, so use one of: {1}, or read the QuickBooks company again. | The Field Map row names a legacy custom field that QuickBooks does not have. | Use one of the listed names, or read the QuickBooks company again. |
| **Unknown Dependency**: {0} depends on {1}, which no mapper registers, so correct the name. | A mapper names a dependency that does not exist. | Give the message to the developer of the app. |
| **Unknown Entity**: {0} is not a QuickBooks entity that the app syncs, so select another entity. | The Field Map row has an entity that the app does not sync. | Select an entity that the app syncs. |
| **Unknown Field**: {0} has no field {1}, so choose a field that exists on it. | The Field Map row names a field that the document type does not have. | Select a field that exists. |
| **Unknown Fix**: {0} is not a fix of this pattern. | The page sent a fix that the pattern does not have, for example after an update of the app. | Reload the Exceptions page. Then choose the fix again. |
| **Unknown Item**: The item {0} is not on the Taxes step. | The Taxes step changed after a new read of the tax codes. | Reload the page. Then choose again. |
| **Unknown Pattern**: {0} is not a data pattern. | The page named a pattern that the app does not have. | Reload the Exceptions page. |
| **Use a Bill**: QuickBooks keeps quantity adjustments only for US companies, so add a bill from a supplier. | The company is not in the US, and the Fix dialog chose an inventory adjustment. | Select **Bill from a supplier**. |
| **Warehouse Missing**: The company has no warehouse, so set the warehouse in More options of the Map taxes step. | The opening stock needs a warehouse, and the company has none. | Make a warehouse, and set it as the default warehouse in the Map taxes step. |
| **Wrong Company**: {0} {1} is not a ledger of company {2}, so select one of that company. Other form: {0} {1} does not belong to company {2}. | An account, a warehouse, or a template belongs to another company, or is a group. | Select a record of the connection company that is not a group. |
| **Wrong Document**: Select a submitted document of the company {0}. | The linked document is a draft, is cancelled, or belongs to another company. | Select a submitted document of the connection company. |
| **Wrong Document Type**: A QuickBooks {0} links to one of these document types: {1}. Other form: {0} maps to {1}, so select that document type. | The link or the Field Map row uses a document type that does not match the QuickBooks record. | Select one of the document types that the message names. |
| **Wrong Region**: The QuickBooks country gives the region {0}, so select {0} or Generic. | The region module does not match the QuickBooks country. | Select the region that the message names, or Generic. |

## Review summaries

A review item has a one-sentence summary. These are the main summaries. See [the review page](review.md) for each category.

| Message | Cause | Fix |
| :- | :- | :- |
| **Tax Not Mapped**: The QuickBooks tax code {0} has no mapping, so map it in the Map taxes step. | The record uses a tax code with no mapping. | Map the tax code in the Map taxes step. Then use **Try again**. |
| **Tax Not Mapped**: The QuickBooks tax rate {0} has no account in its template, so add a row for it to the template, then try again. | A tax rate of the record has no account in the tax template of its code. | Add a row with the account of the rate to the template. Then use **Try again**. |
| **Tax Not Mapped**: The tax {0} has no QuickBooks tax code, so map it in the Map taxes step. | An ERPNext tax has no QuickBooks tax code. | Map the tax code. Then use **Try again**. |
| **Total Mismatch**: The ERPNext total {0} differs from the QuickBooks total {1}, so post the document by hand. Other form: The QuickBooks total {0} differs from the ERPNext total {1}, so correct one of the two. | The totals of the document differ, for example by a rounding. | Post the document by hand with the QuickBooks total, and link it. For an ERPNext document, correct the document or the QuickBooks record, then use **Try again** or **Ignore with a reason**. |
| **Total Mismatch**: {0} QuickBooks has {1} more on {2} than its report rows. | QuickBooks holds a difference on an account in its own data. | Post the amount with a party or a stock document. Then use **Ignore with a reason**. |
| **Edit Held**: QuickBooks changed this record, so check the change with {0} {1}. | The edit rule holds each edit. | Use **Try again** to apply the edit, or **Ignore with a reason** to keep the document. |
| **Edit Held**: {0} {1} has payments, so apply the QuickBooks change by hand. | The invoice has payments, so the app does not cancel it. | Apply the change by hand. Then use **Ignore with a reason**. |
| **Edit Held**: Other documents link to {0} {1}, so cancel them first, then try again. | ERPNext refuses the cancel, because other documents link to the document. | Cancel the linked documents. Then use **Try again**. |
| **Closed Period**: The date {0} is in a closed ERPNext period, so the document cannot post. | The record is dated in a closed ERPNext period. | Open the period and use **Try again**, or post a correction by hand and ignore the item. |
| **Closed Period**: The document is dated on or before the QuickBooks book close date {0}, so QuickBooks refuses it. Post a correction in an open QuickBooks period. | The ERPNext document is dated in a closed QuickBooks period. | Post a correction in an open QuickBooks period. Then use **Ignore with a reason**. |
| **Missing Mapping**: {0} {1} is not in QuickBooks yet, so the payment waits for it. | The payment refers to a document that is not in QuickBooks. | Send the referenced document first. Then use **Try again**. |
| **Missing Mapping**: {0} {1} is kept out of QuickBooks, so the document cannot go. | The document needs a master that you ignored. | Post the document in QuickBooks by hand. Then use **Ignore with a reason**. |
| **Region Limit**: The app posts a {0} only for a US QuickBooks company, so post this one in ERPNext by hand. | A stock adjustment came from a company outside the US. | Post the stock change by hand. Then link it or ignore the item. |
| **Unsupported Structure**: A bundle line has no matching Product Bundle in ERPNext, so make the Product Bundle, then try again. | The bundle of the line has no Product Bundle. | Make the Product Bundle. Then use **Try again**. |
| **Unsupported Structure**: A line has a negative quantity, which an ERPNext invoice cannot hold, so post the document by hand. | The invoice has a line with a negative quantity. | Post the invoice by hand, and link it. |
| **Unsupported Structure**: A discount line needs discount accounting, so turn it on in Selling Settings and try again. | Discount accounting is off. | Turn on discount accounting in Selling Settings. Then use **Try again**. |
| **Unsupported Structure**: {0} {1} uses {2} in ERPNext and the QuickBooks document uses {3}, so post it by hand. | The party currency differs from the document currency. | Post the document by hand, and link it. |
| **Unsupported Structure**: QuickBooks has a {0} of {1} that no API record carries, so post it in ERPNext by hand. | The QuickBooks ledger has an entry with no API record. | Use **Post as Journal Entry**, or post it by hand and link it. |
| **Unsupported Structure**: QuickBooks merged {0} {1} into {2}, so merge {3} into {4} in ERPNext. | Two QuickBooks records were merged. | Merge the two ERPNext records by hand. Then use **Ignore with a reason**. |
| **Unsupported Structure**: QuickBooks has a customer, supplier, or employee with this name, so change one of the names. | QuickBooks refused the name with error 6240. | Change one of the names. Then use **Try again**. |
| **Unsupported Structure**: Row {0} has a batch or a serial number, which QuickBooks does not keep, so post it in QuickBooks by hand. | The ERPNext document has a batch or a serial number. | Post the document in QuickBooks by hand. Then use **Ignore with a reason**. |
| **Conflict**: {0} {1} changed in QuickBooks and in ERPNext, so keep one of the two versions. | The record changed in both systems, and the rule holds it. | Use **Keep QuickBooks** or **Keep ERPNext**. |

## Sync errors

A failed record shows one sentence on its form and on the Activity page. The QuickBooks API Log keeps the full answer of QuickBooks a few minutes later. A sentence that ends with "the app tries again later" is temporary: the retry job tries the record again up to 5 times, with a longer wait after each try: 5 minutes, 30 minutes, 2 hours, 6 hours, and a day. After the last try, the sentence ends with "click Retry".

| Message | Cause | Fix |
| :- | :- | :- |
| QuickBooks did not answer in time, so the app tries again later. | QuickBooks did not answer within 120 seconds. | No action. After 5 tries, click **Retry**. |
| ERPNext could not reach QuickBooks, so the app tries again later. | The network of the server did not reach QuickBooks Online. | Check the network of the server. After 5 tries, click **Retry**. |
| QuickBooks got too many requests at once, so the app tries again later. | QuickBooks limited the request rate (HTTP 429). | No action. |
| QuickBooks had a problem on its side, so the app tries again later. | QuickBooks answered with a server error (HTTP 500 or higher). | No action. After 5 tries, click **Retry** later. |
| The connection is paused or not connected, so the app sends the document later. | The document was to go while the connection was paused or needed a reconnect. | Resume or reconnect the connection. |
| Another sync job of the connection was running, so the app tries again later. | A poll held the sync lock of the connection. | No action. |
| QuickBooks refused the stored sign-in, so connect to QuickBooks again. | The sign-in of the connection expired or was revoked. | Click **Reconnect to QuickBooks** on the connection, or **Reconnect** on the Activity page. |
| QuickBooks refused the Intuit app keys, so check the Client ID and the Client Secret. | The client ID or the client secret is wrong for the environment. | Correct the keys in the Connect step. |
| The record changed in QuickBooks while the app wrote it, so try again. | Someone changed the record in QuickBooks during the write (error 5010). | Click **Retry**. |
| The record is no longer in QuickBooks, so check if someone deleted it there. | QuickBooks has no record with this ID (error 610). | Check the record in QuickBooks Online. |
| The document refers to an account, item, tax code, or party that QuickBooks does not have, so check the mappings and try again. | QuickBooks error 2500. | Check that the referenced records are in QuickBooks. Then click **Retry**. |
| QuickBooks needs a value that the document does not have, so complete it and try again. | QuickBooks error 2020. | Complete the document. Then click **Retry**. |
| QuickBooks has another document with this number, so change the number and try again. | QuickBooks error 6140. | Change the document number. Then click **Retry**. |
| The QuickBooks subscription of the company is not active, so renew it in QuickBooks. | QuickBooks error 6190. | Renew the subscription in QuickBooks Online. |
| QuickBooks refused the document: {0} | QuickBooks error 6000. {0} is the reason that QuickBooks gives. | Do what the reason says. Then click **Retry**. |
| QuickBooks refused the data ({0}), so correct it and try again. | Another refusal. {0} is the short name of the QuickBooks error. | Read the request in the QuickBooks API Log. Correct the document, then click **Retry**. |
| A fault in the app stopped this record, so check the Error Log. | An error in the code of the app. | Give the Error Log entry to the developer of the app. |
| The app could not prepare the document for QuickBooks, so it tries again later. | An error in the code of the app stopped the save hook. | No action. If it stays, give the Error Log entry to the developer of the app. |

## Status messages

These messages show on the connection form, on the Activity page, or in the Connect step.

| Message | Cause | Fix |
| :- | :- | :- |
| **Connection Test Failed**: QuickBooks refused the keys, so check the client ID and secret. | The client ID or the client secret is wrong for the environment. | Correct the keys. |
| **Connection Test Failed**: QuickBooks refused the stored sign-in, so connect to QuickBooks again. | The refresh token is expired or revoked. | Click **Connect to QuickBooks**. |
| The connection has no token yet, so use Connect to QuickBooks first. | The test ran before the consent. | Click **Connect to QuickBooks**. |
| **No Poll**: The connection is not in a sync mode. | **Sync Now** ran in the mode Migrate. | Set a sync mode on the connection form. |
| **No Poll**: The connection is paused. | **Sync Now** ran on a paused connection. | Click **QuickBooks** > **Resume**. |
| The monthly call budget is used up, so polling stops until next month or a larger budget. | The metered calls of this month reached the Monthly Call Budget. | Wait for the next month, or set a larger **Monthly Call Budget** on the tab **Sync Rules**. |
| 90% of the monthly call budget is used, so the poll interval doubles. | The metered calls reached 90% of the budget. | Set a larger budget, or accept the slower poll. |
| The last poll is more than 30 days old, so the poll read the changes with queries. | The change feed keeps 30 days only. | No action. Check the result in the Activity page. |
| The last poll stopped: {0} | The last poll failed with this error. | Fix the cause. Then click **Sync Now**. |
| **Revoke Not Confirmed**: Intuit did not confirm the revoke, so remove the app under Apps in QuickBooks if it is still listed. | The disconnect removed the tokens, but Intuit did not confirm the revoke. | Remove the app in QuickBooks Online under Apps. |
| Two-way sync was off when the document was to go to QuickBooks. | The mode changed from Two-way Sync before the document went. | No action. Move back to Two-way Sync only for documents made after that time. |
| The document was made before two-way sync was enabled. | Only documents made after **Two-way Sync Enabled On** go to QuickBooks. | Post the document in QuickBooks by hand if you need it there. |
