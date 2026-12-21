# Check Your Data and the Move Data screen (design of 20 Dec 2026)

Builder D. The step "Move Your Data to ERPNext" (Check Your Data) and the screen after the move (Before the Sync Starts) now follow the canvas screens and the parts of `/desk/quickbooks-components`.

Nothing is committed. The screenshots are from `quickbooks.localhost:8012`, connection QBC-0008 (Sandbox GB). A script in the browser answered the read calls of the page with sample data, so each state shows without a write to the site or to QuickBooks. The script is not part of the app.

## Screens next to the canvas

| Canvas | Build |
|---|---|
| ![Canvas: Check Your Data](screens/move/canvas-check-your-data.jpg) | ![Check Your Data](screens/move/01-check-top.jpg) |
| ![Canvas: Move Data](screens/move/canvas-move-done.jpg) | ![Before the Sync Starts](screens/move/12-done-books-differ.jpg) |

## Check Your Data: states and interactions

| Screen | What it shows |
|---|---|
| ![](screens/move/01-check-top.jpg) | The card head: "Check Your Data", when ERPNext checked, the notes, and a refresh button. Groups under gray strips, title first, then the count, then the arrow. Open rows have a dot; done rows have a green tick and their rule with an information icon. A group with no open row says "Done". |
| ![](screens/move/02-check-bottom-gated.jpg) | The end of the card, the line under it, More Options, and the footer. Stock that goes below zero holds "Start Migration" (gray); a press says why. |
| ![](screens/move/03-check-row-tooltip.jpg) | Hover on an arrow: the tooltip names what it opens ("See the Suppliers"). |
| ![](screens/move/04-check-group-info.jpg) | Hover on the information icon of a group: one sentence about the group. |
| ![](screens/move/05-check-names-dialog.jpg) | The arrow of "Names Used Twice": the names, with what to do. |
| ![](screens/move/06-check-stock-dialog.jpg) | The arrow of "Stock Goes Below Zero": the existing table with the history of each item, Fix, and "Move balances only", in a dialog. |
| ![](screens/move/07-check-notes.jpg) | "2 Notes": the notes that only inform (payroll, the book close date) in a hover card. |
| ![](screens/move/08-check-more-options.jpg) | More Options: the answers of the flow with Edit (as before), and the attachment settings. |
| ![](screens/move/09-check-all-done-top.jpg) | Every row done: each group says "Done". |
| ![](screens/move/10-check-all-done-bottom.jpg) | The stock fix as a done row ("Stock Never Goes Below Zero"); its arrow shows what was added, with "Undo the Fix". The line says the move posts every record, and "Start Migration" is ready. |
| ![](screens/move/11-check-running.jpg) | While the check runs: skeleton rows and "ERPNext reads your QuickBooks lists…". |

## Move Data: states and interactions

| Screen | What it shows |
|---|---|
| ![](screens/move/12-done-books-differ.jpg) | "Before the Sync Starts", 0 of 2 done: 1 the records in Exceptions, 2 the books differ on two dates, with "Show the 5 Checks". The foot says the sync stays off, with "Start with Differences…". Under it: the records that moved (folded) and the video. |
| ![](screens/move/13-done-show-the-checks.jpg) | "Show the Checks": the checks that differ, grouped by the day of the check. |
| ![](screens/move/14-done-accept-dialog.jpg) | "Start with Differences…": what stays as it is, and a tick. Start Sync waits for the tick. |
| ![](screens/move/15-done-accept-ticked.jpg) | With the tick, Start Sync is active. |
| ![](screens/move/16-done-sync-on-accepted.jpg) | After the start with differences: "The Sync Is On", with the note that ERPNext keeps who accepted them. |
| ![](screens/move/17-done-books-differ-after-fixes.jpg) | Exceptions resolved (green tick), the books still differ on one date: "Check again to see the result after your fixes." |
| ![](screens/move/18-done-ready-tooltip-moved-open.jpg) | 2 of 2 done: "Start Sync" is the one solid button. Hover on refresh: "Check the books again". The optional third row: supplier tax IDs, with Import and Skip. The moved records are open. |
| ![](screens/move/19-done-sync-on.jpg) | After Start Sync: "Your Books Are in ERPNext" and "The Sync Is On". |
| ![](screens/move/20-done-move-only.jpg) | No sync chosen: the setup ends by itself, as before, and the card says "The Move Is Done". |

