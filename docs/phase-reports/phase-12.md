# Phase 12 report: document status and the sync page

Result: **PASS**. The code review verdict is **Approve with follow-up** (round 4: 0 blockers, 4 issues). All four sandbox regions had a token, so no scenario is blocked.

## Follow-up items of phase 11

| Item | Status |
|---|---|
| 1. The opening balance account field has the Link style, with no dropdown arrow. | Reason: it is the standard Frappe Link control, which searches the accounts as the user types. A Select would need the full list of accounts. |
| 2. Amounts on Go live show as "$ 900.00". | Reason: this is the standard currency format of ERPNext on this site (`format_currency`). |
| 3. The step bar of a finished company fills only up to the open step. | Reason: the bar shows where the user is; each step caption is clickable, which P11-S15 checks. |
| 4. `deduplicate=True` with a unique job id. | Reason: the convention audit requires `deduplicate` on each enqueue. A change of the audit rule is for the owner. In this phase the retry job ids are stable (per row, or per set of rows), so `deduplicate` works there. |
| 5. The entity name in the R1 reason is not translated. | Reason: it is a QuickBooks API name, and `_()` on a variable hides the text from the translation scan. |

## What the phase built

- **The QuickBooks row on documents** (`public/js/qbo_form_badge.js`, `api/document_sync.py`, W10):
  - One sidebar row after `.sidebar-meta-details` of the open form: the QuickBooks logo (20 px), the muted caption "QuickBooks", and a badge.
  - The statuses: Synced (green), Queued (blue), Failed (red), In review (amber), Conflict (red), Excluded (gray), Submit to sync (amber, a draft in Two-way Sync), Cancelled (gray), and Failed to cancel (red, a void that QuickBooks refused).
  - No row shows when the company has no connection, or when the connection is in Migrate mode.
  - The hover card (bottom, end, 200 ms, 150 ms) gives the reason or "Synced {time}", and one link: "Open the review item" for a row in review (with read permission on it), else "Open in QuickBooks".
  - The "QuickBooks" toolbar group keeps Retry and View Log. Retry queues a job.
  - The QuickBooks section of the form stays folded; the row shows the status.
- **Realtime:** the `on_change` of QuickBooks Record Map sends `qbo_document_sync_update` to the room of each document of the row, after the commit, when the status or the reason changes. A row with no document, a migration, and a connection in Not Started or Migrate mode send nothing. The form repaints its row.
- **The sync page "QuickBooks Sync"** (route unchanged, W8):
  - The head: "Checked {time}", Check again, and Export (also in the page menu, for phones).
  - Alerts only when sync is paused (with Resume), when the last check failed (with Reconnect when the token was refused), or when the call budget is above 90 %.
  - Filters: Company, From, To, Type (plain words), and Direction.
  - Stat cards in four groups (All; Needs you; In progress; Done). A click on a card opens its tab. The tabs: All, Failed, In review (with Conflict), Queued, Synced, Excluded.
  - The table: Date, Document (the file name of an attachment; "{type} #{id} in QuickBooks" for a record with no ERPNext document), Type, Direction (→ QB / ← QB), Amount, and Status with a hover card (the reason, "Activity log", and "Open in QuickBooks").
  - Paging: 20, 50, or 100 rows with page numbers. "Retry selected" on the Failed and All tabs.
  - A read every 30 seconds while the page is visible. The table stays while rows are ticked.
  - The Entity, QuickBooks ID, Reason, and API log columns, the budget meter, and the "Last poll" card are gone.
- **Server:** `engine/monitor.py` (tabs, groups, filters, one grouped count, alerts); `engine/monitor_types.py` (plain words, amounts, file names); new indexes on the second document of a record map row and on the record map of a review item.

## Scenarios and tests

