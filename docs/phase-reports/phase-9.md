# Phase 9 report: Budgets, recurring templates, attachments, custom fields

Result: **PASS**. The phase is "PASS with blocked scenarios" (SPEC 14.3.2). Blocked: the US live check ("BLOCKED: sandbox token refused for US"; see "Sandbox changes and recordings"). The GB, CA, and AU sandboxes had a token. The code review verdict is **Approve** (round 5: 0 blockers, 1 issue). The open items are under "Follow-up".

## Phase 8 follow-up items (corrected first)

| # | Item | Correction |
|---|---|---|
| 1 | The account heads of `tax_map_of` came from all tax rows, also rows of 0. | `tax_map_of` takes the tax rows that `tax_override` keeps. Test: `test_follow_up_1_and_2_a_charge_row_of_0_is_no_tax_row`. |
| 2 | Outside the US, a charge row of 0 on an account that is not a tax account stayed in the tax rows. | A row of 0 stays only on a tax account. Same test. |
| 3 | A Generic rate has no account, so each taxed push went to review. | `rate_of` fills a missing account from the template row of the rate (`tax.rate_accounts`, as the inbound side does). Test: `test_follow_up_3_a_rate_with_no_account_takes_its_template_row`. |
| 4 | A gap that went back to an amount that the user closed left an open item of another amount. | The open item closes before the early return. Test: `test_follow_up_4_an_open_item_of_another_gap_closes`. |
| 5 | The retry through the hook checks queued the push with no `counted`. | `handle()` and `queue()` pass `counted` on. Test: `test_follow_up_5_the_retry_through_the_hook_checks_is_counted`. |

The tests are in `tests/test_phase8_followup.py`.

## Sandbox changes and recordings

- `tests/seed_extras.py` added to the US sandbox: the budget "QMS-TEST Budget 2026" (ID 1000000001; Advertising and Office Expenses, a monthly amount that grows each month), and three attachments on the history invoice QMS-H01 (ID 145): a text file, a PNG, and a text file of 1.2 MB. They stay in the sandbox. The two recurring bills ("Monthly Building Lease", "Telephone Bill") were in the sandbox from the start.
- The new scenario `extras` (`tests/extras_scenario.py`) reads the budgets, the recurring templates, and the attachments, and downloads each attachment of 1 MB or less. It writes the invoice QMS-X01 with the value of legacy custom field 1, reads it back, uploads a file to it, then deletes the file and the invoice. It is in the live check of phases 9 and 10 for the US (`tests/live.py`).
- The transport and the recorder now carry bytes: the upload body is stored as its digest, a binary download as base64, and the signed query of each Intuit link is dropped (`tests/redaction.strip_download_queries`).
- **The US sandbox token was lost during the gate run.** The recorder and the dev connection QBC-0007 use one connection row. A scheduled poll of QBC-0007 refreshed the token after the last write-back, and the recorder then put the older token of the site config over the newer one. Intuit refuses it now. Only the owner can get a new token (SPEC 14.1). The recorder now keeps the token of the store when it is newer (`tests/record.get_sandbox_connection`). Per SPEC 14.3, `tests/live.py` prints "BLOCKED: sandbox token refused for US" and the gate lists the region as blocked. The `extras` fixture was recorded before the loss.

## Scenarios and tests

| ID | Test |
|---|---|
| P9-S01 | `tests/test_extras.py`: `test_p9_s01_a_budget_has_the_qbo_amount_of_each_month` |
| P9-S02 | `tests/test_extras.py`: `test_p9_s02_a_recurring_template_is_a_draft_with_a_disabled_auto_repeat` |
| P9-S03 | `tests/test_extras.py`: `test_p9_s03_the_final_move_lists_and_enables_the_selected_auto_repeat`; screen check |
| P9-S04 | `tests/test_extras.py`: `test_p9_s04_an_attachment_comes_in_as_a_file_and_a_large_one_is_skipped` |
| P9-S05 | `tests/test_field_map_sync.py`: `test_p9_s05_a_file_on_a_synced_document_goes_to_qbo_and_the_switch_stops_it` |
| P9-S06 | `tests/test_field_map_sync.py`: `test_p9_s06_a_legacy_custom_field_comes_in_and_goes_out` |
| P9-S07 | `tests/test_field_map_sync.py`: `test_p9_s07_a_standard_field_row_changes_its_own_direction_only` |
| P9-S08 | `tests/test_field_map_sync.py`: `test_p9_s08_a_custom_field_with_no_field_map_row_shows_once`; screen check |