## What changed

Server:
- `setup/check_groups.py` (new): the six headings of Check Your Data, the rows from the readiness report (supplier tax IDs, names used twice, stock below zero, stock check that did not run), the notes, and a hook `qbo_check_rows` for rows from other modules.
- `setup/migration.py`: the step view also gives `check_groups` and `check_notes`.
- `setup/books_result.py`: each check also gives its plain label (`check`) and its day (`when`: opening or today), for the detail grouped by date.

Page:
- `public/js/quickbooks_setup/steps_check.js` (new): Check Your Data, the dialogs of the arrows, the notes, the answers under More Options.
- `public/js/quickbooks_setup/steps_done.js` (new): Before the Sync Starts, Show the Checks, Start Sync, Start with Differences, The Sync Is On, The Move Is Done, the moved records, the video.
- `public/js/quickbooks_setup/steps_migrate.js`: the old Review card, the old result rows and the old finish alert are removed; the end of the move opens the new screen. 669 lines before, 481 now.
- `hooks.py`: the two new files load after `steps_migrate.js` (only an added block).
- `page/quickbooks_setup/quickbooks_setup.css`: a block at the end.
- Shared parts: `check_row` can have no arrow, and a done row shows a green tick with an information icon on its rule (as on the canvas); an open numbered row is an outlined number. `/desk/quickbooks-components` still shows them.

Tests:
- `tests/test_move_design_check.py` (new): 14 tests.
- Updated for the new strings: `test_accept_differences.py`, `test_video_findings.py`, `test_phase11_setup.py` (s08, s12, and the forbidden-word check now reads the two new files).

## Test results (site quickbooks-ci.localhost)

| Module | Result |
|---|---|
| test_move_design_check | 14 tests, OK |
| test_accept_differences | 5 tests, OK |
| test_phase11_migrate | 17 tests, OK |
| test_phase11_go_live | 9 tests, OK (includes the forbidden words) |
| test_wizard_rules | 7 tests, OK |
| test_phase11_setup | 13 of 14 OK. s07 fails: it reads the Taxes step, which builder B changes |
| test_video_findings | Did not start: the column `chart_applied_on` (builder A) is not on quickbooks-ci yet |

## Where the build differs from the canvas, and why

1. **Start Sync is now a button.** Before, the setup ended by itself when the books matched. The canvas asks for "Start Sync" when both steps are done, so the build waits for the press. With no sync chosen, the setup still ends by itself.
2. **"Start with Differences…" also shows when the books match but records wait in Exceptions.** Then Start Sync finishes the setup without the accept call, because no row differs.
3. **The canvas row 1 counts patterns** ("7 patterns need manual review, and 5 records have other errors"). The step view has only the count of open review items, so the line is "Most book differences come from these records, so start here."
4. **The answers card** (owner decision of 14 Dec 2026) is not on the canvas. It is under More Options, with its Edit links.
5. **A refresh button and the notes** are in the card head. The canvas head has only "Checked …". The check must run again after a fix, and the notes had no other place.
6. **"Items and Stock"** is a sixth heading. The canvas data had no stock below zero.
7. **The data patterns rows** (Accounts and Lines, Prices and Discounts, Invoices and Payments, Attachments and Templates) come from the Exceptions builder through the hook `qbo_check_rows`. Until that module registers, only the readiness rows show. The screenshots show the pattern rows from sample data.
8. **The video** keeps the existing video tile, which is larger than the canvas row.
9. **"records moved"** lists "customers, suppliers and items". The canvas says "masters", a word the setup must not show.

## Open questions

1. Start Sync as a button (item 1): keep it, or end the setup by itself again when both steps are done?
2. Should open review items block Start Sync? The canvas says yes; before, only the books check did.
3. The Exceptions builder: register `qbo_check_rows` in `hooks.py` with a function that returns the pattern rows (shape: `setup/check_groups.py`, `check_row`).
4. `steps_migrate.js` is still over 300 lines (481). It can split into the matches, the stock fix and the running list.
