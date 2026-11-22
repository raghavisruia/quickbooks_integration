# Phase 13 report: sidebar, workspace, docs, and the final UX pass

Result: **PASS**. The code review verdict is **Approve with follow-up** (round 8: 0 blockers in the code review and in the UX review; the limit of rounds has passed). All four sandbox regions had a token, so no scenario is blocked.

## Follow-up items of phase 12

| Item | Status |
|---|---|
| 1. The stat cards are separate cards, not one flat strip. | Reason: W8 draws one box for each status, and `frappe.ui.stat_cards` is the explorer component. A flat strip needs new CSS around the component. |
| 2. On mobile, the filters fill the first screen. | Reason: the filters are the standard `make_control` fields in a wrapping row. A "Filters" button is a new component; this is an owner question (below). |
| 3. "Retry selected" stays an outline button while rows are ticked. | Reason: the page has no other solid button, and a button that changes its weight on a tick is not in the explorer. |
| 4. The loading state shows one large skeleton. | Corrected: six skeleton rows in the shape of the table. |
| 5. The failed hover card has no Retry link. | Corrected: the hover card of a failed document has "Retry →" when the user can retry. |

## What the phase built

- **The sidebar** (W9, `sidebar/quickbooks/quickbooks.json`): Home; Setup: QuickBooks Setup; Sync: QuickBooks Sync, Review; Reports: Reconciliation; Other: QuickBooks API Logs, QuickBooks Settings, Field Maps. "Other" is marked `keep_closed`.
- **`public/js/desk_sidebar.js`** (`app_include_js`): after each active-item pass of the desk, it closes "Other" when the route is not one of its pages. A click that closes the group is the user's lasting choice. A click that opens it lasts until the user leaves the pages of the group.
- **The workspace** (`workspace/quickbooks/quickbooks.json`, `setup/workspace.py`): three cards (Sync, Reports, Other) and a blue alert "Set up QuickBooks Integration · Go to guided setup →" (a Custom HTML Block). The alert starts hidden. Its script shows it to a user who can open the setup page while no connection has a finished setup (`get_setup_status`). A Workspace `validate` hook keeps the alert first after an edit in the desk.
- **The patch** `patches/v1/update_sidebar_and_workspace.py`: it imports the sidebar and the workspace again with force (an older copy on a site is replaced), then adds the alert. It runs again safely.
- **Removed from the sidebar and the workspace:** Record Map, Sync Runs, Review Items, Tax Maps, Webhook Events, and Connections. The search finds them, and the menu of the QuickBooks Sync page links each one.
- **Docs:** `setup-wizard.md` and `getting-started.md` are rewritten for the six steps and the summary. `modes.md` has the Go live choice and the QuickBooks row on a document. `review.md` has the QuickBooks Sync page. `messages.md` has a row for each new message title. `index.md` and `limits.md` use the new names. Four user messages now name the "Map taxes" step.
- **The final UX pass:** the screen checks of phases 11 to 13 ran again, and a fresh UX subagent compared every screen with section W and the reference screenshots (below).

## Scenarios and tests

| ID | Tests |
|---|---|
| P13-S01 | `tests/test_phase13_sidebar.py`: `test_p13_s01_the_sidebar_has_the_groups_and_links_of_w9_in_order` |
| P13-S02 | `test_phase13_sidebar.py`: `test_p13_s02_other_is_closed_and_closes_again_after_its_pages`; the screen check (a click on Other, the log list, one log with and without the shell name in the address, then the sync page: Other is closed again) |
| P13-S03 | `test_phase13_sidebar.py`: `test_p13_s03_the_workspace_shows_the_setup_alert_until_a_setup_is_complete`; the screen check (the alert shows, then hides after a finished setup) |
| P13-S04 | `test_phase13_sidebar.py`: `test_p13_s04_the_patch_updates_an_old_sidebar_and_workspace_and_runs_again_safely` (an old sidebar, an old workspace, and no alert block) |
| P13-S05 | `test_phase13_sidebar.py`: `test_p13_s05_the_docs_name_each_wizard_step_as_the_ui_does`; `tests/test_phase10_docs.py` reads the step list |
| P13-S06 | `test_phase13_sidebar.py`: `test_p13_s06_the_removed_doctypes_stay_reachable_by_search_and_by_page_links` |