| ID | Tests |
|---|---|
| P12-S01 | `tests/test_phase12_sync.py`: `test_p12_s01_a_synced_invoice_shows_the_green_synced_row_after_the_meta_details`; the screen check (the row is after `.sidebar-meta-details`) |
| P12-S02 | `test_phase12_sync.py`: `test_p12_s02_a_draft_in_two_way_sync_shows_submit_to_sync_and_migrate_mode_shows_nothing` |
| P12-S03 | `test_phase12_sync.py`: `test_p12_s03_a_failed_document_shows_its_reason_and_retry_is_in_the_toolbar`, `test_p12_s03_retry_queues_one_job_and_the_review_link_needs_read`, `test_p12_s03_the_row_and_the_actions_check_permission` |
| P12-S04 | `test_phase12_sync.py`: `test_p12_s04_cancelled_and_failed_to_cancel`; `tests/test_phase12_outbound.py`: `test_p12_s04_a_real_cancel_with_a_failed_void_shows_failed_to_cancel`, `test_p12_s04_a_real_cancel_that_quickbooks_takes_shows_cancelled` |
| P12-S05 | `test_phase12_sync.py`: `test_p12_s05_a_status_change_publishes_the_realtime_update_of_the_document`, `test_p12_s05_no_event_in_migrate_mode`; the screen check (a row repaints from Failed to Synced with no reload) |
| P12-S06 | `test_phase12_sync.py`: `test_p12_s06_the_summary_gives_the_four_groups_and_a_card_selects_its_tab`; the screen check (a click on the Synced card opens its tab) |
| P12-S07 | `test_phase12_sync.py`: `test_p12_s07_the_type_column_uses_plain_words` |
| P12-S08 | `test_phase12_sync.py`: `test_p12_s08_the_direction_type_and_company_filters_run_on_the_server` |
| P12-S09 | `test_phase12_sync.py`: `test_p12_s09_paging_gives_20_50_or_100_rows` |
| P12-S10 | `test_phase12_sync.py`: `test_p12_s10_the_budget_alert_shows_only_above_90_and_paused_has_resume` |
| P12-S11 | `test_phase12_sync.py`: `test_p12_s11_the_status_hover_card_has_the_reason_the_log_link_and_open_in_quickbooks`; the screen check (the hover card of a failed row) |

Some tests also check strings in the JS files. The screen check is the proof of the browser behaviour.

## Gate output

```
Phase gate for phase 12
[PASS] 1 migrate
[PASS] 2 tests: 490 tests, 0 failures, 0 errors
[PASS] 2b TaxJar site tests: 3 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 185 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 15 files, 0 findings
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
PHASE 12 GATE: PASS
```

## Screen check

`scripts/screen_checks/phase_12.py QBC-0007`, as `qms-manager@example.com`, at 1400 × 900 and 390 × 844. The browser console had no error. QBC-0007 has no failed record and no draft, so the check sets one synced row to Failed, Queued, In review, or Excluded for a moment, and makes one draft copy of an invoice in Two-way Sync. At the end it puts each row and the mode back (One-way Sync) and deletes the draft.

| Screen | Screenshot (`docs/phase-reports/screens/phase-12/`) |
|---|---|
| The row: Synced, its hover card, Failed with its reason, Queued, In review, Excluded, and Submit to sync | `row-synced.png`, `row-synced-hover.png`, `row-failed-hover.png`, `row-queued.png`, `row-in-review.png`, `row-excluded.png`, `row-draft.png` |
| The sync page and each tab | `sync-page.png`, `sync-tab-all.png` to `sync-tab-excluded.png` |
| The status hover card; a failed row with Retry selected | `sync-status-hover.png`, `sync-failed-row.png` |
| The empty state | `sync-empty.png` |
| Sample states drawn by the real render functions: loading, the paused and budget alerts, the error state | `sync-loading.png`, `sync-alerts-sample.png`, `sync-error.png` |
| Mobile | `mobile-sync-page.png` |

## Code review

Each round had a fresh subagent with the `frappe-code-review` checklist. Rounds 1 and 2 read all of the phase code; rounds 3 and 4 read only the last fix.

| Round | Result | Main findings and fixes |
|---|---|---|
| 1 | 1 blocker, 6 issues, 10 nits | Blocker: the row went into the sidebar of a hidden form; now `frm.page.sidebar`. Issues: the page listener never got events (now a 30 s read); an event for each row of a migration (now skipped); no index for the second document; 8 COUNT queries (now one grouped query); weak tests; the retry wrote the reason with no event (now `db_set`). Nits fixed, apart from two with a reason: the date filters use the sync time, and `tests/screen_seed.py` stays in the app package, because `bench execute` needs a module path in the app. |
| 2 | 0 blockers, 5 issues, 9 nits | A random retry job id made `deduplicate` useless; the timed read dropped ticked rows; no index for the review item lookup; no real cancel test; no tests of the retry job and the review link. Fixed, with the nits. |
| 3 | 0 blockers, 6 issues, 6 nits | A stale table froze the page; the table did not refresh after Retry selected; the fold rule stayed on old sites; a slow token read; file names skipped the File permissions; a real cancel showed "Excluded". Fixed, with the nits. |
| 4 | 0 blockers, 4 issues, 5 nits | The verdict is **Approve with follow-up** (SPEC 12: after round 4 with 0 blockers). The findings are fixed (below, "Changes after round 4"). |

### Changes after round 4

No review round read these changes, because the limit of rounds has passed (SPEC 12). The gate and the screen check ran after them.

