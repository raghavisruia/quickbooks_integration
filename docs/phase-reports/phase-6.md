# Phase 6 report: One-way sync

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve** (round 7: 0 blockers, 1 issue). The open items are under "Follow-up".

## Phase 5 follow-up items (corrected first)

| # | Item | Correction |
|---|---|---|
| 1 | `applied.owed_on` counted every party line. | It reads only the lines on the party account with no reference (or a Sales Order or Purchase Order reference), as ERPNext `validate_journal_entry` does. An entry whose party lines all have a reference sends the payment to review. |
| 2 | `applied.journal_references` split on the full amount of each entry. | A debit entry takes at most its outstanding amount (`get_outstanding_on_journal_entry`, the payment ledger), and a settled entry is skipped. Test: `test_two_payments_of_two_opening_rows_use_what_is_still_open`. |
| 3 | The docstring of the zero payment test claimed too much. | It says that the invoice is settled and the credit stays open, and the test asserts that the debit line has no reference. |
| 4 | The `applied.py` docstrings said "stays unallocated". | They say "the Journal Entry credit stays open". |
| 5 | `applied.opening_rows` sorted the keys as text. | It sorts on the number of the row. |

## Sandbox changes

`tests/seed_changes.py` made 20 changes in the US sandbox (marker `QMS-TEST-S<n>`, IDs 165 to 184, dated 2026-11-22 to 2026-11-28): new invoices, an invoice edit (S02), an invoice delete (S03), an invoice void (S04), a payment and its deposit, a sales receipt, a credit memo, a refund receipt, an estimate, a bill and its bill payment, a vendor credit, two purchases, a purchase order, a journal entry, a transfer, a credit card payment, and an invoice with tax. The changes:

- come after the recorded "today" of the history fixtures (2026-11-21), so those fixtures keep their content when the gate records them again (the history read now stops at today);
- use no stock item, because ERPNext refuses a stock posting dated in the future;
- change no master, so the masters fixture keeps its content.

The recorder scenario `changes` reads them through CDC from a fixed time (`RECORDED_CHANGES_SINCE`, the QBO server time just before the seed), with the reports as of 2026-11-30. CDC looks back 30 days, so this fixture is recorded once and is not in the live list. The live check of phases 6 to 10 reads `cdc_recent` (CDC of the last day) instead.

## Scenarios and tests

| ID | Test |
|---|---|
| P6-S01 | `tests/test_sync.py`: `test_p6_s01_a_new_invoice_comes_in_on_the_next_poll_and_the_cursor_moves` |
| P6-S02 | `tests/test_sync.py`: `test_p6_s02_the_same_changes_two_times_create_one_document` |
| P6-S03 | `tests/test_sync.py`: `test_p6_s03_an_edited_invoice_is_cancelled_and_amended` |
| P6-S04 | `tests/test_sync.py`: `test_p6_s04_with_hold_all_edits_the_edit_goes_to_review` |
| P6-S05 | `tests/test_sync.py`: `test_p6_s05_an_edit_in_a_closed_period_goes_to_review` |
| P6-S06 | `tests/test_sync.py`: `test_p6_s06_a_delete_and_a_void_each_cancel_the_document` |
| P6-S07 | `tests/test_sync.py`: `test_p6_s07_a_deactivated_master_disables_the_erpnext_master` |
| P6-S08 | `tests/test_sync.py`: `test_p6_s08_a_merge_moves_the_row_and_opens_a_review_item` |
| P6-S09 | `tests/test_sync_jobs.py`: `test_p6_s09_a_wrong_signature_gets_401_and_stores_nothing`, `test_p6_s09_a_right_signature_stores_one_event_with_no_api_call` |
| P6-S10 | `tests/test_sync_jobs.py`: `test_p6_s10_the_same_event_two_times_stores_one` |
| P6-S11 | `tests/test_sync.py`: `test_p6_s11_and_s19_the_poll_alone_brings_all_changes_and_the_checks_pass` |
| P6-S12 | `tests/test_sync_jobs.py`: `test_p6_s12_a_cursor_older_than_30_days_uses_queries_and_warns` |
| P6-S13 | `tests/test_sync_jobs.py`: `test_p6_s13_a_retryable_failure_is_tried_up_to_5_times` |
| P6-S14 | `tests/test_sync_jobs.py`: `test_p6_s14_the_budget_doubles_the_interval_and_then_stops_the_poll` |
| P6-S15 | `tests/test_review_actions.py`: `test_p6_s15_post_as_journal_entry`, `test_p6_s15_link_to_an_existing_document`, `test_p6_s15_ignore_with_a_reason`, `test_p6_s15_try_again` |
| P6-S16 | `tests/test_monitor.py`: `test_p6_s16_each_tab_has_the_right_count_and_filters_on_the_server`, `test_p6_s16_the_export_has_the_filtered_rows` |
| P6-S17 | `tests/test_sync_jobs.py`: `test_p6_s17_a_paused_connection_runs_no_poll` |
| P6-S18 | `tests/test_review_actions.py`: `test_p6_s18_an_accounts_manager_reads_but_cannot_act`. `tests/test_monitor.py`: `test_p6_s18_an_accounts_manager_reads_the_pages_and_cannot_retry` |
| P6-S19 | `tests/test_sync.py`: `test_p6_s11_and_s19_the_poll_alone_brings_all_changes_and_the_checks_pass` |