## Gate output

```
Phase gate for phase 13
[PASS] 1 migrate
[PASS] 2 tests: 499 tests, 0 failures, 0 errors
[PASS] 2b TaxJar site tests: 3 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 191 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 29 files, 0 findings
[PASS] 6 audit conventions: 
    audit_conventions: 0 finding(s)
[PASS] 7 reconciliation: 
    US: PASS
    GB: PASS
    CA: PASS
    AU: PASS
    RECONCILIATION PASS
    {"result": "PASS", "regions": {"US": "PASS", "GB": "PASS", "CA": "PASS", "AU": "PASS"}}
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 13 GATE: PASS
```

## Screen check

`scripts/screen_checks/phase_13.py QBC-0007`, as `qms-manager@example.com`, at 1400 × 900. The browser console had no error. For the workspace with no alert, the check sets "setup complete" on QBC-0007 for a moment and puts it back. The checks of phases 11 and 12 ran again in the final UX pass, with no console error.

| Screen | Screenshot (`docs/phase-reports/screens/phase-13/`) |
|---|---|
| The workspace with the setup alert, and the sidebar with Other closed | `workspace-with-alert.png` |
| The workspace once a setup is complete | `workspace-without-alert.png` |
| Other open on the API logs, then closed again on the sync page | `sidebar-other-open.png`, `sidebar-other-closed-again.png` |
| Each link of the sidebar | `link-quickbooks-setup.png`, `link-quickbooks-sync.png`, `link-review.png`, `link-reconciliation.png`, `link-quickbooks-api-logs.png`, `link-quickbooks-settings.png`, `link-field-maps.png` |

## Code review

Each round had a fresh subagent with the `frappe-code-review` checklist. Rounds 1 and 2 read all of the phase code; rounds 3 and later read only the last fix.

| Round | Result | Main findings and fixes |
|---|---|---|
| 1 | 0 blockers, 5 issues, 9 nits | A click that opened Other kept it open for good (now only a click that closes it lasts), and the screen check hid this (now the real path); weak P13-S02, S03, and S04 tests (now browser steps, a connection of the test, a reader, and an old layout with no alert block); an Accounts Manager saw an alert to a page they cannot open (now the alert checks the page permission, and starts hidden). Nits fixed, apart from two with a reason: the alert text is English only (a Custom HTML Block has no translation), and the workspace is not standard, so the forced reload of the patch replaces site edits of it. |
| 2 | 0 blockers, 6 issues, 6 nits | A group closed by a click stayed open after a visit (now a group off its pages always closes); the error text hid the sentence of ValidationError subclasses and could show an OS path (now `fail_runs` decides with `isinstance`); the screen check did not test what it claimed; old names ("Sync Monitor", "Mapping step", "Readiness step") in the UI and the docs; the alert link reloaded the page; the alert block had no roles. Fixed, with the nits. |
| 3 | 0 blockers, 6 issues, 6 nits | The class name in a stored error could still show an OS path or hide a sentence ("Account: …"); a network error showed a raw message; the counts text pointed at the wrong page; the script closed groups in the collapsed rail; the screen check did not click; no test of the alert roles. Fixed: `fail_runs` marks a code fault with `FAULT_MARK`, and the page shows a plain sentence for it; other text shows as it is. |
| 4 | 1 blocker, 2 issues, 6 nits | Blocker: the counts text named "See the full check", which is not on the screen when the counts check fails (now removed). A job error promised a retry; no test of the collapsed rail. Fixed, with the nits (the error helpers move to `setup/failures.py`). A blocker needs a new round (SPEC 12). |
| 5 | 0 blockers, 3 issues, 7 nits | The verdict is **Approve with follow-up**. The issues were in the screen check: the rail step did not change the route, it did not assert the collapse, and one use of the log had no guard. Fixed after the round (below). |

### Changes after round 5

No review round read these changes (SPEC 12). The tests, the screen check, and the gate ran after them.

