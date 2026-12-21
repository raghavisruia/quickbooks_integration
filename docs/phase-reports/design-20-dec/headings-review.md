# Headings review

Every heading that the Accounts step, the Taxes step, Check Your Data and the Exceptions page can show. Each heading has an ID, so you can ask for a change by ID (for example "A3: rename to …").

- **On screen** means the screenshot shows it. **Data** means the heading shows only when the data has the case; the text is from the code.
- **ⓘ** is the text of the information icon next to the heading.
- For a card: **Suggested** is the action with Accept; **Other** is the action under "Other option".

---

## 1. Accounts step: Review Your Chart of Accounts

![](screens/headings/a1-accounts-top.jpg)
![](screens/headings/a2-accounts-middle.jpg)
![](screens/headings/a3-accounts-end.jpg)

| ID | Heading | ⓘ | Suggested | Other | Shown |
|---|---|---|---|---|---|
| A0 | Review Your Chart of Accounts (page title) | — | — | — | On screen |
| A1 | Deleted in QuickBooks, Not Used | QuickBooks keeps a deleted account as inactive, because older transactions can point to it. These have no balance. | Leave Them Out | Keep Them Turned Off | On screen |
| A2 | Same Number Twice | Two accounts carry the same account number. ERPNext needs each number once. | Move the Entries | Give the Other Account a New Number | On screen |
| A3 | Accounts with No Number | Most QuickBooks accounts of this company have a number. These do not, so they sort apart from their group. | Give These Numbers | Keep without Numbers | On screen |
| A4 | Company Default Accounts | ERPNext uses the default receivable and payable accounts of the company for each new document that names no account. The rule: the account with the largest balance. | Use the Main Account as the Default | Keep the First Account | On screen |
| A5 | Unused Standard Accounts | ERPNext made these accounts from its standard chart when it made the company. Nothing posts to them. | Turn Them Off | Keep Them | Data |
| A6 | Other Checks (closed by default) | Checks that found nothing to fix. | — | — | On screen |

Lines inside A6 (one for each check that found nothing):
- No deleted account without a balance.
- Each account number is used once.
- The accounts have numbers, or the company uses none.
- The default receivable and payable accounts are the main ones.
- Each standard account is in use, or the chart is your own.

Captions in every card: "In QuickBooks", "In ERPNext". A5 uses "Made with the Company" on the left.

### Proposed Structure (after Preview)

![](screens/headings/a4-proposed-structure.jpg)
![](screens/headings/a5-rules.jpg)

| ID | Heading | ⓘ | Shown |
|---|---|---|---|
| A7 | Proposed Structure | — | On screen |
| A8 | How ERPNext Places Each Account | (section) | On screen |
| A9 | Rule card titles: Assets, Liabilities, Equity, Income, Expenses | — | On screen |
| A10 | Group rows: the names of the company chart (for example "Application of Funds (Assets)", "Current Assets") | — | On screen |

---

## 2. Taxes step: Review Tax Templates (was "Match Your Taxes")

![](screens/headings/t1-taxes-top.jpg)
![](screens/headings/t2-taxes-agency-older.jpg)

| ID | Heading | ⓘ | Suggested | Other | Shown |
|---|---|---|---|---|---|
| T0 | Review Tax Templates (page title; renamed 21 Dec 2026, was "Match Your Taxes") | — | — | — | On screen |
| T1 | Tabs: Pending to Review, Successfully Imported | — | — | — | On screen |
| T2 | Repeated Names | Two QuickBooks codes share a name. Give their templates names that tell them apart. | — | — | On screen |
| T3 | Card title: the code name (for example "DC") | Different rates: "QuickBooks has {n} codes named “{name}” with different rates, so the suggested names add the rate." Same rate: "… with the same total rate, so the suggested names add the QuickBooks code ID." | Rename Both | Keep the Current Names | On screen |
| T4 | Agency Accounts | QuickBooks posts all rates of a tax agency to one payable account. When ERPNext cannot match the agency to that account by name, the ledger differs from QuickBooks. | — | — | On screen |
| T5 | Card title: the agency name (for example "Comptroller of Maryland") | Found: "QuickBooks posts this agency to “{account}”. ERPNext posts it to another account, because the agency name and the account name differ." Not found: "ERPNext found no payable account for this agency. Pick the account that QuickBooks posts it to." | Use the QuickBooks Account (or Choose the Payable Account) | Keep Separate Account | On screen |
| T6 | Older Tax Accounts | Tax payable accounts from before QuickBooks Automated Sales Tax. No tax code posts to them now, but older documents can. | Keep as They Are | Close to New Documents | On screen |
| T7 | Codes With No Template | Pick a template for each code, or open its agency above. | — | — | Data |
| T8 | Other Checks (closed by default) | Checks that found nothing to fix. | — | — | On screen |
| T9 | Opening Balance Account (setting row) | — | — | — | On screen |
| T10 | More options | — | — | — | On screen |

Lines inside T8:
- Each tax code has an ERPNext template.
- Each code that has purchase rates has a purchase template.
- Each tax code has a name of its own.
- Each tax posts to the payable account of its agency, as in QuickBooks.

### Successfully Imported

![](screens/headings/t3-taxes-imported.jpg)

| ID | Heading | Shown |
|---|---|---|
| T11 | The line on top: "Each QuickBooks tax code becomes one ERPNext tax template. Each part of its rate becomes one tax row in that template." | On screen |
| T12 | Legend: State, County, City, District | On screen |
| T13 | State rows: the state name (for example "District Of Columbia"), with "Ready" or "{n} to review" on the right | On screen |
| T14 | Card title: the code name, with its total rate | On screen |

