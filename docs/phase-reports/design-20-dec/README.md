# Build of the design of 20 Dec 2026: report

The app now has the screens of the canvas "QuickBooks data patterns" (artifact GNEgmcftEKaRrP4Z7D7A7z), built from the approved parts on `/desk/quickbooks-components`.

- **Status:** built and tested on local sites. Nothing is committed or pushed. Nothing was written to QuickBooks. No client site was touched.
- **Screenshots:** 84 screenshots, each 1481 px or wider. The canvas screens are next to the build screens in each section.
- **Parts of this report:**

| Part | Report | Screenshots |
|---|---|---|
| Accounts step: Review Your Chart of Accounts (OI-19) | [accounts.md](accounts.md) | 18, in `screens/accounts/` |
| Taxes step: Match Your Taxes (OI-17, OI-18 without TaxJar) | [taxes.md](taxes.md) | 15 + 3 canvas, in `screens/taxes/` |
| Exceptions page: Manual Review, Auto-Resolved, All (and OI-15 links) | [exceptions.md](exceptions.md) | 22 + 4 canvas, in `screens/exceptions/` |
| Check Your Data and the Move Data screen | [move.md](move.md) | 20 + 2 canvas, in `screens/move/` |
| Resolve cards: hierarchy and folding (21 Dec) | [card-folding.md](card-folding.md) | 7, in `screens/cards/` |
| Taxes step: group boxes (21 Dec) | [group-preview.md](group-preview.md) | 3, in `screens/groups/` |
| Tabs for views of one list (21 Dec) | [tabs.md](tabs.md) | 3, in `screens/tabs/` |
| The parts, one page | `/desk/quickbooks-components` | — |

## The flow, screen by screen

### 1. Accounts: Review Your Chart of Accounts
Pending to Review, with one resolve card for each finding, and Preview next to the title:

![Pending to Review](screens/accounts/02-pending-top.jpg)

Other option open, then a card that is done, with Change:

![Other option](screens/accounts/03-other-option-open.jpg)
![Done with Change](screens/accounts/04-done-with-change.jpg)

Proposed Structure: the tree, the group picker, the drag, and the rule cards:

![Tree](screens/accounts/10-structure-tree.jpg)
![Drag](screens/accounts/13-drag-in-progress.jpg)
![Rules](screens/accounts/15-rules-open.jpg)

All states: [accounts.md](accounts.md).

### 2. Taxes: Match Your Taxes
Pending to Review with Repeated Names, Agency Accounts and Older Tax Accounts, and Fetch Updates next to the title:

![Pending](screens/taxes/01-pending-top.jpg)
![Agency accounts](screens/taxes/02-pending-agency-accounts.jpg)

Successfully Imported, with the codes by state and the template picker:

![Imported](screens/taxes/11-imported-tab.jpg)
![State open](screens/taxes/12-state-group-open.jpg)

All states: [taxes.md](taxes.md).

### 3. Move Your Data to ERPNext: Check Your Data
![Check Your Data](screens/move/01-check-top.jpg)
![All done](screens/move/09-check-all-done-top.jpg)

### 4. The Move Data done screen
![Books differ](screens/move/12-done-books-differ.jpg)
![Show the checks](screens/move/13-done-show-the-checks.jpg)
![Sync on](screens/move/19-done-sync-on.jpg)

All states: [move.md](move.md).

### 5. Exceptions
Manual Review with Data Patterns and Individual Records:

![Manual Review](screens/exceptions/01-manual-review.jpg)
![Individual Records](screens/exceptions/02-individual-records.jpg)

A pattern, and the Resolve guide:

![Pattern](screens/exceptions/22-pattern-suggestion-awaiting.jpg)
![Guide](screens/exceptions/12-guide-step-1.jpg)
![Guide done](screens/exceptions/15-guide-done.jpg)

Auto-Resolved, with a suggestion that waits and one that is approved:

![Auto-Resolved](screens/exceptions/19-auto-resolved-awaiting-approved.jpg)

All states: [exceptions.md](exceptions.md).

## Main changes in behaviour

1. **A new step, Accounts,** comes after "After the Move". ERPNext reads the QuickBooks accounts, read only, and the user reviews them before any account is made. The account import follows the applied structure. When the accounts already exist, Apply Structure moves them in one job.
2. **Tax accounts:** ERPNext no longer makes an account for one tax rate without the user's choice. It finds the agency account from the QuickBooks ledger, or asks.
3. **Repeated tax code names** get their rate (or code ID) in the template name, not "(QuickBooks)".
4. **Auto-Resolved works as "approve once, then automatic"** (owner decision of 20 Dec 2026). A new doctype, QuickBooks Pattern Rule, keeps the fix of each pattern.
5. **Start Sync is a button.** Before, the setup ended by itself when the books matched. Now it waits for Start Sync, as on the canvas. With no sync chosen, it still ends by itself.
6. **All step names are in Title Case.**
7. **Check Your Data shows the Exceptions patterns,** through the hook `qbo_check_rows`. Its arrow opens the pattern on the Exceptions page. I joined these two parts after the builders finished.

## Differences from the canvas (all parts)