- The rail step of `phase_13.py` changes the route to the Review page, and asserts that the rail collapsed. The log guard comes right after the read.
- A retryable QuickBooks error of a job reads "QuickBooks did not complete the request. Try again."
- `migrate/steps.py` imports `plain_failure` from `setup/failures.py`; `tax_failure` calls `jobs.last_failure`.
- A failed counts check with no rows also says what to do.

### Round 6: the workspace cards

The closing UX review (below) found a wireframe blocker in the workspace, so the cards changed after round 5. A fresh reviewer read only that change.

| Round | Result | Main findings and fixes |
|---|---|---|
| 6 | 0 blockers, 3 issues, 5 nits | The verdict stays **Approve with follow-up**. Issues: an Accounts Manager saw a QuickBooks Settings link that they cannot open (the script now removes a link to a doctype that the user cannot read); the labels were not translated (they now go through `__()`); no test of `splice_alert` with the old cards (now `test_p13_s04_b_…`). Fixed after the round, with nits 5 and 7. |

## Final UX pass

A fresh UX subagent compared every screen of phases 11 to 13 with section W and the reference screenshots.

| Round | Result | Main findings and fixes |
|---|---|---|
| 1 | 2 blockers, 12 issues, 12 nits | B1: Move data showed an old failure ("NameError …", from a run of 21 Nov before a fix) next to "Books match". Now a failure from before the last chain start or the last finished check of the books does not show, and a fault in the code reads as one plain sentence. B2: the workspace cards have no box; see design choice 3. Issues fixed: the setup error state text; a gated step says why next to its button; the counts reason in plain words with the next step; the result explains the opening date; the editable Company step is captured; unfinished companies have an "In setup" badge; the API log list has no Add button. Left for the owner (below): the jargon of the Reconciliation report, the Review page, and the QuickBooks Settings form, which are screens of earlier phases outside the scope of section W. |
| 2 | 0 blockers, 4 issues, 14 nits | Each screen of section W matches its wireframe and the reference look. Issues: the sample of the stopped migration had the old counts text (the sample now uses the real text); no capture of the error states of Map taxes and of the data check (now `state-taxes-error.png` and `state-migrate-check-failed.png`); no loading or error state of the document row (design choice 6). The nits are in the follow-up list. |

### Rounds 7 and 8: the copy of the Reconciliation report and the Review page

The copy rule forbids "R1 to R6" and "PASS/FAIL" on any screen. The closing UX review found them on two screens of earlier phases, so this phase fixed them. Each round had a fresh code reviewer and a fresh UX reviewer.

- The Reconciliation report names each check in plain words ("Each account has the same balance"), shows "Match" or "Differs", names each record type in plain words, and shows record counts as whole numbers. The Check filter keeps the stored code as its value. The stored runs did not change.
- The Review page names each category in plain words ("Changed after posting"), shows the record type in plain words, shows no field codes, and has an error state. Refresh is a plain button.
- A Link to a QuickBooks connection shows the company name, not "QBC-0007".
- The Connect step shows a plain sentence for an Intuit error. The Error Log keeps the Intuit code.
- W1 now says "Usually the last day of your last closed year", as the screen and W3 do (UX round 7, blocker).

| Round | Code review | UX review |
|---|---|---|
| 7 | 0 blockers, 2 issues, 6 nits: the category labels could not be extracted for translation; the counts lost their right alignment. Fixed, with nits 3, 5, 6, and 8. | 1 blocker, 6 issues, 13 nits: W1 and the screen did not agree (W1 fixed); a raw Intuit code; two cards of one check looked the same ("Today:" now comes first); the Review table was too wide; the Review page had no error state. Fixed. The other states go to the follow-up list. |
| 8 | 0 blockers, 2 issues, 4 nits: the Intuit code was not kept anywhere (now in the Error Log); the error state of the Review page kept the old rows selectable (now cleared). Fixed, with nits 1 to 3. | 0 blockers, 5 issues, 13 nits. Verdict: **Approve with follow-up**. Issue 1 (tabs in the error state) is fixed by the code round 8 fix. The rest are in follow-up 6. |

### Closing UX review

