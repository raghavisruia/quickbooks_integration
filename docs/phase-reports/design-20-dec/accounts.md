# Accounts step: Review Your Chart of Accounts (OI-19)

The purpose: before any account comes in, ERPNext places each QuickBooks account in the ERPNext chart by its QuickBooks type and detail type, shows what needs a choice, and lets the user move accounts. Then the accounts come in with that structure.

Canvas screens: "Setup flow: all steps" › Accounts (artifact GNEgmcftEKaRrP4Z7D7A7z, file `Accounts.dc.html`).

## What works

- The step "Accounts" is between Company and Migration on the step bar (caption "Accounts", title "Review Your Chart of Accounts").
- ERPNext reads the QuickBooks accounts once, read only (one batch request), and keeps a copy on the connection. Each later action works from that copy. Nothing goes to QuickBooks.
- **Pending to Review** (no tabs): one resolve card for each finding, then "Other Checks" for the checks that found nothing.
- **Preview** next to the title opens the structure at any time. **Back to Review** returns.
- The footer: **Review Structure**, then **Apply Structure**. Both wait while an item is pending; the reason shows beside the button, and a press shows it in a toast.
- **Proposed Structure**: search, the tree with the drag handle (drag or click it to pick a group), **Add Group**, and the rule cards in "How ERPNext Places Each Account", below the tree.
- **Apply Structure** stores the plan and opens the Migration step. When the accounts come in (Taxes step, `load_and_map`), the account mapper follows the plan. When ERPNext already holds the accounts (a run again, or after the move), a background job moves them.

## The checks (data shape only, no account name)

| Check | Detector | Suggested | Other option |
|---|---|---|---|
| Deleted in QuickBooks, Not Used | Active is false and the balance is 0 | Leave Them Out (the account is not made) | Keep Them Turned Off |
| Same Number Twice | Two or more accounts with one AcctNum; the main one is active with the largest balance | Move the Entries (a Journal Entry moves the entries of the second account to the main one, then the second one is turned off) | Give the Other Account a New Number (number field) |
| Accounts with No Number | Half or more of the accounts have a number, and some do not | Give These Numbers (the next free number of the group, in a field on each row) | Keep without Numbers |
| Company Default Accounts | Two or more A/R or A/P accounts, and the first one (the one ERPNext takes today) does not hold the largest balance | Use the Main Account as the Default | Keep the First Account |
| Unused Standard Accounts | A new company only: ledger accounts that ERPNext made, with no entry, no company default, not a needed type (Round Off, Stock Adjustment, ...), and no QuickBooks account of that name | Turn Them Off | Keep Them |

Placement rules: the 31 rules of the canvas (`setup/chart/rules.py`). A target finds its ERPNext group by account type, then by the names of the group in the ERPNext chart templates ("Standard" and "United States - Chart of Accounts"). A "New" group is made only when an account goes in. A sub-account stays under its QuickBooks parent.

## Screenshots

All on `quickbooks.localhost:8012`, 1512 px wide. 01 uses the Nova Inc sandbox connection (read only). 02 to 18 use a local demo connection, "Chart Review Demo" (`QBC-0534`), whose account copy is sample data with each finding; it makes no QuickBooks request.

| # | Screen (canvas: Accounts) | Interaction | File |
|---|---|---|---|
| 01 | Pending to Review | Nova Inc sandbox: 96 accounts, 2 findings | ![](screens/accounts/01-pending-sandbox.jpg) |
| 02 | Pending to Review, top | Stat cards, Preview, the first card | ![](screens/accounts/02-pending-top.jpg) |
| 03 | Same Number Twice | "Other option" open, with the number field | ![](screens/accounts/03-other-option-open.jpg) |
| 04 | Same Number Twice, done | "Use This Instead" with 20299: tick, Done, the action, the line, Change; the rows show the chosen option | ![](screens/accounts/04-done-with-change.jpg) |
| 05 | Company Default Accounts | Suggested: the main A/P account | ![](screens/accounts/05-default-accounts.jpg) |
| 06 | Unused Standard Accounts and the footer | 5 rows and "Show 44 More"; Review Structure waits, with the reason beside it | ![](screens/accounts/06-unused-and-gate.jpg) |
| 07 | Nothing pending | Every card Done; Pending to Review 0 | ![](screens/accounts/07-nothing-pending-top.jpg) |
| 08 | Accounts with No Number, done | The chosen numbers show as text | ![](screens/accounts/08-numbers-done.jpg) |
| 09 | Footer, ready | Review Structure is active | ![](screens/accounts/09-review-structure-ready.jpg) |
| 10 | Proposed Structure | The tree; the handle shows on hover | ![](screens/accounts/10-structure-tree.jpg) |
| 11 | Group picker | A click on the handle opens "Move to" | ![](screens/accounts/11-group-picker.jpg) |
| 12 | Add Group | The name field under Bank Accounts | ![](screens/accounts/12-add-group.jpg) |
| 13 | Drag in progress | The label follows the pointer; the group under it has a frame | ![](screens/accounts/13-drag-in-progress.jpg) |
| 14 | After the drag | Payroll Checking in the new group, "Moved by you"; Moved by You 1 | ![](screens/accounts/14-moved-by-you.jpg) |
| 15 | How ERPNext Places Each Account | The section open: rule cards by root | ![](screens/accounts/15-rules-open.jpg) |
| 16 | Search | "notes" shows the two accounts and their groups | ![](screens/accounts/16-search.jpg) |
| 17 | Footer of the structure | Back (to Pending to Review) and Apply Structure | ![](screens/accounts/17-apply-structure-footer.jpg) |
| 18 | Applied | The Migration step opens; the toast says the structure is applied | ![](screens/accounts/18-applied-next-step.jpg) |