- **Product marks:** the build uses the real QuickBooks and ERPNext logos, as the rest of the app does. The canvas has gray placeholders.
- **Step titles:** the app's step title style (24 px, bold). The canvas title is 22 px.
- **Before the move there are no entries,** so the Accounts checks and the tree use the QuickBooks balance in place of entry counts.
- **"Move the Entries"** (same number twice) runs after the accounts hold entries, with a Journal Entry.
- **Patterns:** 11 patterns are built. 7 canvas patterns are not built, because the app has no data that shows them yet (they need the account treatments of step 5.10, or a cause that the sync does not write). The list is in [exceptions.md](exceptions.md).
- **The guide** has the same three steps for every record. The automatic cancel and amend of the canvas guide are not built.
- **"Close to New Documents"** freezes the older tax accounts, so the text on the card changed (see the questions).
- Each part lists its smaller differences in its own report.

## Skipped on purpose

- **"Accounts Named After a Party":** it reads account names, which the app must not do.
- **"Tax Accounts Made for One Rate" in the Accounts step:** the Taxes step handles it.
- **OI-16 (naming), and the TaxJar parts of OI-18 and OI-20:** they wait for your decisions.

## Tests

**Full app suite on `quickbooks.localhost`, second run:** 828 tests, 1 failure, 1 skipped. The failure was a test that checked the old phone padding (18 px). I updated it to 16 px, and it passes. So all tests pass now.

The first run had 8 failures. I fixed the cause of each one:

| Test | Cause | Fix |
|---|---|---|
| `test_phase13_sidebar.test_p13_s05`, `test_phase10_docs.test_p10_s05` | The docs used the old step names and did not list the new error titles. | `setup-wizard.md` and `getting-started.md` have the Title Case names, a new Accounts section and the new Taxes screen. `messages.md` lists the 10 new error titles. |
| `test_video_findings.test_finding_5`, `test_review_page.test_a_reader_sees_the_rows_and_no_action` | The tests looked for texts that moved in the new Exceptions page. | The tests use the new texts and files. |
| `test_message_rules.test_every_mapper_summary_ends_with_a_fix` | Two messages did not give the cause, then the fix: a new one in the tax mapper, and an older one in `payments.py`. | Both messages are rewritten. |
| `test_sync_jobs` (first poll), `test_sync.test_p6_s01` | The tests used the fixed date 21 Nov 2026, which became older than 30 days. | The tests use yesterday's date, so they pass on any day. |
| `test_setup_ux_rules.test_the_page_uses_the_type_scale_and_the_4px_grid` | 66 spaces from the canvas were not on the 4 px grid. | The spaces are on the frappe-ui grid (owner decision, 21 Dec 2026). The test also checks `_design_parts.scss`. Preview: [grid-preview.md](grid-preview.md). |

**New tests, all pass:**
- `test_chart_review`: 11
- `test_tax_step_review`: 17
- `test_review_design_patterns`: 19
- `test_move_design_check`: 14
- `test_patterns_check`: 3

The `test_patterns_check` tests cover the join of the Exceptions patterns and Check Your Data, which I made after the builders finished.

## Open questions for you

**All parts**
1. ~~Spacing~~ **Decided (21 Dec 2026):** round the spaces to the frappe-ui grid. Done.

**Accounts**
2. "Leave Them Out" for a deleted account with a balance of 0: if an old transaction uses it, should the account come in turned off, in place of an exception?
3. "Move the Entries" for a receivable or payable account: leave it to the user (now), or make one Journal Entry row for each party?

**Taxes**
4. "Close to New Documents": keep the freeze (a later QuickBooks document on such an account stops in Exceptions), or only keep the accounts out of the template list?
5. Agency Accounts, when documents already posted to a separate rate account: should the step also offer the Journal Entry that moves those amounts?

**Exceptions**
6. Should the app pause the sync by itself when a new pattern appears, so that Continue Sync has a use?
7. Which other patterns should have a suggestion that runs after one approval? Today only "Turn On Discount Accounting" has one.
8. Should "Keep Them Here" count as a fix (the pattern moves to Auto-Resolved), or should the pattern stay on Manual Review?
9. Build the automatic cancel and amend of the canvas guides in a later step?

**Check and Move**
10. Start Sync as a button: keep it, or end the setup by itself again when both steps are done?
11. Should open review items block Start Sync? The canvas says yes. Before, only the books check did.

## Local data made for the screenshots

These records are on `quickbooks.localhost` only. Tell me if they should go.
- `QBC-0533` "Harbor Supply (Demo)", company "Harbor Supply Demo": generic US tax data for the Taxes step.
- `QBC-0534` "Chart Review Demo", company "Chart Review Demo": for the Accounts step.

## Changed files

Each part lists its files. The shared changes:
- `setup/step_list.py`: the Accounts step, and Title Case names.
- `setup/wizard.py`, `page/quickbooks_setup/quickbooks_setup.py`, `page/quickbooks_setup/quickbooks_setup.css`, `hooks.py`: a block from each part.
- `public/js/components/*`, `public/scss/_design_parts.scss`: the approved parts, with small additions from the builders.
- `engine/patterns_check.py` (new) and the `qbo_check_rows` hook: the patterns in Check Your Data.
- `tests/test_phase11_setup.py`: "Before You Start".