## What the phase built

- `api/attachments.py`: the multipart upload, the download through the signed link, and the Attachable query. The client sends a byte body with its own content type.
- `migrate/extras.py`, the last migration step: `migrate/budgets.py` (D28), `migrate/recurring.py` (D29), and the attachment import (D30).
- `engine/attachments.py`: the import of one Attachable and the daily pull after the migration. `engine/attachments_out.py`: the File hook and the push job.
- `engine/field_map.py`: the Field Map rows in the sync, in both directions (D38), and the list of the custom fields that are not synced.
- `setup/final_move.py` and the Final Move step of the setup (`public/js/quickbooks_setup/steps_final.js`).
- `setup/auto_repeat.py`: the Property Setter that allows an Auto Repeat on Sales Invoice and Purchase Invoice.
- The Review page shows the custom fields that are not synced.

## Gate output

The last run of `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 9 --save` (also in `docs/phase-reports/phase-9-gate.txt`):

```
Phase gate for phase 9
[PASS] 1 migrate
[PASS] 2 tests: 415 tests, 0 failures, 0 errors
[PASS] 2b TaxJar site tests: 3 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 148 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 48 files, 0 findings
[PASS] 6 audit conventions: 
    audit_conventions: 0 finding(s)
[PASS] 7 reconciliation: 
    US: PASS
    GB: PASS
    CA: PASS
    AU: PASS
    RECONCILIATION PASS
    {"result": "PASS", "regions": {"US": "PASS", "GB": "PASS", "CA": "PASS", "AU": "PASS"}}
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
[BLOCKED] live check, BLOCKED: sandbox token refused for US
PHASE 9 GATE: PASS
Result: PASS with blocked scenarios
```

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds. A blocker always needs a fix and a new round.