---

## 3. Move Data: Check Your Data

See [move.md](move.md) for the screenshots (`screens/move/01-check-top.jpg`).

| ID | Group heading | ⓘ |
|---|---|---|
| C1 | Accounts and Lines | Lines that ERPNext cannot hold as they are, because of their account, sign or amount. |
| C2 | Prices and Discounts | Prices and discounts that need a setting or a rule in ERPNext. |
| C3 | Invoices and Payments | How payments and write-offs apply to invoices. |
| C4 | Customers and Suppliers | Data of customers and suppliers that QuickBooks hides or that ERPNext refuses. |
| C5 | Items and Stock | Stock that ERPNext cannot post as it is. |
| C6 | Attachments and Templates | Files and schedules that come with the records. |

Row titles (Data): Supplier Tax IDs Hidden by QuickBooks · Names Used Twice · Stock Goes Below Zero · Stock Check Did Not Run · and each data pattern of the Exceptions page (E5 to E15).

---

## 4. Exceptions

![](screens/headings/e1-exceptions-list.jpg)

| ID | Heading | ⓘ | Shown |
|---|---|---|---|
| E0 | Exceptions (page title) | — | On screen |
| E1 | Summary cards: Manual Review, Auto-Resolved | — | On screen |
| E2 | Tabs: Manual Review, Auto-Resolved, All | — | On screen |
| E3 | Data Patterns (section) | Records that share one cause. One choice fixes all of them. | On screen |
| E4 | Individual Records (section) | Records that stop for a cause of their own. Resolve each one. | On screen |

### Pattern group strips (inside Data Patterns)

| ID | Group | ⓘ | Shown |
|---|---|---|---|
| G1 | Accounts and Lines | Lines that ERPNext cannot hold as they are, because of their account, sign or amount. | On screen |
| G2 | Prices and Discounts | Prices and discounts that need a setting or a rule in ERPNext. | Data |
| G3 | Invoices and Payments | How payments and deposits apply to invoices. | Data |
| G4 | Attachments and Templates | Schedules and plans that come with the records. | Data |

### Patterns (rows under the strips; the arrow opens the pattern screen)

| ID | Group | Pattern | Question on the pattern screen | Choices | Shown |
|---|---|---|---|---|---|
| E5 | G1 | Documents with No Lines | What to Do with These Documents | Skip Them · Keep Them Here | Data |
| E6 | G1 | Lines the App Does Not Post | What to Do with These Documents | Keep Them Here · Skip Them | Data |
| E7 | G1 | Lines with a Negative Quantity | What to Do with These Invoices | Keep Them Here · Skip Them | On screen |
| E8 | G1 | Stock Lines with No Quantity | What to Do with These Documents | Try Them Again · Keep Them Here | Data |
| E9 | G1 | Bundles Not in ERPNext | What to Do with These Documents | Try Them Again · Keep Them Here | Data |
| E10 | G2 | Discount Lines Need Discount Accounting | How to Post the Discount Lines | Turn On Discount Accounting (suggested) · Keep Them Here | Data |
| E11 | G2 | Shipping Lines with No Item | What to Do with These Documents | Keep Them Here · Skip Them | Data |
| E12 | G3 | Invoices with a Deposit | What to Do with These Invoices | Keep Them Here · Skip Them | Data |
| E13 | G3 | Payments That Wait for Another Record | What to Do with These Payments | Try Them Again · Keep Them Here | Data |
| E14 | G4 | Recurring Templates | What to Do with These Templates | Skip Them · Keep Them Here | Data |
| E15 | G4 | Budgets | What to Do with These Budgets | Skip Them · Keep Them Here | Data |

### Category strips (inside Individual Records)

| ID | Strip | ⓘ | Shown |
|---|---|---|---|
| R1 | Tax Code Not Mapped | These documents use a tax that has no match in the other system. Map it once, and each document that uses it can sync. | On screen |
| R2 | Account Not Mapped | An account of these records has no match in ERPNext. Map it, then try again. | Data |
| R3 | Changed After Posting | These documents changed in QuickBooks after posting, and they have payments in ERPNext, so the change cannot apply by itself. Update them in ERPNext, then try again. | On screen |
| R4 | Changed on Both Sides | The record changed in both systems. Keep one of the two versions. | Data |
| R5 | Totals Differ | The total in ERPNext differs from the total in QuickBooks. Check the lines and the taxes, then try again. | Data |
| R6 | Closed Period | These records fall in a closed accounting period. Open the period, or post them as a journal entry. | Data |
| R7 | Cannot Copy as Is | ERPNext cannot hold these records as they are in QuickBooks. Edit them in QuickBooks, or skip them. | Data |
| R8 | Not Supported in This Country | ERPNext does not support these records for the country of this company. Skip them, or post them as a journal entry. | Data |

### Pattern screen

![](screens/headings/e2-pattern-screen.jpg)

| ID | Heading | Shown |
|---|---|---|
| E16 | The pattern title (for example "Lines with a Negative Quantity") | On screen |
| E17 | How ERPNext Found It | On screen |
| E18 | The question (for example "What to Do with These Invoices") | On screen |
| E19 | Before and After · {record} | On screen |
| E20 | In QuickBooks · {record} | On screen |
| E21 | In ERPNext | On screen |

### Resolve guide

![](screens/headings/e3-guide.jpg)

| ID | Heading | Shown |
|---|---|---|
| E22 | Resolve {type} {record} (page title) | On screen |
| E23 | Step 1: See the Cause | On screen |
| E24 | Step 2: Choose the Fix | On screen |
| E25 | Step 3: Run the Fix | On screen |
