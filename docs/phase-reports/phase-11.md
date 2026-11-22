# Phase 11 report: setup wizard (6 steps and a summary)

Result: **PASS**. The code review verdict is **Approve with follow-up** (round 5: 0 blockers, 3 issues). All four sandbox regions had a token, so no scenario is blocked.

## Before the loop (step 0)

- The rename of the app is committed: "Rename the app to quickbooks_integration and register the apps screen icon".
- Phases 11 to 13 and the loop rules (SPEC 12.1) are in the SPEC: "SPEC: add UX phases 11 to 13".
- The wireframes are in `docs/ux-wireframes.md`.
- SPEC section 8 records that Phase 11 replaces the stepper and the 9-step list.

## Follow-up items of phase 10

| Item | Status |
|---|---|
| 1. The CDC read of the deletes after a cut answer is not paged. | Corrected: `api/cdc.read_deletes` reads page by page from the newest change time. A delete at the cut time past the first 1,000 objects stays a known limit (below). |
| 2. The cut CDC test does not prove that the delete wins. | Corrected: `test_phase10_follow_up_1_2_the_deletes_after_a_cut_answer_are_paged_and_win` uses new IDs and later times, and checks the status Deleted. |
| 3. The journal party account comes from the first party line. | Corrected: `invoice_account` reads the line of the payment party. Test: `test_phase10_follow_up_3_the_journal_account_comes_from_the_line_of_the_payment_party`. |
| 4. No test of the push guard on a Conflict row. | Added: `test_phase10_follow_up_4_the_push_guard_keeps_a_conflict_row`. |
| 5. A local import of `timedelta` in `api/cdc.py`. | Corrected. |

## What the phase built

- **The setup page** (`page/quickbooks_setup/*`, `public/js/quickbooks_setup/*`) has six steps: Before you start, Connect, Company, Map taxes, Move data, and Go live. The step list comes from the server (`setup/step_list.py`).
- **The shell:** an 880 px panel, a `frappe.ui.Progress` bar with 6 intervals and clickable captions, a 24 px title and one sentence, and a footer with Back and one solid button. A step that is not ready keeps its button clickable and says what is missing in an orange toast. A second click while the button is busy does nothing.
- **More than one company (owner decision during the phase):** the page head has no record selector. The summary lists the QuickBooks companies in one card, one short row each, with Edit or "Continue setup", and "Add another company". The steps have an "All companies" link back, and they name the company that they set up.
- **Connect:** "Connect to QuickBooks" saves the keys and gives the Intuit URL (`connect_url`). The OAuth callback queues the profile read as a short job and opens `/desk/quickbooks/quickbooks-setup`. "Live updates from QuickBooks" shows the webhook token field; off clears the token.
- **Company:** the company and the dates in one save. After the migration starts, the step shows them as fixed values.
- **Map taxes:** the tax codes load by themselves when the step opens (once). Each code has a select with its templates and "— Do not map —". The step does not continue while a code is "To map". "More options" holds the other defaults.
- **Move data:** the check of the data runs by itself when the step opens. Only the items that need action are rows; the others are notes in a hover card. "Start migration" starts one chain: customers, suppliers, and items; then the opening balances (and the older transactions); then the check that the books match. The chain hands its lock from the masters to the opening (`jobs.after_masters`). A checklist shows the four parts. A stopped chain shows its reason, and the footer button becomes "Resume", which starts again from the part that stopped. The result is "Books match" or "Books do not match", with the checks that differ in plain words.
- **Go live:** "Keep QuickBooks in sync" with the direction ("QuickBooks → ERPNext" or "Both ways") and folded sync rules. The mode goes through the controller rules (D2, D23). The recurring documents card shows only when templates wait. "Activate" enables the selected ones and marks the setup complete.
- **Realtime:** the jobs publish `qbo_setup_progress`. The page reads the open step again on each event, and polls as a fallback.

## Scenarios and tests