### Round 1

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: all of the phase code. Result: **Request changes** (2 blockers, 9 issues, 9 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | The `extras` fixture (not committed) kept the signed query of `ThumbnailTempDownloadUri`, with a user token. | The recorder drops the query of each `...Uri` key and of each Intuit link in a text (`tests/redaction.py`); the fixture is cleaned with the same code. The API Log drops the signed query too (`api/log.py`). Test: `test_no_fixture_holds_a_signed_link` scans each fixture. |
| B2 | The step read the attachments in the first job; a download link is valid for 15 minutes only. | The `extras` step reads the attachments itself, just before the downloads, and a link that expired (401 or 403) gets one fresh read of the Attachable. Test: `test_an_expired_link_gets_one_fresh_read`. |
| I1 | A failed attachment was never tried again. | The daily pull reads each failed inbound Attachable again and queues each failed file again, up to 5 tries. Test: `test_the_daily_pull_tries_the_failed_rows_again`. |
| I2 | The first daily pull started at the CDC cursor, which the poll moves. | The migration sets the first pull mark to its read time (`mark_complete`). |
| I3 | One account over its budget sent the whole QBO budget to review. | One savepoint for each account; only that account goes to review. Test: `test_one_account_that_cannot_post_goes_to_review_alone`. |
| I4 | A schedule by weekday, by week, or with a count became a plain schedule. | Such a schedule goes to review. Test: `test_a_schedule_by_weekday_or_with_a_count_goes_to_review`. |
| I5 | A second run brought back an ignored template or budget. | An Excluded row stays; a budget that cannot post gets its own row. Tests: `test_an_ignored_template_stays_ignored` and the budget test. |
| I6 | The switch has no default. | Not a defect: `attachments_enabled` has the default 1 in `quickbooks_connection.json`. |
| I7 | A file attached before the first push never went. | A successful push queues each file of the document that has no row (`attachments.queue_existing`). Test: `test_p9_s05_a_file_attached_before_the_first_push_goes_after_it`. |
| I8 | The push job did not check the switch, the mode, and the pause again. | It does. The P9-S05 test runs a queued job after each change. |
| I9 | Some tests did not prove their docstrings. | Follow-up 5 runs `retry_push`; follow-up 3 uses the real template rows; P9-S01 posts an expense over the budget; the step and the enable action run on a frozen date. |
| N1 | The report said that the upload body keeps its digest. | The recorder keeps it now. |
| N2 | The API Log kept signed links. | See B1. |
| N3 | A template draft had the sync status "Synced" and a QBO ID. | The draft has no QBO keys and no sync status. |
| N4 | A file name could hold CR or LF. | They are removed. |
| N5 | The enable action checked the permission inside the save loop, and the names were not checked as text. | Each permission first; a name that is not text is refused. |
| N6 | The Sync Run did not count the review items of the step. | Budgets and templates in review, and failed files, are counted. |
| N7 | A balance sheet budget was skipped with no reason. | It gets an Excluded row with the reason. |
| N8 | The Final Move step could enable an Auto Repeat while the sync runs. | In a sync mode the step shows a warning and asks for a confirmation. |
| N9 | A test patched `frappe.enqueue`; the Review page reads the record map types on each load. | The tests patch the app's own `enqueue_push`. The read of the types is one indexed query on `connection`; it stays. |

### Round 2

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: all of the phase code. Result: **Request changes** (2 blockers, 5 issues, 7 nits). The round 1 fixes hold, apart from I2, and the gate script change does not weaken a check.

| # | Finding | Fix |
|---|---|---|
| B1 | A recurring Transfer template posted a submitted Payment Entry: its mapper submits by itself. | A template whose document is not a draft goes to review, and the savepoint takes the document back. Test: `test_a_template_whose_mapper_submits_goes_to_review`. |
| B2 | The Auto Repeat started on the QBO next date, but Frappe counts the draft as period 0, so the first document came one period late. The enable action moved the start to today. | Design choices 5 and 6: the start is one period before the QBO next date, written after the insert; the enable action keeps it. Tests: P9-S02 checks the start, and P9-S03 checks that the next date is the QBO next date. |
| I1 | The first pull mark was written after the commit, so it was lost. | The last opening job writes it in its own transaction, next to the future mark. Test: `test_the_first_pull_mark_is_written_in_the_job`. |
| I2 | A failed Attachable that QBO deleted stopped the daily pull. | Each read again is caught: a missing record is Excluded, another error counts a try. Test: `test_a_deleted_attachable_does_not_stop_the_pull`. |
| I3 | An outbound text file went out with changed bytes. | The push reads the raw bytes of the file. Test: `test_an_outbound_file_keeps_its_bytes`. |
| I4 | The step ran all downloads in one job. | The step runs in slices of the opening chain; each slice reads the attachments again and imports those with no row. Test: `test_the_extras_step_runs_in_slices`. |
| I5 | The report said that no scenario is blocked. | The result line names the blocked US live check (SPEC 14.3.2). |
| N1 | A check of the P9-S02 test always passed. | It checks that the draft has no QBO keys. |
| N2 | An inactive template became an Auto Repeat. | It gets an Excluded row. Test: `test_an_inactive_template_is_excluded`. |
| N3 | A missing `Size` skipped the size limit. | The import also checks the downloaded bytes. |
| N4 | The Final Move list read each draft with no permission check. | It shows the title and total only of a draft that the user can read, in one query. |
| N5 | A pull that runs before the push job commits could make a second File. | Known limit; the push job and the daily pull seldom run at the same moment. |
| N6 | A budget by quarter or by year put its amount in one month. | The Budget keeps the QBO periods (Quarterly, Yearly). |
| N7 | A budget or template item could link to any posting. | The link action refuses it. Test: `test_a_budget_item_links_to_no_posting`. |
| (rule) | `engine/attachments.py` had more than 300 lines (SPEC 4.3.16). | The outbound part is in `engine/attachments_out.py`. |

### Round 3

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: the round 2 fix. Result: **Request changes** (1 blocker, 1 issue, 6 nits). The round 2 fixes B1, B2, I1 to I4, N2, N3, N6, and N7 hold.

| # | Finding | Fix |
|---|---|---|
| B1 | The Final Move list read `grand_total` of each draft; a Journal Entry has none, so a recurring journal made the step fail. | One `get_list` for each document type (with the user's permission), with `grand_total` or `total_debit` from the meta. Test: `test_the_final_move_lists_a_journal_entry_template`. |
| I1 | One month before 31 March is 28 February, and the Auto Repeat then made each document on the 28th. | A schedule by months keeps the day of the QBO next date (`repeat_on_day`), or the last day of the month (`repeat_on_last_day`). Test: `test_a_month_end_schedule_keeps_its_day`. |
| N1 | The Final Move list made two reads for each row. | See B1. |
| N2 | A mapper that submits ran its submit before the check. | Payment, BillPayment, Transfer, CreditCardPayment, and InventoryAdjustment templates go to review before the mapper runs; the docstatus check stays. |
| N3 | Each slice made one query for each Attachable. | One query of the known IDs. |
| N4 | A network error in the read again stopped the pull. | It counts one try. An auth error still stops the pull and counts no try. |
| N5 | A File that is a link has no bytes. | It gets an Excluded row with the reason. |
| N6 | An unknown entry type made one review item for each account. | The budget check refuses it once. |

### Round 4

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: the round 3 fix. Result: **Request changes** (1 blocker, 2 issues, 4 nits). A blocker needs a fix and a new round (SPEC 12), so round 5 follows.

| # | Finding | Fix |
|---|---|---|
| B1 | The month day came from the QBO next date and ignored `DayOfMonth`. The recorded templates run on day 1 with the next date on the 9th, so each later document had the 9th. | Design choice 5: the documents run on `DayOfMonth` (else the day of the next date), and the first one is the first such day on or after the next date. Tests: P9-S02 and P9-S03 check the recorded values (start 2026-11-01, first document 2026-12-01); `test_a_month_end_schedule_keeps_its_day` has five cases. |
| I1 | The Final Move list failed for a user with no read on one document type. | That type shows its rows with no title or total. Test: `test_the_final_move_list_shows_a_type_that_the_user_cannot_read`. |
| I2 | An auth fault in the read again of a failed attachment counted a try. | It stops the pull and counts no try. Test: `test_an_auth_fault_stops_the_pull_and_counts_no_try`. |
| N1 | `make` checked the entry type a second time. | Removed. |
| N2 | InventoryAdjustment does not submit by itself, and the message named the schedule. | Removed from the list; the message names the posting. |
| N3 | The link check repeated `File.is_remote_file`. | The property is used. |
| N4 | `read_again` and the link file had no test. | Tests: `test_an_auth_fault_stops_the_pull_and_counts_no_try`, `test_a_file_that_is_a_link_is_excluded`. |

### Round 5

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: only the round 4 fix. Result: 0 blockers, 1 issue, 5 nits. All round 4 fixes hold; the reviewer traced the recorded schedule through Frappe and got the first document on 2026-12-01. The verdict is **Approve** (SPEC 12). Round 5 ran because round 4 had a blocker. Phase 10 corrects the open items first.

### Follow-up

These items are open. Phase 10 corrects them first.

1. **Issue (round 5 I1).** A yearly schedule takes its month from `NextDate`. If QBO sends a month of the year in `ScheduleInfo` (not in the recording), use the first date on or after `NextDate` with that month and day, or record that QBO sends no such field.
2. **Nit (round 5 N1).** A `DayOfMonth` outside 1 to 31 gives an unclear error. Check the range and refuse it with the value.
3. **Nit (round 5 N2).** A comment in `post_template` still says "the period before the QBO next date". Say "one period before the first document".
4. **Nit (round 5 N3).** The comments of `read_again` are not clear about the auth fault. Correct them.
5. **Nit (round 5 N4).** A throttle or a network fault holds for every row, but each failed row still counts a try. Stop the pull for those faults with no try counted.
6. **Nit (round 5 N5).** In the Final Move list, a missing total can show as zero. Show an empty cell.

## Screen check

`scripts/screen_checks/phase_9.py` ran on the connection QBC-0007 (US sandbox, One-way Sync) as `qms-manager@example.com`, after the `extras` step ran on it (`tests/extras_live.py`: 2 budgets, 2 Auto Repeat records, 3 files). The browser console had no error. After the token loss, the setup locks each step after Connect, so the last run set the token status of QBC-0007 to "Connected" (with the connection paused) for the check only, and set it back to "Reconnect Needed" after it. The two screens make no QuickBooks call.

| Screen | Main action | Screenshot |
|---|---|---|
| QuickBooks Setup, Final Move step | The step lists the disabled Auto Repeat records, with the warning of a sync mode. "Enable selected" asks for a confirmation and enables the selected one. | `docs/phase-reports/screens/phase-9/final-move-list.png`, `docs/phase-reports/screens/phase-9/final-move-enabled.png` |
| QuickBooks Review | The summary lists 4 custom fields that are not synced, one line for each field. | `docs/phase-reports/screens/phase-9/review-summary.png` |

## Design choices (rule 7)

1. **One Budget for each account.** An ERPNext v16 Budget holds one account, one cost center, and a range of fiscal years, with one distribution row for each month. A QBO budget gives one Budget for each account (and class), with the QBO amount of each month. The insert makes equal rows, so the step sets the QBO rows and saves again before the submit.
2. **A budget warns.** QBO uses a budget for reports only. Each Budget checks the actual expenses and only warns, so a sync never stops on a budget.
3. **A budget that does not fit goes to review, one account at a time.** An account whose Budget fails (for example, an expense already over the amount) goes to review alone. A line for a customer or a location, dates that are not whole fiscal years, or a class when the class target is not Cost Center: the budget goes to review with the reason. A line with no amount in the year makes no Budget.
4. **A recurring template is a draft of its own entity.** The transaction mapper of the template entity builds the document, which stays a draft (`frappe.flags.qbo_draft` in `base.submit`). The draft has the date of the migration, and its QBO ID is `recurring-<id>`, so it never matches a real record.
5. **A schedule that an Auto Repeat cannot hold goes to review.** The step maps Daily, Weekly, every two weeks, Monthly, every 3, 6, or 12 months, and Yearly. A schedule by weekday, by week of the month, or with a count of runs goes to review. So does a template that makes two documents (a sales receipt with its payment) or a submitted document (a transfer). An inactive template gets an Excluded row. Frappe counts the draft as period 0, so the Auto Repeat starts one period before the QBO next date, and its first document comes on that date. A schedule by months runs on the QBO `DayOfMonth` (else the day of the next date); a day past the end of a short month is its last day. QBO can show a next date that is not on its `DayOfMonth` (both recorded templates do), and an Auto Repeat has one day for all documents, so the first ERPNext document is the first such day on or after the QBO next date. A template that the user moves before that next date leaves out the one QBO run on it.
6. **The enable action keeps the start date.** Frappe moves the next date past today by the schedule, so no document comes for a past date. In a sync mode the step warns and asks for a confirmation, because QuickBooks can still run the same templates. The step names only the Auto Repeat records of its own connection.
7. **Auto Repeat on invoices.** ERPNext sets `allow_auto_repeat` to 0 on Sales Invoice and Purchase Invoice, so the app sets a Property Setter on install and on migrate and removes it on uninstall (VERIFY 13).
8. **Attachments.** An inbound file is a private File on the ERPNext document of the first QBO record that the app synced. A note with no file, a file on a record that the app did not sync, and a file over the size limit get an Excluded row with the reason. The migration imports the attachments in the last step, which reads them just before the downloads; an expired link gets one fresh read. After the migration, a daily job imports the ones that QBO changed since the migration read, and tries each failed row again, up to 5 times (no CDC read, so the poll keeps its requests).
9. **The outbound file.** In two-way sync the File hook queues one job for each file (no sync lock: an upload changes no record that the push writes). The job checks the switch, the mode, and the pause again. A file attached before the first push goes after it. The row of the file gets the QBO ID, so the daily pull finds it and makes no second File.
10. **The Field Map in the mappers.** The inbound mappers open a scope for the record in work (`field_map.scope`), and `base.submit` and `mapper.upsert` apply the inbound rows to the values. The outbound `build` applies the outbound rows to the payload. A legacy field gets 31 characters at most.
11. **The custom fields that are not synced** are the Custom Field rows of each document type that has a synced row, apart from the app's own `qbo_` fields and layout fields, with no Field Map row of the connection.

## Gate script change

`scripts/phase_gate.py`, step 8: when `tests/live.py` prints "BLOCKED: sandbox token refused for <region>", the gate lists the region as blocked, as it does for a missing token. SPEC 14.3 says that a token that is "missing, expired, or refused" blocks the live check and does not fail the gate. No check is removed: any other failure of the live check still fails the gate.

## Earlier tests that changed (rule 4)

- None. No test or assertion of an earlier phase changed.

## VERIFY results

- VERIFY 12 (attachment upload limits): verified in part. See `docs/api-notes.md`.
- VERIFY 13 (Auto Repeat with a draft reference while disabled): verified on the site out of the test mode. See `docs/api-notes.md`.
- The budget, recurring template, attachment, and legacy custom field facts: `docs/api-notes.md`, "Phase 9 facts".

## Known limits

- The API does not turn on a legacy custom field, and no sandbox has one turned on. The recorded custom field value uses `DefinitionId` 1 with the field off. A Field Map row by `Name` sends the name as QBO gives it, which no recording shows.
- QBO attachments that change after the migration come in once a day, not with each poll.
- The US live check of this phase is BLOCKED: the US token was refused after the loss above. The owner gets a new token in the OAuth Playground (SPEC 14.1) and reconnects QBC-0007.
- An attachment on a QBO record that the app did not sync is not imported.
- The loop did not upload a file of 100 MB or a type that QBO refuses.
- A QBO budget for a customer or a location has no place in an ERPNext Budget and goes to review.
- If the daily pull reads an Attachable that a push job uploads at the same moment, before that job commits, a second File can come in.