An edit, a delete, or a void needs an earlier version in ERPNext, so P6-S03, P6-S04, P6-S05, and P6-S06 first import a copy of the record with the earlier sync token. P6-S07 sets `Active` to false on a copy of a recorded customer, because the sandbox masters stay as recorded. P6-S01, P6-S12, and P6-S13 put recorded records in hand-made responses. Their docstrings say so.

## What the phase built

- `api/cdc.py`: the CDC reader (a full response is read again from its newest change) and the query fallback for a cursor older than 30 days.
- `engine/poll.py`: the poll job, the scheduler of the polls, the daily full pass, the sync lock, and the budget slow-down. `engine/retry.py`: the retry job.
- `engine/changes.py`: the cancel of an edited, deleted, or voided document, and the amend (D18, D24).
- `engine/inbound.py`: the sync path (`sync=True`), the delete, the retryable flag, and the failure that keeps the link to the old document.
- `api/webhooks.py`: the webhook endpoint with the signature check, the event store, and the merge.
- `engine/review_actions.py` and the page **QuickBooks Review**: the four actions and the bulk action.
- `engine/monitor.py` and the page **QuickBooks Sync Monitor**: the tab counts, the filters and paging on the server, the Excel export, the bulk retry, the budget meter, the alerts, and a refresh each 30 seconds.
- `api/document_sync.py` and `public/js/qbo_form_badge.js`: the status badge with its hover card and the "QuickBooks" button group on each synced document form.
- The connection form button "Sync Now" queues a poll.
- `hooks.py`: the poll scheduler (each 5 minutes), the retry job (each 15 minutes), and the daily full pass.

## Gate output

The last run of `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 6 --save` (also in `docs/phase-reports/phase-6-gate.txt`):

```
Phase gate for phase 6
[PASS] 1 migrate
[PASS] 2 tests: 302 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 94 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 40 files, 0 findings
[PASS] 6 audit conventions: 
    audit_conventions: 0 finding(s)
[PASS] 7 reconciliation: 
    US: PASS
    RECONCILIATION PASS
    {"result": "PASS", "regions": {"US": "PASS"}}
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 6 GATE: PASS
```

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds. A blocker always needs a fix and a new round.

### Round 1