| ID | Tests |
|---|---|
| P11-S01 | `tests/test_phase11_setup.py`: `test_p11_s01_a_new_connection_opens_on_before_you_start_with_the_redirect_uri` |
| P11-S02 | `test_phase11_setup.py`: `test_p11_s02_connect_saves_the_keys_and_returns_the_intuit_url` |
| P11-S03 | `test_phase11_setup.py`: `test_p11_s03_the_callback_queues_the_profile_read_and_opens_the_new_route` |
| P11-S04 | `test_phase11_setup.py`: `test_p11_s04_the_webhook_token_shows_only_with_live_updates_on` |
| P11-S05 | `test_phase11_setup.py`: `test_p11_s05_the_company_step_saves_the_company_and_the_dates_in_one_call` |
| P11-S06 | `test_phase11_setup.py`: `test_p11_s06_opening_the_taxes_step_queues_the_tax_load_once` |
| P11-S07 | `test_phase11_setup.py`: `test_p11_s07_the_taxes_step_names_a_code_that_is_still_to_map` |
| P11-S08 | `test_phase11_setup.py`: `test_p11_s08_the_move_data_step_queues_the_check_once_and_shows_only_actions_as_rows`; `test_phase11_migrate.py`: `test_p11_s08_two_opens_at_once_queue_one_check`, `test_p11_s08_a_failed_request_frees_the_readiness_flag` |
| P11-S09 | `test_phase11_setup.py`: `test_p11_s09_start_migration_needs_the_match_decision_on_an_existing_company` |
| P11-S10 | `test_phase11_setup.py`: `test_p11_s10_the_chain_queues_the_opening_after_a_pass_and_resumes_where_it_stopped`; `test_phase11_migrate.py`: `test_p11_s10_resume_after_an_r1_fail_starts_the_masters_again`, `test_p11_s10_a_fail_of_r1_at_the_end_of_the_chain_frees_the_lock`, `test_p11_s10_a_failure_from_before_the_resume_does_not_come_back`, `test_p11_s10_a_reused_run_that_fails_after_the_resume_gives_its_reason` |
| P11-S11 | `test_phase11_setup.py`: `test_p11_s11_the_checklist_shows_four_rows_with_their_states`; `test_phase11_migrate.py`: `test_p11_s11_a_failed_masters_job_shows_its_reason_and_resume`, `test_p11_s11_an_old_failure_does_not_show_while_the_chain_runs_again`, `test_p11_s11_older_transactions_run_after_the_opening_balances_are_done`, `test_p11_s11_a_chain_with_no_job_and_no_end_offers_resume`, `test_p11_s11_a_masters_job_that_fails_before_its_first_run_gives_its_reason`, `test_p11_s11_a_completed_run_of_an_older_chain_does_not_mark_the_row_done`, `test_p11_s11_a_failed_extras_step_gives_its_reason` |
| P11-S12 | `test_phase11_setup.py`: `test_p11_s12_the_result_is_books_match_with_each_check_in_plain_words` |
| P11-S13 | `tests/test_phase11_go_live.py`: `test_p11_s13_go_live_sets_the_mode_through_the_controller_rules` |
| P11-S14 | `tests/test_extras.py`: `test_p11_s14_go_live_shows_the_recurring_documents_and_activate_enables_the_selected` |
| P11-S15 | `test_phase11_go_live.py`: `test_p11_s15_a_finished_setup_opens_on_the_summary_and_edit_reaches_each_step`; the screen check (Edit opens Connect, and each caption is reachable) |
| P11-S16 | `test_phase11_go_live.py`: `test_p11_s16_the_setup_text_has_none_of_the_forbidden_words` (the JS strings, the step list, and the messages of the server methods that the page calls) |
| P11-S17 | `test_phase11_go_live.py`: `test_p11_s17_each_step_has_a_loading_an_empty_and_an_error_state`; the screen check captures them |
| P11-S18 | `test_phase11_go_live.py`: `test_p11_s18_the_apps_screen_shows_the_app_to_the_right_roles`, `test_p11_s18_a_reader_cannot_run_a_new_step_method` |

## Gate output

```
[PASS] 1 migrate
[PASS] 2 tests: 474 tests, 0 failures, 0 errors
[PASS] 2b TaxJar site tests: 3 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 174 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 20 files, 0 findings
[PASS] 6 audit conventions: 
[PASS] 7 reconciliation: 
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 11 GATE: PASS
```

## Screen check

`scripts/screen_checks/phase_11.py QBC-0007`, as `qms-manager@example.com`, at 1400 × 900 and 390 × 844. The browser console had no error. The check clicks Activate, which sets "setup complete" on QBC-0007, and then puts the flag and the mode back (0, One-way Sync).