## Changed files

New:
- `setup/chart/rules.py` (rules, targets, rule cards), `groups.py` (ERPNext groups of a target), `plan.py` (the copy, the plan, the tree), `findings.py`, `checks_accounts.py`, `checks_company.py`, `standard.py` (the checks), `effects.py` (what a decision does), `review.py` (the step actions), `apply.py` (the mapper hooks and the apply job). `status.py` and `__init__.py` were already there.
- `public/js/quickbooks_setup/steps_accounts.js` (Pending to Review, footer), `steps_accounts_tree.js` (Proposed Structure).
- `tests/test_chart_review.py`.

Changed:
- `mappers/masters/account.py`: the placement, "left out", the number, the moved entries and the defaults come from the applied plan; the QuickBooks type goes into the new field `qbo_account_type`.
- `quickbooks_connection.json`: hidden `chart_plan` (Long Text) and `chart_applied_on` (Datetime).
- `setup/custom_fields.py`: read-only "QuickBooks Type" on Account.
- `page/quickbooks_setup/quickbooks_setup.py`: `open_accounts`, `decide_chart`, `undo_chart_decision`, `move_chart_account`, `add_chart_group`, `save_accounts`.
- `page/quickbooks_setup/quickbooks_setup.js`: Back can go to the first view of a step (`on_back`); each step resets the wide frame, the title action and the gate text.
- `page/quickbooks_setup/quickbooks_setup.css`: the block "Accounts step (design of 20 Dec 2026)".
- `hooks.py`: `steps_accounts_tree.js` in `page_js`.
- `public/js/components/resolve_card.js`: `limit` ("Show N More" / "Show Fewer") and `row.left.system` (an ERPNext mark on the left). `public/scss/_design_parts.scss`: the drag label is dark, as on the canvas.
- `tests/test_wizard.py`, `tests/test_setup_page.py`: the step list has "accounts".

## Tests

- `test_chart_review`: 11 tests, OK. Rules, groups, each check, Accept / Change / Use This Instead, typed numbers, move, add group, apply gate, the page methods, the mapper with an applied plan (placement, left out, numbers, moved account in a user group, sub-account, default payable), the apply job, and the Journal Entry of "Move the Entries".
- Coverage of the new code: `setup/chart` 82 to 100% per file (about 93%); `mappers/masters/account.py` 77%.
- Also run, OK: `test_masters` (7), `test_masters_rules` (11), `test_masters_cases` (8), `test_wizard` (9), `test_setup_page` (5), `test_wizard_rules` (7).
- `ruff check` and `ruff format`: clean on the new files.

## Differences from the canvas, and why

1. **"Move the Entries" runs after the accounts hold entries.** The canvas was drawn on Apex, where the accounts were in already. Before the move, two QuickBooks accounts cannot map to one ERPNext account (the record map keeps one QuickBooks record for each ERPNext document). So the second account comes in with no number, and the apply job moves its balance with a Journal Entry, then turns it off. A balance on a receivable or payable account needs a party on each row, so the job leaves it for the user.
2. **"Deleted, Not Used" reads the QuickBooks balance.** Before the move, ERPNext has no entries to count. The check takes inactive accounts with a balance of 0. If an older transaction uses such an account, that transaction stops on Exceptions (open question 1).
3. **Default accounts: the largest balance, not the most documents.** The account list has no count of documents; the balance is the nearest sign. The canvas text "the A/R or A/P account that the most QuickBooks documents use" is now "the account with the largest balance".
4. **The tree shows balances, not entries, before the move.** "32 entries" needs entries; before the move the tree shows the QuickBooks balance ("$ 48,210.00" or "No balance"). After the move it shows entries.
5. **Skipped items:** "Accounts Named After a Party" reads account names, which the rules must not do (the app is public). "Tax Accounts Made for One Rate" belongs to the Taxes step (builder B, OI-18).
6. **The left caption of Unused Standard Accounts is "Made with the Company"**, and its rows carry the ERPNext mark, because these accounts are not from QuickBooks.
7. **Product marks** are the real QuickBooks and ERPNext logos (the approved parts), as on the review page.
8. **The root groups** show the names of the company's own chart ("Application of Funds (Assets)" in the "Standard" chart).

## Open questions for the owner

1. "Leave Them Out" for a deleted account with a balance of 0: if an old transaction uses it, should the account come in turned off at that moment, in place of an exception?
2. "Move the Entries" for a receivable or payable account: leave it to the user (now), or make one Journal Entry row for each party?
3. The demo connection `QBC-0534` ("Chart Review Demo", company "Chart Review Demo") is on `quickbooks.localhost` for the screenshots. Keep it, or remove it?
