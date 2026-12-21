# Exceptions page: build of the design of 20 Dec 2026

The Exceptions page (route `quickbooks-review`) now shows the records that stop the sync as data patterns and individual records, with one fix for each pattern and a guide for each record.

Site of the screenshots: `quickbooks.localhost:8012`, connection QBC-0007 (Nova Inc, a sandbox company). Each screenshot is 1512 px wide. Screens marked "shaped" use page data that was changed in the browser only, to show a state that this site does not have; nothing was saved and no action ran.

## The design on the canvas

| Screen | Canvas |
|---|---|
| Manual Review | ![](screens/exceptions/canvas-01-manual-review.jpg) |
| Pattern screen | ![](screens/exceptions/canvas-02-pattern.jpg) |
| Individual Records | ![](screens/exceptions/canvas-03-individual-records.jpg) |
| Guide | ![](screens/exceptions/canvas-04-guide.jpg) |

## The build

### List

| State | Screenshot |
|---|---|
| Manual Review: summary, tabs, Data Patterns, Individual Records (real data) | ![](screens/exceptions/01-manual-review.jpg) |
| Individual Records: a strip for each category, record rows | ![](screens/exceptions/02-individual-records.jpg) |
| Hover on the direction mark: "Update in ERPNext" | ![](screens/exceptions/03-direction-tooltip.jpg) |
| Hover on an ERPNext link: "Open in ERPNext" | ![](screens/exceptions/04-erpnext-link-tooltip.jpg) |
| Hover on a QuickBooks link: the sign-in hint of OI-15 (shaped) | ![](screens/exceptions/21-quickbooks-link-tooltip.jpg) |
| The ⋯ menu of a row | ![](screens/exceptions/05-row-menu.jpg) |
| Both sections folded | ![](screens/exceptions/06-sections-folded.jpg) |
| Hover on the ⓘ of a pattern: how ERPNext found it | ![](screens/exceptions/08-pattern-rule-tooltip.jpg) |
| Auto-Resolved, empty | ![](screens/exceptions/07-auto-resolved-empty.jpg) |
| Sync paused, patterns wait: Continue Sync is off with the reason (shaped) | ![](screens/exceptions/18-manual-review-paused-shaped.jpg) |
| Auto-Resolved: one suggestion awaits approval, one fix is approved (shaped) | ![](screens/exceptions/19-auto-resolved-awaiting-approved.jpg) |
| All: every pattern and record (shaped) | ![](screens/exceptions/20-all-tab.jpg) |

### Pattern screen

| State | Screenshot |
|---|---|
| Keep Them Here chosen: "Keep 1 Here" | ![](screens/exceptions/10-pattern-keep.jpg) |
| Skip Them chosen: "Skip 1 Record" | ![](screens/exceptions/11-pattern-skip.jpg) |
| A suggestion that waits: the fix is chosen, "Approve and Retry 42", the warning about the setting (shaped) | ![](screens/exceptions/22-pattern-suggestion-awaiting.jpg) |
| After the approval: the list on Auto-Resolved and the message of the job (shaped) | ![](screens/exceptions/24-auto-resolved-after-approval.jpg) |
| An approved fix: the button says "Saved"; another choice changes the fix (shaped) | ![](screens/exceptions/25-pattern-approved-saved.jpg) |

### Guide (Resolve)

| State | Screenshot |
|---|---|
| Step 1, See the Cause (a change after posting, with its four steps) | ![](screens/exceptions/12-guide-step-1.jpg) |
| Step 2, Choose the Fix (a tax code not mapped: the Taxes step first) | ![](screens/exceptions/16-guide-tax-choices.jpg) |
| Step 3, Run the Fix: Try Again | ![](screens/exceptions/14-guide-step-3.jpg) |
| Step 3, Run the Fix: Skip, with the reason | ![](screens/exceptions/17-guide-skip-reason.jpg) |
| Done: the tick, the fix, what happened, Back to Exceptions (the answer of the action was shaped) | ![](screens/exceptions/15-guide-done.jpg) |