Reviewer: a fresh subagent. Scope: all of the phase 6 code. Result: **Request changes** (2 blockers, 9 issues, 8 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | One delete whose cancel fails stops all sync of the connection. | `inbound.delete` fails that row only (design choice 3). Test: `test_a_delete_that_fails_keeps_the_document_and_the_batch_goes_on`. |
| B2 | "Ignore with a reason" on a held edit posts a duplicate document later. | Design choice 2. Test: `test_ignore_of_a_held_edit_keeps_the_document_and_posts_no_second_one`. |
| I1 | A held edit can never be applied. | "Try again" applies it (`apply_held`). Test: `test_try_again_applies_a_held_edit`. |
| I2 | A failed poll stored a run of the wrong type, so the monitor never showed it. | Design choice 1. Test: `test_a_failed_poll_stores_a_poll_run_and_the_monitor_shows_it`. |
| I3 | The retry paths had no guard for each row. | Design choice 8 (`retry.retry_row`). Test: `test_a_retry_of_a_record_that_qbo_no_longer_has_is_not_retried`. |
| I4 | The retry job and the poll could post one record at the same time. | Design choice 12. Test: `test_one_sync_job_of_a_connection_at_a_time`. |
| I5 | The CDC loop compared times with other offsets as text. | Design choice 1. Test: `test_cdc_times_compare_with_their_offsets`. |
| I6 | The Review page had no paging. | A pager of 50 items. |
| I7 | A raw table, `/app/` links, and hidden actions broke the UI rules (section 4.4). | Design choice 11. |
| I8 | A running poll could drop the daily full pass. | Design choice 12. Test: `test_the_daily_full_pass_is_a_mark_that_the_next_poll_honours`. |
| I9 | The first poll after the migration had no cursor. | Design choice 1. Test: `test_the_end_of_the_migration_sets_the_first_cursor`. |
| N1 | `base.py` was over 300 lines. | The account helpers moved to `mappers/transactions/accounts.py`, and the retry job to `engine/retry.py`. |
| N2 | A parallel second delivery of one webhook event gave a 500, and a non-object element crashed. | The insert is in a savepoint that catches the duplicate, and the endpoint skips an element that is not an object. |
| N3 | The QBO links were wrong for some entities. | `monitor.qbo_url` opens the page of each entity type. |
| N4 | A void under the hold rule went to review. | Design choice 3. Test: `test_a_void_cancels_also_under_the_hold_rule`. |
| N5 | "Try again" recorded the user and the time only when the item closed. | Each try adds a comment with the user (and its time). |
| N6 | "Post as Journal Entry" did not handle another currency. | An account in another currency gives a clear message. |
| N7 | No test of the after-commit cursor or the budget alert. | Test: `test_the_monitor_shows_the_budget_alert_and_the_cursor_moves_after_commit`. |
| N8 | The refresh timer never stopped, and the badge actions were not in the hover card. | The timer stops when the user leaves the page. The hover card has the actions. |

### Round 2

Reviewer: a fresh subagent. Scope: all of the phase 6 code. Result: **Request changes** (4 blockers, 6 issues, 8 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A payment of an opening invoice amended it as a full new invoice; a changed record dated before the opening date posted. | Design choice 14. Tests: `test_a_payment_of_an_opening_invoice_only_takes_the_new_version`, `test_a_change_of_an_opening_record_goes_to_review_and_a_new_old_record_is_excluded`. |
| B2 | Each payment cancelled and amended its invoice, and ERPNext unlinked the earlier payments. | Design choice 13. Tests: `test_a_payment_of_a_synced_invoice_keeps_the_invoice_and_its_payment`, `test_a_real_edit_of_a_paid_invoice_goes_to_review`. |
| B3 | A transaction dated after the history import never came in. | Design choice 15. Test: `test_the_first_poll_after_the_migration_reads_the_future_dated_records`. |
| B4 | A blocked try reset the lock's life, so a dead worker's lock never ended. | Design choice 16. Test: `test_a_blocked_lock_try_does_not_extend_the_lock`. |
| I1 | A large batch timed out on the default queue every time. | Design choice 16. |
| I2 | A failed delete could never complete on retry. | A "not found" retry of a row with a live document runs the delete. Test: `test_a_retry_of_a_record_that_qbo_deleted_cancels_its_document`. |
| I3 | "Link to an existing document" accepted a draft or a wrong document. | It needs a submitted document of the company, with a doctype that fits the entity. Test: `test_link_refuses_a_draft_or_a_document_of_the_wrong_type`. |
| I4 | "Post as Journal Entry" refused the opening items. | An opening item posts against the temporary opening account on the opening date. Test: `test_post_as_journal_entry_posts_an_opening_item`. |
| I5 | "Try again" took no lock, and the bulk work ran in the request. | Design choices 16 and 17. Test: `test_a_bulk_action_runs_as_a_job`. |
| I6 | The API log links opened an empty list. | Design choice 18. |
| N1 | A test mocked `frappe.enqueue`, and `finish_run` has a test branch. | `opening_jobs.mark_complete` is tested with no mock. The test branch stays (design choice 19). |
| N2 | The badge hid Retry. | Retry stays visible, disabled, with the reason. |
| N3 | A second held edit kept the old token. | It updates the open item. |
| N4 | A cut-off CDC read started again from the newest time of all entities. | It starts from the oldest of the newest times of the entities. |
| N5 | A failing poll ran every 5 minutes. | Design choice 16. |
| N6 | A void cleared the document link. | The row keeps the link. |
| N7 | A merge had no savepoint. | It has one. |
| N8 | The Review page had cards, an old pager on an empty list, and empty states with no action. | Design choice 18. |

The files over 300 lines were split: `engine/sync_lock.py`, the opening helpers in `engine/changes.py`, and the round 1 and 2 tests in `tests/test_sync_changes.py`.

### Round 3

Reviewer: a fresh subagent. Scope: only the round 2 fix. Result: **Request changes** (5 blockers, 7 issues, 6 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | The hash left out `LinkedTxn` at each depth, so a moved payment line was no edit. | Design choice 20. Test: `test_a_moved_payment_line_is_an_edit`. |
| B2 | The paid check stopped each edit, void, and delete of a sales receipt and a paid purchase. | Design choice 21. Test: `test_an_edit_of_a_sales_receipt_is_applied`. |
| B3 | The future-dated mark was written after the job's commit, so it never committed. | The opening job writes it in its own transaction; `mark_complete` writes the flag and the cursor on the side connection. |
| B4 | "Try again" on an opening item posted a full invoice. | Design choice 22; the opening rule applies in each mode. Test: `test_an_opening_stock_item_keeps_the_item_master_row`. |
| B5 | An action on an opening stock item overwrote the Item master row. | Design choice 22. Same test. |
| I1 | The lock was freed before the commit. | Design choice 23. |
| I2 | A bulk retry could be lost with no trace. | Design choice 23; each bulk retry has its own job ID. |
| I3 | "Ignore" did not keep the material hash. | Design choice 24. Test: `test_ignore_keeps_the_hash_of_the_ignored_version`. |
| I4 | A new record before the opening date was only Excluded. | Design choice 24. Test: `test_a_change_of_an_opening_record_and_a_new_old_record_go_to_review`. |
| I5 | An edit replaced the detail of an open item. | Design choice 24 (`changes.flag_edit`). |
| I6 | A cut-off CDC read could skip an entity. | Design choice 25. Test: `test_a_cut_off_cdc_read_reads_each_entity_on_its_own`. |
| I7 | A failed row that took a version stayed Failed, so the retry could post again. | `take_version` sets it Synced. Test: `test_a_failed_row_that_takes_a_version_is_synced_again`. |
| N1 | The release was not atomic. | Design choice 23. |
| N2 | The grouped Retry button stayed clickable. | It has the `disabled` class, and its handler checks. |
| N3 | An emptied page showed no items, and one Ignore ran as a job. | The page steps back; one Ignore runs at once. |
| N4 | `link` missed a second document of another row. | The check reads `second_document_name` too. |
| N5 | The log window was too short for a long batch. | 60 minutes. |
| N6 | The void did not set `last_synced`; rows from before round 2 have no hash. | The void sets it. Rows from before round 2 exist only on development sites: no release had them. |

### Round 4

Reviewer: a fresh subagent. Scope: only the round 3 fix. Result: **Request changes** (2 blockers, 3 issues, 5 nits). SPEC 12 says that a blocker always needs a fix and a new round, so round 5 follows, although the limit is 4 rounds.

| # | Finding | Fix |
|---|---|---|
| B1 | With no history start date, the transactions after the opening date were never imported. | Design choice 26. Test: `test_the_first_poll_reads_from_the_opening_date_with_no_history`. |
| B2 | A bulk "Try again" ran only the first item of each connection. | Design choice 27. Test: `test_bulk_try_again_runs_each_item`. |
| I1 | An edit that went to review through ReviewNeeded kept no version, so "Ignore" lost it. | Design choice 28. Test: `test_an_edit_in_review_keeps_its_version_for_ignore`. |
| I2 | `POStatus` was material. | Design choice 28. Test: `test_a_closed_purchase_order_is_no_edit`. |
| I3 | An opening-period item posted on today's date. | Design choice 28. |
| N1 | `documents` had a list annotation. | Removed. |
| N2 | "Try again" did not refuse an opening-period item. | Design choice 28. |
| N3 | `wait_for_lock` can wait 5 minutes and still fail. | The docstring states it; the job records that it did not run. |
| N4 | 1,000 changes with one time stop the loop. | A comment states that a later poll reads them again. |
| N5 | A test had an empty `subTest`. | Removed. |

The reviewer also named, outside the scope, the delete of an opening invoice; it is fixed (design choice 28).

### Round 5

Reviewer: a fresh subagent. Scope: only the round 4 fix. Result: **Request changes** (2 blockers, 3 issues, 4 nits). A blocker needs a fix and a new round, so round 6 follows.

| # | Finding | Fix |
|---|---|---|
| B1 | The opening rule of the delete read a reason text, which "Ignore" overwrites. | Design choice 29. Test: `test_a_delete_of_an_opening_invoice_goes_to_review_also_after_ignore`. |
| B2 | With no history, inventory adjustments after the opening date were lost with no warning. | Design choice 30. Test: `test_the_first_poll_reads_inventory_adjustments_with_no_history`. |
| I1 | The detail merge kept stale keys. | Design choice 31. |
| I2 | An open item that became an opening-period item kept its old marks and amounts. | Design choice 31. |
| I3 | The date, the opening mark, the "Try again" refusal, and the delete rule had no test. | The B1 test checks all four. |
| N1 | An edit in review stayed retryable. | The row is not retryable then. |
| N2 | The opening delete counted on each read. | It counts once. Same test. |
| N3 | No test checks that the opening job writes the mark. | `future_mark` is tested; the job writes its result in its own transaction, which a test transaction cannot show apart from a direct call. |
| N4 | `review_actions.py` was over 300 lines. | "Try again" and the bulk job moved to `engine/review_retry.py`; `add_future` moved to `migrate/history_data.py`. |

### Round 6

Reviewer: a fresh subagent. Scope: only the round 5 fix. Result: **Request changes** (1 blocker, 3 issues, 4 nits). The blocker needs a fix and a new round, so round 7 follows.

| # | Finding | Fix |
|---|---|---|
| B1 | Future-dated inventory adjustments were lost: the CDC read started at the mark and stopped at today. | Design choice 32. Test: `test_the_first_poll_keeps_future_dated_inventory_adjustments`. |
| I1 | A delete of an opening invoice was dropped when an edit of it was in review. | Design choice 33. Test: `test_a_delete_of_an_opening_invoice_with_an_open_edit_updates_the_item`. |
| I2 | The opening check missed an opening Journal Entry. | Design choice 33. |
| I3 | An open item that became an opening-period item kept stale amounts. | `flag_edit` writes a new detail for an opening item. |
| N1 | The opening mark was never cleared. | `flag_edit` sets it to 0 for a record after the opening date. "Try again" still refuses a record with an opening document, because its edit goes to review (design choice 33). |
| N2 | The retryable reset covered one path only. | `changes.stop_retries` runs in each path that opens an edit item. |
| N3 | `add_future` had extra imports. | Removed. |
| N4 | The test of round 5 B2 merged no adjustment. | The round 6 B1 test merges one. |
| Outside the scope | An edit that moved an opening invoice after the opening date amended it in the sync. | Design choice 33. Test: `test_an_edit_of_an_opening_invoice_goes_to_review_in_the_sync`. |

### Round 7

Reviewer: a fresh subagent. Scope: only the round 6 fix. Result: **Approve** (0 blockers, 1 issue, 5 nits). The fixes of round 6 hold. Rounds 5 to 7 ran after the limit of 4 rounds, because rounds 4, 5, and 6 each found a blocker, and a blocker always needs a fix and a new round.

### Follow-up

These items are open. Phase 7 corrects them first.

1. **Issue (round 7 I1).** `changes.flag_edit` with `opening=True` on an open item changes only the detail. Also set the summary, the category Edit Held, and the QBO total, so the item tells the user to change the opening balance.
2. **Nit (round 7 N1).** `history_data.add_future` adds `cdc_warnings`, which speaks of transaction dates; CDC selects by change date. Drop it there, and show the new warning only when the company tracks inventory.
3. **Nit (round 7 N2).** `inbound.delete` opens an opening item also when the opening document is cancelled. Check `docstatus` 1 first.
4. **Nit (round 7 N3, N4).** The opening delete path does not call `stop_retries`, and the ReviewNeeded path resets `retryable` inline. Use `stop_retries` in both.
5. **Nit (round 7 N5).** `test_sync_jobs` hard-codes `-29`: use `CDC_DAYS`. The round 6 I1 test must also check that the Sales Invoice stays submitted and that the item keeps the edit's `sync_token`.

## Screen check

Script: `scripts/screen_checks/phase_6.py` (run with `QMS_SCREEN_PASSWORD` in the environment). User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none. The check ran on the live US sandbox connection `QBC-0007` in One-way Sync, with its cursor before the 20 changes. The first live poll read 30 records, posted 18, and skipped 12 (unchanged masters, the delete of a record that was never imported, and the void).

| Screen | Action | Screenshot |
|---|---|---|
| Sync Monitor | Sync Now on the connection form, then the monitor | `01-sync-monitor.png` |
| Sync Monitor, In Review tab | The tab with its count | `02-sync-monitor-in-review.png` |
| Review | The open item with its four actions | `03-review-page.png` |
| Review, link dialog | "Link to an existing document" | `04-review-link-dialog.png` |
| Sales Invoice form | The status badge and its hover card | `05-form-status-badge.png` |

All screenshot paths are under `docs/phase-reports/screens/phase-6/`.

The live check found one fault: the stat cards of the Sync Monitor are in a lazy Frappe bundle (`desk_charts.bundle.js` and its CSS), so the page loads that bundle before the first render.

## Design choices (rule 7)

1. **The cursor.** The next cursor is the server time of the first CDC response, so no change between two polls is lost. It is written after the batch commits (`after_commit`, on the side connection), so a failed batch reads the same changes again. A failed poll rolls back to its savepoint and stores a Failed run of the type CDC Poll (or Full Pass), which the Sync Monitor shows. The CDC loop compares times as aware datetimes, because the times have offsets of their own. The end of the migration sets the first cursor to the time the migration read its data, so the first poll reads only what changed since (D6).
2. **Edits (D18).** An edit cancels the document (a payment of a sales receipt first) and posts an amended document; the record map row then points to it. With "Hold all edits for review", or a document in a closed period, the edit is a review item and the document stays. "Try again" applies a held edit. "Ignore with a reason" keeps the document and takes the QBO version, so a later read posts nothing. An Excluded row with a live document counts as an edit too, so no read posts a second document. A cancel that ERPNext refuses because another document links to it goes to review: the app never cancels the other document. During the migration (phase 5) an edit still goes to review.
3. **Deletes and voids (D24).** A delete cancels the documents and marks the row Excluded ("Deleted in QuickBooks."). A void does the same with "Voided in QuickBooks.", also under "Hold all edits for review". A delete of a record that was never imported changes nothing. A delete whose cancel fails marks that row Failed with its document and reason, and the batch goes on.
4. **Masters in the poll.** The poll maps the changed masters first, with the masters mappers, so a deactivated master is disabled. A shared master (D3) keeps what the first realm gave it.
5. **Merges.** Only a webhook carries a merge (`data.deletedid`). The row of the removed record points to the surviving record, or is Excluded when the surviving record has a row. A review item tells the user to merge the ERPNext documents (SPEC 7.4).
6. **The webhook.** The endpoint is open to guests, because Intuit calls it with no session. It verifies the HMAC-SHA256 signature of the raw body against each connection's verifier token with a constant-time compare, stores each event once (the event ID is unique), queues a job, and returns 200 with no API call. The job applies merges and queues a poll. The Frappe semgrep rule asks for a manual review of a guest method; this review is recorded at the endpoint with `nosemgrep`.
7. **The old cursor.** A cursor older than the CDC look-back reads each entity with a query by `MetaData.LastUpdatedTime`. A list entity adds `Active IN (true, false)`, so a deactivated master is not left out (SPEC 5.2). The run keeps a warning, and the Sync Monitor shows it.
8. **Retries.** A failure is retryable when QBO says so (throttle, connection) or when a document that the record needs is not posted yet (`DocumentMissing`). The retry job reads the record again and maps it, up to 5 times. An error of one row stays on that row; a record that QBO no longer has is not retried. Other failures wait for "Try again" or the bulk retry.
9. **The budget (D16).** At 90% of the monthly call budget the poll interval doubles and the Sync Monitor shows an alert. At 100% the poll stops with a message until the next month or a larger budget.
10. **Review actions.** "Post as Journal Entry" posts the item's amounts on their accounts, with the party on the party account line, dated on the QBO date. "Link to an existing document" refuses a document that another record holds. "Ignore with a reason" needs a reason and excludes the record. "Try again" reads the record and maps it again; a record held in review gets an empty token first. Each action records the user and the time. An action needs write on the connection, so an Accounts Manager reads the pages and cannot act.
11. **Pages.** Both pages use only the desk components (D39): the page fields, `frappe.DataTable`, `stat_cards` (in the lazy bundle `desk_charts`), `tab_buttons`, `progress`, `badge`, `alert`, `empty_state`, `button`, and `hover_card`. An action that the user cannot run stays visible and disabled, with the reason as a tooltip. The links use the `/desk/` routes, and each QBO link opens the page of its entity type. The Review page pages its items by 50. The form badge has its actions in the hover card and in the "QuickBooks" button group.
12. **One sync job at a time.** The poll, the retry job, and the bulk retry of a connection share one lock (SETNX and EXPIRE in one pipeline, 2 hours), so two jobs never post the same record. The daily full pass is a mark that the next poll honours, so a poll that runs at that moment cannot drop it.
13. **Material changes only.** QBO changes the sync token of an invoice when a payment or a deposit links to it. The record map keeps a hash of the material fields of each record (all fields except `Balance`, `LinkedTxn`, `MetaData`, `SyncToken`, and some status fields). A new token with the same hash only takes the new version; it never cancels the document. A real edit of a paid invoice goes to review, because ERPNext unlinks the payments of a cancelled invoice.
14. **Records dated on or before the opening date.** The opening balances hold them (D6), so the sync never posts or amends one. A payment of an opening invoice takes the new version; another change goes to review; a record with no row is Excluded with the reason. "Try again" follows the same rule.
15. **Future-dated records.** The history import reads up to its own day, and CDC returns a record only when it changes. So the end of the migration keeps that day, and the first poll also queries each transaction dated after it.
16. **The lock.** SET with NX and EX is one command, so a blocked try never extends the lock, and only the holder (its token) releases it. "Try again" takes the lock too. The poll runs on the long queue with a 3,600-second timeout, because a large batch is one transaction. A failed poll counts as a try for the interval.
17. **Bulk work as jobs.** The bulk review actions and the bulk retry check each row, then run as a job, so a web request stays short.
18. **The review table.** The Review page shows its items in a `frappe.DataTable` with an action column, checks for the bulk actions, a pager, and an empty state with an action. The API log link of the Sync Monitor opens the calls of the minutes around the last sync, because a CDC read carries no document.
19. **Tests and the after-commit cursor.** `finish_run` writes the cursor at once when `frappe.flags.in_test` is set, because the test transaction never commits. A test checks that outside tests the write waits for the commit.
20. **What is material.** Only the top-level fields that links and balances change are left out of the hash. A line keeps its `LinkedTxn`, so a payment that moves to another invoice is an edit.
21. **Payments of a row's own documents.** An invoice counts as paid only by a payment that is not one of the row's own documents. A paid purchase (`is_paid`), a POS invoice, and the payment of a sales receipt do not count, so their edits, voids, and deletes apply. Each document loads just before its cancel, because the cancel of a payment changes its invoice.
22. **Opening items in the review actions.** "Try again" refuses an opening item; "Post as Journal Entry" posts it against the temporary opening account, except opening stock, which needs a Stock Reconciliation. An action on a master record (an opening stock item) gets its own row under the entity "Opening", so the master row stays.
23. **The lock and the commit.** A job frees the lock after its commit (or rollback), in one atomic compare-and-delete, so the next job sees committed rows. The bulk retry waits up to 5 minutes for a running poll; when the lock stays held, a comment on the connection says that the retry did not run.
24. **Opening records in review.** A change of a record dated on or before the opening date, or a new one, goes to review with its amounts. An open item of another kind keeps its category and amounts and gets the QBO version (token and material hash), so "Ignore" takes that version and a later payment is not an edit.
25. **Cut-off CDC reads.** A response of 1,000 objects is cut off, so each entity is read again on its own from its own newest time.
26. **The first poll with no history.** Without a history start date, the opening date is the cutover date and nothing after it was read. So the first poll reads each transaction dated after the opening date (`opening_jobs.future_mark`); with a history import, it reads after the day of that import (D5, D6).
27. **Bulk "Try again".** The bulk job holds the sync lock of each connection for all its items and passes the token on, because the lock is freed only after the job's commit.
28. **The version of an edit in review.** Each edit in review keeps its QBO version (token and material hash), and an update of an open item keeps the old keys of its detail. A delete of an opening invoice goes to review, because it changes an opening balance. `POStatus` is not material: QBO closes a purchase order when a bill is made from it. An item of an opening-period record keeps its QBO date and is marked, so "Try again" refuses it.
29. **Opening invoices on delete.** The delete rule reads the opening flag of the document (`is_opening`), not a reason text, so "Ignore" or another language cannot change it. A second read of the same delete counts once.
30. **Inventory adjustments on the first poll.** The first poll after the migration reads the inventory adjustments through CDC too, 30 days back at most, and its run keeps a warning for the days before that, as the history import does.
31. **Review details.** An update of an open item carries over only the QBO version (token and material hash); other old keys would be stale. An open item that becomes an opening-period item gets the opening mark, and the amounts of the new version when the record has no live document.
32. **The CDC window on the first poll.** The CDC read of the inventory adjustments starts 29 days before today, whatever the mark is, and has no upper date. So it keeps an adjustment dated after today. A warning names the adjustments that QBO changed before the look-back.
33. **Opening documents.** A document is an opening document when it has `is_opening` = Yes, of any doctype (also an opening Journal Entry from "Post as Journal Entry"). Its edit always goes to review, also when edits are not held, and its delete always updates the open item of the record.

## Earlier tests that changed (rule 4)

- `HistoryTestCase.setUp` keeps its replay transport on `self.transport`, so a test can add a response to it.
- The history read stops at today (`TxnDate <= today`), so the history fixture was recorded again with the new query.

## VERIFY results

- CDC returns the masters whose balances changed (Account, Customer, Vendor) with the transactions that changed them.
- A delete shows in CDC as `{"status": "Deleted", "Id": ...}` (recorded: invoice 167).

## Known limits

- The merge of ERPNext documents is manual (SPEC 7.4).
- The webhook only signals a poll. A connection with no verifier token still syncs through the poll.
- The conflict rule (D17) comes with two-way sync in phase 7, because one-way sync has no ERPNext change to conflict with.