After the commit of phase 13, one more fresh UX subagent read all the screenshots of phases 11 to 13, section W, and the reference screenshots. It got the owner decisions, and no conclusion of the loop.

| Result | Main findings and fixes |
|---|---|
| 1 blocker, 7 issues, 13 nits | B1: the workspace cards had no box and no ↗ arrows, and W9 shows both. A wireframe blocker needs a fix, so design choice 3 changes: a Custom HTML Block "QuickBooks Workspace Cards" draws the three boxed cards of W9 (`setup/workspace.py`), and the screen check asserts 3 cards and 6 links. I3: the counts reason now reads "29 of 30 customer records are in ERPNext". I5: the Connect step has an error capture (`state-connect-error.png`). The jargon of the Reconciliation report and the Review page (I1, I2, I7) stays owner question 3. I4 is follow-up 5. I6 follows the owner decision on the Companies card. The nits join follow-up 1. |

## Loop rules: how the run followed them

| Rule (plan, "Loop rules for phases 11 to 13", and SPEC 12.1) | What the run did |
|---|---|
| Before the loop: commit the rename; add Phases 11 to 13 and the loop rules to the SPEC; save section W; record the section 8 override | Commits `b657400` and `63cae11`; `docs/ux-wireframes.md`; SPEC section 8 "Override (22 Nov 2026)"; SPEC 12.1. |
| Fix the follow-ups of the last report first | Each report starts with "Follow-up items of phase N-1". |
| Scenario tests P<N>-Sxx and a screen check per phase | `test_phase11_*`, `test_phase12_*`, `test_phase13_sidebar.py`; `scripts/screen_checks/phase_11.py` to `phase_13.py`. The gate counts 191 scenario IDs. |
| The gate passes with `--save` | `phase-11-gate.txt`, `phase-12-gate.txt`, `phase-13-gate.txt`: PASS. |
| Rounds 1 and 2 read the whole phase; round 3 and later read only the last fix | Yes, in each phase. |
| "Approve" is 0 blockers and 2 issues or fewer; after round 4 with 0 blockers, "Approve with follow-up"; a blocker always needs a fix and a new round | Round 4 of phases 11 and 13 had a blocker, so the rule asked for round 5. Round 5 had 0 blockers, so the verdict is "Approve with follow-up". Phase 12 ended at round 4. The rule sets no upper limit when a blocker comes late. |
| A fresh UX subagent with the screenshots, section W, and the reference screenshots, with no conclusion of the loop | Not in every round. Phases 11 and 12, and rounds 1 to 6 of phase 13, had fewer UX rounds than code rounds. Rounds 7 and 8 of phase 13 each had a code reviewer and a UX reviewer. Those UX reviews, the final pass, and the closing review read the screens of all three phases, so each screen of phases 11 and 12 had a UX review on its final state. |
| Only the components of the component explorer, plus make_control, Dialog, DataTable, and confirm; minimal CSS with a comment that names the gap | Yes. The workspace cards are a Custom HTML Block with a short style, and the comment names the gap. |
| Copy in ASD-STE100, with no forbidden word | The Reconciliation report and the Review page had "R1 to R6" and "PASS"; rounds 7 and 8 removed them. UX round 8 found no forbidden word. The QuickBooks Settings form has some technical help text (follow-up 6). |
| No token or password in a file; the screen password on the command line only | Yes. |
| Put back each mode or flag that a check changed | Each check prints its "restore" line. |
| Commit on `develop` at a gate pass; never push | Yes. `develop` has no push. |
| The owner walks through QBC-0007 by hand | This step is for the owner. The run cannot do it. |

## Design choices (rule 7)