| Screen | Screenshot (`docs/phase-reports/screens/phase-11/`) |
|---|---|
| The list of companies (the old route `/desk/quickbooks-setup` opens `/desk/quickbooks/quickbooks-setup`) | `companies.png` |
| The six steps on QBC-0007 | `step-1-start.png` to `step-6-go_live.png`; `step-4-taxes-open.png` (More options), `step-6-go_live-open.png` (Sync rules) |
| The summary after Activate | `summary.png` |
| Edit opens Connect with each step reachable | `edit-configuration.png` |
| Add another company: the first step and the first Connect | `add-company-start.png`, `add-company-connect.png` |
| Mobile, the Company step | `mobile-company.png` |
| Sample states, drawn by the real render functions from sample data, because QBC-0007 is fully migrated | `state-migrate-before.png`, `state-migrate-checking.png`, `state-migrate-running.png`, `state-migrate-failed.png`, `state-taxes-to-map.png`, `state-taxes-loading.png`, `state-connect-live-on.png`, `state-summary-empty.png`, `state-shell-loading.png`, `state-shell-error.png` |

## Code review

Each round had a fresh subagent with the `frappe-code-review` checklist. Rounds 1 and 2 read all of the phase code. Rounds 3 and later read only the last fix.

| Round | Result | Main findings and fixes |
|---|---|---|
| 1 | 1 blocker, 10 issues, 7 nits | Blocker: an R1 FAIL gave no reason and no Resume. Issues: HTML in a toast; a fixed job id could swallow a new tax or readiness job; Go live wrote back an old CDC cursor; the match failure did not show; the profile read had no retry and its poll redrew the typed keys; `refresh_taxes` had no catch; every poll built every company card; a reader could not see Move data; the word "masters" in a lock message; tests that did not prove S10 to S13. All fixed; the nits too. |
| 2 | 2 blockers, 4 issues, 8 nits | Blockers: XSS in the "See names" dialog title; a failed masters job gave no reason and no Resume. Issues: an old failure showed during a resumed run; wrong states of the opening and history rows; a dead worker left the step stuck; weak S10 and S11 tests. All fixed. Nit 8 (drop `deduplicate` on unique job ids) is not done: the convention audit requires `deduplicate` on each enqueue. |
| 3 | 0 blockers, 4 issues, 5 nits | The "today" date came from the browser; an old failure could come back after a resume; an extras failure lost its reason; the readiness flag could stick after a failed request. Nits: the tax load looked like a running migration; a stale element reference; dead code; tests. All fixed, apart from nit 8: the entity name in the R1 reason is a QuickBooks API name, and `_()` on a variable hides the text from the translation scan. |
| 4 | 1 blocker, 4 issues, 7 nits | Blocker: a masters job that failed before its first run gave no reason. Issues: a reused run that failed after a resume was ignored (creation filter); a Completed run of an older chain marked a row done; missing tests for the flag on rollback and for `checked_on`; a weak party-name assertion. All fixed, with the nits. |
| 5 | 0 blockers, 3 issues, 4 nits | The round 4 fixes hold. Round 4 had a blocker, so a fifth round read its fix (SPEC 12: a blocker always needs a fix and a new round). The limit of 4 rounds has passed with 0 blockers, so the verdict is **Approve with follow-up**. The findings are fixed (below, "Changes after round 5"). |

### UX review

Each code round after the first build also had a fresh UX subagent with the screenshots, `docs/ux-wireframes.md`, and the reference screenshots. It got no conclusion of the loop.

| Round | Result | Main findings and fixes |
|---|---|---|
| 1 | 4 blockers, 6 issues, 10 nits | No (i) icon on the start date and the opening balance account (added); the result card listed every check (now only the checks that differ); recurring documents showed IDs (now the party name); the two record counts disagreed; no mobile gutter; the step bar gap; the footer line; the summary rows. Fixed. The W1 wording is an owner question (below). |
| 2 | 0 blockers, 8 issues, 13 nits | The step screens did not name the company (added); the Company step offered "Create new" after the migration (now fixed values); red borders on empty required fields before typing (removed); missing states (now captured as sample states). Most nits fixed. |

The owner also reviewed the summary during the phase and asked for less information. The summary is now one card with one short row for each company.

### Changes after round 5

No review round read these changes, because the limit of rounds has passed (SPEC 12). Each one has a test, and the gate ran after them.