- The error state of the sync page shows a plain sentence when the call gives no message, and it clears the alerts.
- The Reconnect flag reads the live status of the connection state row.
- The real cancel test asserts that the row is Excluded (the void reached QuickBooks).
- A cancelled document says "Cancelled in ERPNext only." when the connection does not send the cancel (not Two-way Sync).
- After "Retry selected", the page reads again; a missing table is no error.
- One text for a record with no QuickBooks number; `sha256` for the bulk retry job id; one page-size constant.

### Gate fixes

The first full gate run of this phase found five tests and four semgrep findings. Corrected:
- `docs/messages.md` has a row for "No Record".
- `tests/test_sync_jobs.py`: the poll alert says "The last check of QuickBooks failed", and the budget alert shows above 90 % (P12-S10), so the test uses 95 % (rule 4: the alert rule changed by the SPEC; the assertion is as strict).
- `tests/test_phase11_go_live.py`: the icon name is `circle-alert` (the old name is not in the icon set, so the error state showed an empty circle).
- `engine/retry.py` writes the reason through the document only when the row exists (`test_phase9_followup` uses a row name that is not in the database).
- `tests/screen_seed.py` does not commit; `bench execute` commits at its end. `api/document_sync.py` keeps the result of `has_permission` in a variable (semgrep rule `unchecked-frappe-permission-call`).

### UX review

Each code round after the first build also had a fresh UX subagent with the screenshots, the wireframes, and the reference screenshots.

| Round | Result | Main findings and fixes |
|---|---|---|
| 1 | 1 blocker, 6 issues, 7 nits | Blocker: the alert of the failed check had no action (now Reconnect when the token was refused; Resume when paused). Issues: missing row states and page states (now captured); hash names of attachments (now the file name); the actions hidden on mobile (now also in the page menu). Nits: colored numbers, tab dividers, "Activity log", spacing. |
| 2 | 0 blockers, 3 issues, 12 nits | The error state had no message and an empty icon; "Open in QuickBooks" as a document name; the checkbox column only on some tabs. Fixed, with the simple nits (hover card side, "Nothing failed", shorter direction labels, the budget text). |

## Design choices (rule 7)

1. **The page refresh.** The sync page reads again every 30 seconds while visible. A realtime room of all record map rows would send one event for each row of a poll; the form gets the realtime event for its own document.
2. **Conflict with In review.** A conflict needs the user's decision on the Review page, as a review item does, so the "In review" tab and card include it.
3. **Cancelled.** A void that QuickBooks took makes the row Excluded; a cancel in One-way Sync leaves the row Synced. Both show "Cancelled", with a sentence that says where.
4. **Failed to cancel.** Only a row that waits with the pending operation "cancel" shows it.
5. **The amount** comes from the document (grand total, paid amount, or total debit), read with the user's permission; a row with no readable document has no amount.
6. **Retry** from the form and from the page runs as a job. The job id is stable for the row (or the set of rows), so a second click joins it.

## Earlier tests that changed (rule 4)

- `tests/test_phase10_perf.py`: the page sizes are 20, 50, and 100 (W8), so the test reads the largest page (100 rows) in under 1 second. Before, it read 50 rows. The check is stricter.
- `tests/test_sync_jobs.py`: the new alert text, and the budget alert above 90 % (P12-S10).
- `tests/test_phase11_go_live.py`: the icon name `circle-alert`.

## Gate script

No change to `scripts/phase_gate.py` or `scripts/audit_conventions.py`.

## VERIFY results

None in this phase.

## Known limits

- The From and To filters use the time of the last sync; a row that never synced is not in a date range.
- The sample states in the screen check use sample data, not a live run of each state.
- A row with a status change from a direct SQL write (no document) sends no realtime event; the app writes the status through the document.

## Owner questions

1. **Components with minimal CSS:** the grouped strip of the stat cards (a small heading over each group of `frappe.ui.stat_cards`), and the tab dividers. The component explorer has no grouped strip.
2. **The convention audit and `deduplicate`.** The audit requires `deduplicate=True` on each enqueue, also where the job id is unique. Confirm, or relax the rule.

## Follow-up

Phase 13 corrects these at its start.

1. **UX (round 2, nit).** The stat cards are separate cards; the reference uses one flat strip with centred numbers.
2. **UX (round 2, nit).** On mobile, the filters fill the first screen; a "Filters" button could fold them.
3. **UX (round 2, nit).** "Retry selected" stays an outline button while rows are ticked.
4. **UX (round 2, nit).** The loading state shows one large skeleton, not skeleton rows.
5. **UX (round 1, nit).** The failed hover card has no Retry link; Retry is in the toolbar group.