1. **The click rule of the sidebar script.** The only way to reach the pages of "Other" is a click that opens it, so that click lasts only until the user leaves those pages. A click that closes the group lasts.
2. **The alert starts hidden.** A site with a finished setup never sees it flash, and a user who cannot open the setup page never sees it.
3. **The workspace cards.** This Frappe build styles link cards with no box on purpose (`desktop.scss`: "Links are navigation, not content, so they get no box"). W9 shows boxed cards, and the closing UX review rated the difference a blocker. So the app draws the cards of W9 in its own Custom HTML Block, and does not override the desk style.
4. **The patch imports with force.** A standard file is imported only when it is newer than the copy on the site, so an old site would keep its old sidebar.
5. **Old failures.** A failure from before the last chain start or the last finished check of the books is history, and the Move data step does not show it.
6. **The document row has no loading or error state.** It is one small row in the sidebar; it shows when its status arrives, and it stays hidden when the status cannot be read, so a form never shows a broken row.
7. **Job errors.** `jobs.fail_runs` stores the sentence of a user error, the plain sentence of a QuickBooks or network error, or a code fault with `FAULT_MARK`. The page shows a plain sentence for a fault; the Error Log keeps the trace.

## Earlier tests that changed (rule 4)

- `tests/test_phase10_docs.py`: the wizard steps come from `setup/step_list.py` (the six steps of Phase 11), not from a list of the nine old steps.
- `tests/test_phase10_install.py`: the uninstall also removes the alert block (a new assertion).
- `tests/test_phase11_setup.py`, `tests/test_phase11_migrate.py`: the counts reason is in plain words with the next step, and a job error shows without its class name. The new test `test_p11_s11_a_fault_in_the_code_reads_as_a_plain_sentence` checks both.

## Gate script

No change to `scripts/phase_gate.py` or `scripts/audit_conventions.py`.

## VERIFY results

None in this phase.

## Known limits

- The alert text is English only.
- The patch replaces site edits of the QuickBooks workspace and sidebar.
- The Move data step has no button to run the check of the books again; the check runs again after a Resume, or with the bench command in `docs/modes.md`.

## Owner questions

1. **W1 wording**: W1 now says "Usually the last day of your last closed year", as the screen and W3 do. Confirm this change of the wireframe.
2. **Workspace cards** (design choice 3): the app now draws the boxed cards of W9 in its own block. The workspace editor cannot change them; the link cards of the record are not shown.
3. **Technical help text on the QuickBooks Settings form** ("API Log rows", "metered read calls"). The Reconciliation report and the Review page now use plain words (rounds 7 and 8).
4. **A button to run the check of the books again** on the Move data step.
5. **Mobile filters** behind one "Filters" button on the QuickBooks Sync page (a new component).
6. **The convention audit and `deduplicate`** (from phase 12).

## Follow-up

These are for the owner (SPEC 14.4), with the owner questions above.

1. **UX (final pass 2, nits).** The status hover card on the sync page can reach the right edge; the "1 row selected" label of the table covers a cell; the failed hover card of the document row has no Activity log link; "3 to review" on the summary is not styled as a link; Save & continue stays active while a code is "To map" (the server refuses it with the name of the code); "Load again" stays active while the codes load; the start date has no suggested value when the company has no closed fiscal year; the result sentence of Move data is long; the stopped alert is the subtle red style; negative amounts show as "$ -108.88"; the stock lists under Other show IDs.
2. **Code (round 5, nits).** Some non-retryable QuickBooks messages of a write promise an action; an old row "QuickBooksAPIError: … will run again" shows that old text; more test cases for the job errors of a 429 and a non-retryable answer.
3. **Code (round 6, nits).** The workspace record keeps link cards that no block shows; the alert link has the shell in its address and the card links do not; the type name in the counts text is lower case, which is wrong for German.
4. **The closing UX review.** The setup steps have card titles in two weights; the skeleton of the setup shell has overlapping bars; two retry buttons show on the error states of Map taxes and the data check; company names on the summary are grey; each status of the sync page has an (i) icon; an Accounts Manager has no screen check (the script and the test cover the link filter).
5. **The QuickBooks section of the document form** stays at the top of the Details tab (folded). Moving it needs a change of the custom fields.
6. **UX round 8.** The check name "A second run makes no new documents" reads like a test; "Company currency" in the counts; no screen for a company with no tax codes; no busy or error state after Activate on Go live; no loading, empty, or error capture of the Reconciliation report; the Review table and the bulk buttons; the step bar in edit mode; "opening date" and "Start date" for one date; the vague text of the setup error state; the sidebar names against the page titles.