- The Move data step polls while the tax load holds the lock, so the "Resume" gate lifts when the load ends.
- `migrate_view` reads the lock once, so `job_running` and `tax_loading` agree.
- The `checked_on` test moves the check run to an earlier day, so it fails on the browser date.
- The party-name test clears the title of one draft, so it tests the fallback.
- The reused-run test fails the run through `jobs.fail_runs`, the real path.
- `go_live.py` imports `books_result` from its own module; the unused re-export is gone.

## Design choices (rule 7)

1. **More than one company.** The owner rejected a record selector in the page head. The summary lists the companies, with Edit, "Continue setup", and "Add another company". It opens on arrival when one company is set up or when there are two or more.
2. **The steps from the server.** `setup/step_list.py` holds the keys, captions, titles, sentences, and button labels.
3. **The chain.** `start_migration` stores a "chain-start" run. A failure from before it does not show again. Without a running job and without an end, the step always gives a reason, so it never waits for a job that does not run.
4. **The tax load lock.** The tax load holds the connection lock with the holder "tax". The Move data step does not count it as the migration, and Resume waits for it.
5. **Recurring documents.** QuickBooks does not give the template name to the draft, so the Go live step shows the party name when the draft has no title.
6. **The opening date in the result.** The check runs on the opening date (the day before the older transactions), and again on the day of the check when older transactions moved. The result names both dates.
7. **Readers.** A user with read access sees the Move data view; no job is queued for them.
8. **Old route.** The desk router writes the sidebar name into the URL, so `/desk/quickbooks-setup` opens `/desk/quickbooks/quickbooks-setup` with no new code. The screen check proves it.

## Earlier tests that changed (rule 4)

- `test_setup_page.py`: the locked steps are gone (no step waits for a later version); the reader test calls the new methods (`save_company` with dates, `start_migration`, `save_taxes`, `open_taxes`, `save_go_live`); the mapping test uses `save_taxes`. The assertions are as strict.
- `test_wizard.py`: the Company step holds the start date, and the readiness check moved into Move data, so the current step after each save is "company", then "taxes". The status key "mapping" is now "taxes".
- `test_wizard_rules.py`: the step renderers are the six new ones and the summary.
- `test_migrate_step.py`, `test_reconcile_step.py`: the reader tests call `start_migration`, `run_readiness`, `find_matches`, `accept_matches`, and `save_go_live`; the old per-step methods are gone. A reader may call `open_migrate` and gets the view only.
- `test_connection_rules.py`, `test_regions_generic.py`: the status key "mapping" is now "taxes".
- `test_setup_rules.py`: the callback opens `/desk/quickbooks/quickbooks-setup`.

## Gate script

No change to `scripts/phase_gate.py` or `scripts/audit_conventions.py`.

## VERIFY results

None in this phase.

## Known limits

- A CDC delete at the cut time itself, past the first 1,000 objects of one entity in one second, is not read (phase 10 follow-up 1).
- The sample states in the screen check use sample data, not a live run of each state.
- The "Opening balance account" shows the account name of ERPNext, for example "Temporary Opening - SCU5".

## Owner questions

1. **W1 wording.** W1 says "Usually the first day after your last closed year". The start date is the date of the balances (W3 example 31-12-2025, and the default is the last day of the last closed year). The page says "Usually the last day of your last closed year". Confirm, or change W1 or W3.
2. **Components with minimal CSS** (each has a comment that names the gap): the card shell, the setting row, the numbered checklist, the step captions, the list of companies, and the "More options" and "Sync rules" disclosure (a ghost `frappe.ui.button`; the explorer has no disclosure).
3. **Date format.** The site shows mm-dd-yyyy; the wireframes use dd-mm-yyyy. This is a site setting.

## Follow-up

Phase 12 corrects these at its start.

1. **UX (round 2, nit).** The opening balance account field has the Link style, with no dropdown arrow, unlike the tax selects.
2. **UX (round 2, nit).** Currency amounts on the Go live step show as "$ 900.00" (the number format of the site).
3. **UX (round 1, nit).** When the user edits a finished company, the step bar fills only up to the open step.
4. **Code (round 2, nit 8).** `deduplicate=True` with a unique job id does nothing; the convention audit requires it, so it stays. A change to the audit rule is for the owner.
5. **Code (round 3, nit 8).** The entity name in the R1 reason ("Customer: 30 in QuickBooks, 29 in ERPNext") is not translated.