## Interactions

- **Tabs:** Manual Review shows the patterns that wait for a choice and the individual records. Auto-Resolved shows the patterns with a fix: "Suggestion awaiting approval" or "Approved". All shows everything.
- **Sections:** "Data Patterns" and "Individual Records" fold and open. The page keeps the state while it reads again.
- **Pattern row:** the title with an ⓘ (how ERPNext found it), one line, the records and their types, the amount and the accounts. On Auto-Resolved, the fix and its state take the place of the amount. The arrow opens the pattern screen.
- **Pattern screen:** the choice list, the samples ("Sample 1 of 2" with the arrows), the record in QuickBooks, the result in ERPNext for the chosen fix, and one solid button. Its words follow the choice: "Keep 1 Here", "Skip 1 Record", "Approve and Retry 42", "Save Rule and Retry 3", "Saved".
- **Approve once, then automatic:** the approval saves a QuickBooks Pattern Rule. The fix runs on the waiting records as one job. Each later record of the pattern gets the fix as soon as the sync sends it to review. Only a new item runs the fix, so a record that fails again cannot run it in a loop.
- **Record row:** the direction mark (tooltip "Update in ERPNext" or "Update in QuickBooks"), the type, the record link with the mark of the system where it opens, the amount, the reason, Resolve, and ⋯ with every action that the server accepts for the row.
- **Guide:** three numbered steps. The fixes are the actions of the row, and, for a tax code that is not mapped, the Taxes step of the setup. Skip asks for a reason, and Link asks for the document. A record that goes through ends the guide with "Done". A record that stays in review keeps the step open, with the reason in an amber alert.
- **Continue Sync:** shows only when the connection is paused. It is off with its reason while a pattern or a record waits on Manual Review.
- **Reader:** a user who can only read the connection sees no Resolve, no ⋯ menu, and a disabled choice on the pattern screen.

## Patterns that ERPNext finds

Each pattern is found from the shape of the review item only: its category and the cause the sync wrote, or the scope of the import. No pattern reads a name of a customer, a supplier or an account.

| Group | Pattern | Fixes | Suggestion |
|---|---|---|---|
| Accounts and Lines | Documents with No Lines | Skip Them, Keep Them Here | — |
| Accounts and Lines | Lines with a Negative Quantity | Keep Them Here, Skip Them | — |
| Accounts and Lines | Lines the App Does Not Post | Keep Them Here, Skip Them | — |
| Accounts and Lines | Stock Lines with No Quantity | Try Them Again, Keep Them Here | — |
| Accounts and Lines | Bundles Not in ERPNext | Try Them Again, Keep Them Here | — |
| Prices and Discounts | Discount Lines Need Discount Accounting | Turn On Discount Accounting, Keep Them Here | Turn On Discount Accounting |
| Prices and Discounts | Shipping Lines with No Item | Keep Them Here, Skip Them | — |
| Invoices and Payments | Invoices with a Deposit | Keep Them Here, Skip Them | — |
| Invoices and Payments | Payments That Wait for Another Record | Try Them Again, Keep Them Here | — |
| Attachments and Templates | Recurring Templates | Skip Them, Keep Them Here | — |
| Attachments and Templates | Budgets | Skip Them, Keep Them Here | — |

**Patterns of the canvas that are not built,** because the app has no data that shows them yet:
- Accounts with No Treatment, Charge Lines on Tax Accounts, Negative Lines on Income or Expense Accounts, Plus and Minus Lines on One Account, Zero Lines: they need the account treatments of step 5.10. Until then, these records stop with other causes.
- Write-Off Added After Payment: the sync does not compare the edit date with the payment date yet.
- Rates with Many Decimals: no review item has this cause.
- Supplier Tax IDs, Contact Data: these are setup checks, not review items.
- Attachments: no review item has this cause.

## Changed files

New:
- `engine/patterns.py`: the patterns, their fixes, and the detector.
- `engine/pattern_rules.py`: the rules, the approval, the fix job, and the fix of a later record.
- `engine/patterns_view.py`: the data of the page and of the pattern screen, and Continue Sync.
- `quickbooks_integration/doctype/quickbooks_pattern_rule/`: the doctype QuickBooks Pattern Rule (read-only, made only by the app).
- `page/quickbooks_review/quickbooks_review_pattern.js`: the pattern screen.
- `page/quickbooks_review/quickbooks_review_guide.js`: the guide.
- `tests/test_review_design_patterns.py`: 19 tests.

Changed:
- `page/quickbooks_review/quickbooks_review.js`, `quickbooks_review_dialogs.js`, `quickbooks_review.css`: the new page.
- `page/quickbooks_review/quickbooks_review.py`: new methods `get_exceptions`, `get_pattern`, `save_pattern`, `continue_sync`. The old `get_review`, `review_action` and `review_bulk` stay.
- `engine/review.py`: a new review item runs the approved fix of its pattern.
- `quickbooks_review_item/quickbooks_review_item_list.js`: the category words in Title Case, the same as the page.
- `public/js/components/record_rows.js`: a row with no Resolve action (a reader) shows no Resolve button.
- `hooks.py`: `page_js` loads `setup_components.js` (the choice list) on the Exceptions page.
- `tests/test_review_page.py`, `tests/test_video_findings.py`: the source checks follow the new page.

## Tests

Site `quickbooks-taxjar.localhost`:
- `test_review_design_patterns`: 19 tests, all pass.
- `test_video_findings`: 5 tests, all pass.
- `test_review_page`: the 13 source tests pass. The class `TestReviewPage` does not start on this site: its setup fails with "Date 10-31-2026 is not in any active Fiscal Year for QMS History Co". The same error stops `test_monitor`, which this build did not change, so the cause is the fiscal years of this test site. Run these classes on the usual test site.

## Differences from the canvas, and why

- **Product marks:** the canvas has gray placeholder marks; the page uses the QuickBooks and ERPNext logos, the same as the rest of the app.
- **Patterns:** the page shows only the patterns the data can show (see above). The canvas sample counts and amounts are sample data.
- **Guide:** the canvas has a guide of its own for each sample record (for example "Cancel the Payment", "Amend the Invoice"). The build has one guide for every record: See the Cause, Choose the Fix, Run the Fix. Its fixes are the actions the app can run now. For a change after posting, step 1 lists the four steps by hand, as the old "How to fix" dialog did. Steps that ERPNext would run by itself (cancel and amend) are not built.
- **Before and after:** the canvas has a timeline and tables made for each pattern. The build shows the record's amounts on its accounts, and the result of the fix in words or as a settings table.
- **Custom fields note:** the old page showed "N custom fields are not synced" with "Map Fields". The canvas has no such note. The build keeps it (D38), as a dismissible alert under the summary.
- **Continue Sync:** the canvas always shows the button. The build shows it only when the connection is paused, because a running sync has nothing to continue.
- **Choice list:** the radio card part of the setup (`qbs_radio_cards`, approved 4 Dec 2026), styled as the rows of the canvas.

## Open questions for the owner

1. Should the app pause the sync by itself when a new pattern appears, so that Continue Sync has a use? Today a pattern does not pause the sync.
2. Which other patterns should have a suggestion that runs after one approval? Today only "Turn On Discount Accounting" has one, because it is the only fix that needs no input and changes only an ERPNext setting.
3. Should "Keep Them Here" count as a fix (the pattern moves to Auto-Resolved, and its records stay), or should the pattern stay on Manual Review?
4. The canvas guides automate steps such as cancel and amend for a change after posting. Build them in a later step?
