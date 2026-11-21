# Phase 4 report: Migrate opening balances

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve** (round 5: 0 blockers, 2 issues). The open items are under "Follow-up".

## Phase 3 follow-up items (corrected first)

| Item | Correction | Test |
|---|---|---|
| A rate account that a run linked got the raw QBO name back on update | A linked account keeps its stored name. Only a new account gets a free name. | `test_p3_s07_a_free_named_rate_account_keeps_its_name_on_update` |
| Resuming by cursor assumed a stable order | Each entity is sorted by QBO Id before its own sort. | `test_p3_s10_slices_skip_current_records_and_finished_entities` (unchanged, still passes) |
| The lock was freed and "done" was published before the commit | `release_after_commit` runs both in `frappe.db.after_commit`. | (behaviour on commit) |
| A later slice overwrote the lock of another chain | A slice refreshes the lock only when it still holds its own chain id. | (code path) |
| No tests for the term and tax rate name branches | Tests added. | `test_p3_s08_path_two_term_gets_a_free_name`, `test_p3_s07_a_free_named_rate_account_keeps_its_name_on_update` |
| The tax mapping step ran in the web request | It runs as a job on the long queue under the lock of the connection. The page polls until it ends. | `test_p3_s09_the_tax_step_runs_as_a_job_under_the_chain_lock` |
| An accepted Item pair did not get the company Item Default | An accepted pair is stored with an empty sync token. The next masters run visits it once and calls the entity's `link_pair`, which for an item sets only this company's Item Default. | `test_p3_s08_an_accepted_item_pair_gets_the_company_default_only` |
| A raw IntegrityError for a pair whose document is held | `find_pairs` and `still_valid` leave out a document that another row of the connection holds. | (match rule) |
| A run killed by the job timeout stayed Running | The Migrate step shows "A run stopped before its end. Use Migrate masters to resume it." | (page) |
| A tax template with the same title was reused without a row check | A template is reused only when its rows are the same. Otherwise the code gets a new template with a free title. | `test_p3_s07_a_template_with_other_rows_is_not_reused` |
| Terms ignore `DueNextMonthDays` and `Active` | Not corrected, with a reason: ERPNext's Payment Terms Template has no field for a "due next month" day and no disabled flag. A DATE_DRIVEN term keeps its day of the month. | — |
| Tax rate accounts are Liability only | Not corrected in phase 4, with a reason: purchase (input) tax accounts belong to the GB, CA, and AU modules of phase 8. | — |

## Owner instruction during the phase: report basis

The owner added a rule during round 2: each report call sends `accounting_method=Accrual`, and the client raises an error when the header `ReportBasis` is not "Accrual". SPEC section 5.7 now holds the rule.

- `QuickBooksClient.report` adds `accounting_method=Accrual` to each call, over any value of the caller. `check_report_basis` raises `QuickBooksReportBasisError` for any other basis.
- A live probe on the US sandbox found that only TrialBalance sends `ReportBasis`. InventoryValuationSummary, AgedReceivableDetail, and AgedPayableDetail send none, with `Accrual` or with `Cash`, because these reports have no basis. For these three reports only, a header with no `ReportBasis` is accepted. A TrialBalance with no `ReportBasis` raises the error. SPEC 5.7 records this fact.
- The recorder scenario `report_cash_basis` holds a real TrialBalance response with `ReportBasis` "Cash" (US). The `opening` scenario was recorded again in the four regions with the new parameter.
- Tests in `tests/test_report_basis.py`: `test_a_cash_basis_response_raises_an_error`, `test_each_report_call_sends_accrual`, `test_a_report_with_no_basis_is_accepted_only_where_qbo_sends_none`.

## Scenarios and tests

| ID | Test |
|---|---|
| P4-S01 | `tests/test_opening.py`: `test_p4_s01_balance_sheet_accounts_equal_the_trial_balance` |
| P4-S02 | `tests/test_opening.py`: `test_p4_s02_income_and_expense_accounts_hold_the_year_to_date` |
| P4-S03 | `tests/test_opening.py`: `test_p4_s03_each_open_invoice_and_bill_is_an_opening_invoice`. `tests/test_opening_cases.py`: `test_p4_s03_an_invoice_not_open_on_the_opening_date_is_not_an_opening_invoice`, `test_p4_s03_an_invoice_paid_after_the_opening_date_keeps_its_balance_on_that_date`. `tests/test_reconcile_step.py`: `test_p4_s03_a_quickbooks_manager_job_makes_opening_invoices` |
| P4-S04 | `tests/test_opening.py`: `test_p4_s04_a_part_paid_invoice_is_reduced_to_its_balance`. `tests/test_opening_cases.py`: `test_p4_s04_an_invoice_with_cents_keeps_its_exact_balance` |
| P4-S05 | `tests/test_opening_cases.py`: `test_p4_s05_unapplied_payment_and_open_credit_become_advances`, `test_p4_s05_a_journal_entry_on_the_receivable_is_posted_with_its_party` |
| P4-S06 | `tests/test_opening_cases.py`: `test_p4_s06_employee_balance_becomes_an_opening_entry_with_the_employee`. `tests/test_opening_review.py`: `test_p4_s06_an_employee_balance_on_an_account_with_no_type_posts_with_the_employee` |
| P4-S07 | `tests/test_opening_cases.py`: `test_p4_s07_a_foreign_currency_invoice_keeps_its_currency_and_rate`, `test_p4_s07_a_multi_currency_aging_row_uses_its_foreign_balance`. `tests/test_report_basis.py`: `test_p4_s07_a_recorded_gb_invoice_in_usd_opens_at_its_usd_balance` |
| P4-S08 | `tests/test_opening.py`: `test_p4_s08_stock_reconciliation_sets_quantity_and_rate`. `tests/test_opening_review.py`: `test_p4_s08_a_stock_row_that_cannot_post_goes_to_review` |
| P4-S09 | `tests/test_opening.py`: `test_p4_s09_the_temporary_opening_account_is_zero` |
| P4-S10 | `tests/test_opening.py`: `test_p4_s10_checks_r2_r3_r4_pass_on_the_recorded_us_data`. `tests/test_reconcile_step.py`: `test_p4_s10_the_report_shows_each_check_with_pass`, `test_p4_s10_the_step_state_has_the_result_and_the_opening_runs` |
| P4-S11 | `tests/test_opening.py`: `test_p4_s11_one_wrong_balance_fails_and_names_the_account` |
| P4-S12 | `tests/test_opening.py`: `test_p4_s12_a_second_run_creates_no_document`. `tests/test_opening_cases.py`: the P4-S05 test runs the party step twice, and `test_p4_s12_a_record_that_cannot_post_goes_to_review_with_its_amount`. `tests/test_reconcile_step.py`: `test_p4_s12_every_opening_step_runs_as_a_quickbooks_manager`. `tests/test_masters_followup.py`: `test_p3_s10_a_later_slice_refreshes_only_its_own_chain`. `tests/test_opening_review.py`: `test_p4_s12_a_bill_in_review_has_the_payable_sign`, `test_p4_s12_a_record_in_review_does_not_end_a_slice_early`, `test_p4_s12_a_party_row_in_review_is_skipped_later`, `test_p4_s12_r6_a_second_run_creates_nothing_and_changes_nothing` |
| P4-S13 | `tests/test_opening.py`: `test_p4_s13_sync_mode_only_after_a_pass`. `tests/test_reconcile_step.py`: `test_p4_s13_opening_and_reconciliation_need_the_earlier_steps` |

The US sandbox has no unapplied payment, no open credit, no employee balance on a party account, and no foreign currency invoice. The P4-S05, P4-S06, and P4-S07 tests add such records by hand, in the shape of QBO records. Their docstrings say so.

## What the phase built

- `api/reports.py`: the report reader (TrialBalance, InventoryValuationSummary, AgedReceivableDetail, AgedPayableDetail).
- `api/query.py`: `select_where` and `query_where` for transaction queries.
- `migrate/opening_data.py`: the QBO data of the opening steps. The recorder reads the same (scenario `opening`, recorded for US, GB, CA, and AU with the opening date 2026-10-31).
- `migrate/opening_ledger.py` (step 5), `migrate/opening_invoices.py` (step 6), `migrate/opening_parties.py` (steps 6 and 7: the other open party rows, and the employee balances), `migrate/opening_stock.py` (step 8), `migrate/opening.py` (the steps in sequence).
- `reconcile/checks.py` (R2 to R6), `reconcile/run.py` (the SPEC 10 command), `reconcile/gate.py` (gate step 7).
- `migrate/opening_jobs.py`: the opening job and the reconciliation job under the lock of the connection.
- The Script Report "QuickBooks Reconciliation" with the filters connection, as-of date, and check, and a PASS or FAIL summary for each check. The sidebar has it under Reports.
- The wizard: an "Opening balances" card in the Migrate step, and the Reconcile step (`public/js/quickbooks_setup/steps_reconcile.js`).
- `engine/review.py`: a record that cannot post goes to a QuickBooks Review Item with its party and amount (D19).
- `mappers/masters/account.ledger_for`: the ledger account of a QBO parent account's own balance.

## Gate output

The last run of `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 4 --save` (also in `docs/phase-reports/phase-4-gate.txt`):

```
Phase gate for phase 4
[PASS] 1 migrate
[PASS] 2 tests: 189 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 50 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 45 files, 0 findings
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
PHASE 4 GATE: PASS
```

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds. A blocker always needs a fix and a new round, so round 4 (1 blocker) had a round 5.

### Round 1

Reviewer: a fresh subagent. Scope: all of the phase 4 code. Result: **Request changes** (3 blockers, 7 issues, 6 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A masters chain stops after slice 0: the lock is a raw string and `get_value` unpickles it. | `jobs.take_lock` sets the pickled value and its expiry in one Redis pipeline, for the masters, tax, and opening jobs. Test: `test_p3_s10_a_later_slice_refreshes_only_its_own_chain`. |
| B2 | Open invoices and credits come from today's balances, not the balances on the opening date. | The opening data reads the aged receivable and payable detail reports as of the opening date (design choice 7). Test: `test_p4_s03_an_invoice_paid_after_the_opening_date_keeps_its_balance_on_that_date`. |
| B3 | Journal entry lines on A/R and A/P, bill payments, and checks to A/P are never posted. R3 compares against the posted records. | Each other open row of the aged reports becomes an opening Journal Entry with its party (design choice 8). R3 compares with the aged reports. Test: `test_p4_s05_a_journal_entry_on_the_receivable_is_posted_with_its_party`. |
| I1 | `migration_complete` commits before the opening documents. | The flag is set in `after_commit` of the last opening job, and the reconciliation flags after the commit of their job (design choice 16). |
| I2 | A PASS from the opening job does not set `reconciled`, because of the job's read snapshot. | The reconciliation is a new job after the opening commits, so it reads the new flag. The live check shows `reconciled` = 1 after the chain. |
| I3 | A Stock Reconciliation over 100 rows is submitted later by ERPNext, and a draft counts as done. | The worker calls `_submit()` for the Stock Reconciliation. `existing()` counts only submitted documents. |
| I4 | Rounded totals, auto-added taxes, and rate precision change the opening invoice total. | `disable_rounded_total`, `dont_auto_add_taxes`, and the adjustment from ERPNext's own draft totals (design choice 17). Test: `test_p4_s04_an_invoice_with_cents_keeps_its_exact_balance`. |
| I5 | R5 has no tolerance for the stock difference. | R5 uses the stock tolerance (design choice 18). |
| I6 | The whole opening runs in one transaction. | A chain of jobs with slices of 200 (design choice 16). |
| I7 | One bad record stops the whole opening. | The record goes to review with its amount, and the checks subtract it (design choice 15). A disabled item posts its line without the item. Test: `test_p4_s12_a_record_that_cannot_post_goes_to_review_with_its_amount`. |
| N1 | Payments and credits were read across all history. | The query is gone: the aged reports give the open rows. |
| N2 | `setnx` and `expire` were two steps. | One pipeline (B1). |
| N3 | The disabled opening button had no tooltip for a running job. | It has the tooltip "A migration job is running." |
| N4 | No index on `qbo_connection` and `qbo_id`. | Both custom fields have `search_index`. |
| N5 | Two check labels were not translated. | Both use `_()`. |
| N6 | The QBO number was not the name. `OpeningContext.precision` was not used. | The number is the name when free. The attribute is gone. |

### Round 2

Reviewer: a fresh subagent. Scope: all of the phase 4 code. Result: **Request changes** (4 blockers, 6 issues, 6 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | Foreign currency open items post the home amount as the invoice currency amount. The checks compare account currency balances with QBO home amounts. | `opening_base.amounts` gives the home amount, the foreign amount, and the rate (design choice 21). The aged report reader maps the foreign columns. R2 and R3 use `in_account_currency=False`. Party lines on a foreign account carry the rate. The P4-S07 row now holds the home amount. Tests: `test_p4_s07_a_multi_currency_aging_row_uses_its_foreign_balance`, `test_p4_s07_a_recorded_gb_invoice_in_usd_opens_at_its_usd_balance`. |
| B2 | A record in review ends a slice early, so the rest of the step never posts. Failed party rows have no marker. | A step sets `ctx.more` from the handled count. A party row that fails is held In Review in the record map and skipped later. Tests: `test_p4_s12_a_record_in_review_does_not_end_a_slice_early`, `test_p4_s12_a_party_row_in_review_is_skipped_later`. |
| B3 | A bill in review has the wrong sign. | The review amount is `sign * open_balance` for invoices and bills. Test: `test_p4_s12_a_bill_in_review_has_the_payable_sign`. |
| B4 | The reconciliation fails for a QuickBooks Manager: `get_balance_on` reads the party. | The role reads Customer, Supplier, and Employee. The manager test runs the reconciliation as the manager. |
| I1 | D12 takes only receivable and payable accounts, where QBO has no employee lines. Employee posting has no savepoint. | Design choice 9, with a savepoint and review for each employee entry. Test: `test_p4_s06_an_employee_balance_on_an_account_with_no_type_posts_with_the_employee`. |
| I2 | The opening chain lock is not refreshed or checked, and the documents have no unique key. | A chain id in the lock, refreshed by each job. A record map row with a unique index for each opening document (design choice 16). |
| I3 | Each slice inserts a Sync Run, earlier ones stay Running, and the card shows the last count. | One run for each step, with the counts added up. |
| I4 | One bad stock row fails the stock step. | Design choice 20. Test: `test_p4_s08_a_stock_row_that_cannot_post_goes_to_review`. |
| I5 | The role grant copies standard permissions into Custom DocPerm, and uninstall leaves the copy. | Design choice 11. |
| I6 | R6 is not built. | Design choice 19. Test: `test_p4_s12_r6_a_second_run_creates_nothing_and_changes_nothing`. The report filter and the screen check show R6. |
| N1 | The `existing()` docstring said "submitted or draft". | Corrected. |
| N2 | The aged report reader mapped only "Num". | It maps "No." and "#" too. |
| N3 | The empty Reconcile state had no action. | It has "Run reconciliation" when the migration is complete. |
| N4 | The opening card translated a variable. | Fixed labels for each step. |
| N5 | Any failure showed as "Tax Codes Not Loaded". | The mapping step shows only a failure of the tax job (`tax_failure`). `last_failure` also sees the failed opening step runs. |
| N6 | R2 did not show ERPNext accounts outside the trial balance, and had no tolerance for cost of goods sold. | Design choice 18. |

### Round 3

Reviewer: a fresh subagent. Scope: only the round 2 fix and the report basis change. Result: **Request changes** (1 blocker, 4 issues, 3 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | Two aged report rows of one QBO transaction (two customers on one journal entry) share one key, so the second row is dropped. | The key has the party and a sequence number, and the review item uses the key (design choice 8). Test: `test_p4_s05_two_party_rows_of_one_transaction_both_post`. |
| I1 | An employee amount on a QBO parent account is counted two times: the ledger child did not exist when the employee map was built. | `employee_balances` calls `ledger_for` with create on, the same as the ledger step. |
| I2 | One employee on two accounts keeps only one review item. | The review item uses the opening key. Test: `test_p4_s06_one_employee_on_two_accounts_keeps_two_review_items`. |
| I3 | R4 fails for two QBO items that share one ERPNext item. | R4 adds the QBO rows of one ERPNext item together. Test: `test_p4_s08_two_qbo_items_on_one_erpnext_item_compare_as_one_row`. |
| I4 | A review amount of a party that is not migrated cannot be subtracted. | `opening_base.review_detail` stores the account and the party label. Test: `test_p4_s12_a_party_that_is_not_migrated_is_subtracted_in_r3`. |
| N1 | The role reads Employee, which nothing needs. | The right is gone, and migrate removes it from a site that has it. Test: `test_p4_s06_a_quickbooks_manager_posts_an_employee_balance`. |
| N2 | A chain that loses its lock stops with no failure record. | `opening_jobs.lost_lock` fails the open runs with a reason. |
| N3 | A later match or R1 hid a tax job failure. | `tax_failure` clears only on a later `masters:TaxCode` run. |

### Round 4

Reviewer: a fresh subagent. Scope: only the round 3 fix. Result: **Request changes** (1 blocker, 1 issue, 6 nits). SPEC 12 says that a blocker always needs a fix and a new round, so round 5 follows, although the limit is 4 rounds. A blocker always needs a fix and a new round, so round 4 (1 blocker) had a round 5.

| # | Finding | Fix |
|---|---|---|
| B1 | The clean-up in `make_read_permissions` deletes every QuickBooks Manager row outside `READ_DOCTYPES`, also on the app's own doctypes after an admin customized them. | The clean-up acts only on `RETIRED_DOCTYPES` (Employee). Test: `test_p4_s12_the_role_clean_up_keeps_rows_that_the_app_did_not_retire`. |
| I1 | `lost_lock` can fail the open runs of a newer chain. | It fails the runs only when no chain holds the lock. Test: `test_p4_s12_a_chain_that_lost_its_lock_fails_its_runs_only_when_the_lock_is_free`. |
| N1 | The R3 key of a party that is not migrated was translated, so two languages give two keys. | `opening_base.unmapped_party_key` gives one key with no translation, in the job and in the check. |
| N2 | The employee key holds the full account name and can pass 140 characters. | The key has a 12-character hash of the account. |
| N3 | The sequence number depends on the report order. | The key has the amount, and the limit is in design choice 8. |
| N4 | `masters:TaxCode` in the general list hides an opening failure. | The general list is R1, match, and reconcile. Test: `test_p3_s04_only_a_later_tax_code_load_clears_a_tax_failure`. |
| N5 | No test showed that migrate removes the Employee right. | The B1 test seeds the row and checks that it is gone. |
| N6 | No test made the sequence number. | `test_p4_s05_two_rows_of_one_transaction_for_one_party_both_post`. |

### Round 5

Reviewer: a fresh subagent. Scope: only the round 4 fix. Result: **Approve** (0 blockers, 2 issues, 4 nits). The fixes of round 4 hold.

### Follow-up

These items are open. Phase 5 corrects them first.

1. **Issue (round 5 I1).** `migrate/opening_parties.py` `run`: the party key holds the open amount. If a QBO edit changes that amount between two runs, the second run posts the row again. Take the amount out of the key, and give sequence numbers in a fixed sort within one transaction and party.
2. **Issue (round 5 I2).** `migrate/jobs.py` `JOB_STEPS`: a tax failure that a later tax load fixed still shows on the Migrate and Reconcile steps. Take "tax" out of the general list, because the Mapping step shows `tax_failure`.
3. **Nit (round 5 N1).** `setup/roles.py`: the Employee clean-up runs on each migrate. Move it to a one-time patch.
4. **Nit (round 5 N2).** `migrate/opening_jobs.py` `lost_lock`: when the lock is free and no run is open, `fail_runs` stores a new Failed run. Do nothing in that case.
5. **Nit (round 5 N3).** `migrate/opening_parties.py`: make the key comment one clear rule, and keep the line within 110 characters.
6. **Nit (round 5 N4).** `tests/test_opening_review.py`: add the branch where the app made the Employee copy, and the case "lock free, no open runs".

## Screen check

Script: `scripts/screen_checks/phase_4.py` (run with `QMS_SCREEN_PASSWORD` in the environment). User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none. The check ran on the live US sandbox connection `QBC-0007` with the opening date 2026-10-31. The jobs ran in the site worker.

| Screen | Action | Screenshot |
|---|---|---|
| Migrate, Opening balances card | Open the Migrate step after check R1 passed | `01-migrate-opening-card.png` |
| Migrate, opening done | "Migrate opening balances": the steps ran, the migration is complete | `02-migrate-opening-done.png` |
| Reconcile | "Run reconciliation": R1 to R6 PASS | `03-reconcile-pass.png` |
| QuickBooks Reconciliation report | Open the report for the connection | `04-reconciliation-report.png` |

All screenshot paths are under `docs/phase-reports/screens/phase-4/`.

The live check found two faults that the tests on the recorded data could not see:

1. **Permissions inside ERPNext.** The first opening job failed with PermissionError: ERPNext checks the user's Item permission while it fills an invoice, and a QuickBooks Manager had none. The role now has the few rights that ERPNext checks inside (design choice 11). Tests: `test_p4_s03_a_quickbooks_manager_job_makes_opening_invoices`, `test_p4_s12_every_opening_step_runs_as_a_quickbooks_manager`.
2. **The stock account.** Check R2 failed for the QBO "Inventory Asset" account: the dev company had been mapped before the account mapper set the company stock default, so the Stock Reconciliation posted to "Stock In Hand". On path 1 the stock step now sets the warehouse account to the mapped QBO stock account before it posts. The old dev Stock Reconciliation was cancelled, and the next run passed.

## Design choices (rule 7)

1. **Recorded opening date.** The recordings use the opening date 2026-10-31 and the year start 2026-01-01. The sandbox stock starts in October, so an earlier date has no stock, and all open invoices are dated before it. Test connections use the same dates, so a replay matches the recorded statements.
2. **Two ledger entries.** Balance sheet accounts go into one opening Journal Entry. Income and expense accounts go into one ordinary Journal Entry on the opening date, because ERPNext refuses them in an opening entry. The trial balance starts at the fiscal year start, so these hold the year to date (D7). Earlier years are in the QBO retained earnings line.
3. **Accounts left out of the ledger.** Receivable, payable, and stock accounts come from the invoice, party, and stock steps. ERPNext needs a party on a receivable or payable line.
4. **A QBO parent's own balance.** A QBO parent account can hold a balance. Its ERPNext group takes no posting, so the balance goes to one ledger child, "<name> (QuickBooks own)". Check R2 compares that child.
5. **Opening invoices.** Each line posts to the temporary opening account and the invoice does not update stock (D10). When the QBO balance is larger than the item lines (the tax), a balance line adds the difference. When it is smaller (a part payment), a discount on the grand total reduces it, because ERPNext refuses negative rates. A repeated item gets its QBO line number in the description, because ERPNext refuses two rows with the same item and description. The app changes no site setting.
6. **Fractional quantities.** Items that the app creates use the UOM "QuickBooks Unit", which accepts fractions. A shared item with a whole-number UOM ("Nos") gets quantity 1 at the line amount, and the description keeps the QBO quantity and rate.
7. **Balances on the opening date.** The open receivables and payables come from the QBO aged receivable and payable detail reports as of the opening date. Each row has its open balance on that date. So an invoice that was open on the opening date and paid later keeps its balance on that date (SPEC 7.5), and a document made after the date is not in the report (D6). The invoices and bills of the rows are read by id for their lines. Check R3 compares each party with the same reports.
8. **Other open party rows.** The key of a row has the transaction type and id, the party, and the amount, because one QBO journal entry or deposit can give rows for many parties. Only two rows with the same transaction, party, and amount get a sequence number. Limit: if one of two such equal rows is paid between two runs, the second run can see the other row as posted. The employee key has a short hash of the account name, because the key is a Data field. The review item uses the same key. Each other row of the aged reports (a payment, a credit memo, a journal entry, a bill payment, a check, a vendor credit) becomes an opening Journal Entry with the party on its receivable or payable account. A credit on the receivable or a debit on the payable has `is_advance` = Yes (D11).
9. **Employee balances.** QBO journal entry lines with an Employee entity, up to the opening date, become opening Journal Entries with the Employee party (D12). ERPNext accepts a party on an account with no account type and on receivable, payable, and equity accounts, so this applies to those balance sheet accounts (for example an employee advance on an Other Current Asset account). The ledger step subtracts the same amounts from those accounts. Employee amounts on other account types (bank, credit card) stay in the ledger entry without a party.
10. **Stock.** The Stock Reconciliation posts to the company stock account. The account mapper sets the company receivable, payable, and stock defaults to the mapped QBO accounts (path 1), so check R2 compares the QBO inventory asset account.
11. **The role reads what ERPNext checks inside.** A job runs as the user who started it, and its writes set `ignore_permissions`. ERPNext still checks the user's own permissions deep inside some documents, with no bypass: `get_item_details` reads the Item and the Account, and the opening Stock Reconciliation needs write on its own doctype. The install and migrate hooks give the QuickBooks Manager role these rights only (`setup/roles.READ_DOCTYPES`: read on Item, Account, Customer, and Supplier, and read and write on Stock Reconciliation), and uninstall removes them. Frappe copies all standard permission rows of a doctype into Custom DocPerm on its first custom row. The app keeps the names of the doctypes where it caused that copy, and uninstall removes the copy while it still equals the standard rows. Migrate removes only the rights of `RETIRED_DOCTYPES` (Employee, given by an earlier version), so the role's other rows stay. Write on Stock Reconciliation is for all companies, because ERPNext checks the doctype right with no document; the role is for the people who run the migration. A first version ran the job body as Administrator, but the Frappe semgrep rules refuse `frappe.set_user` in app code, and a role right is the narrower grant.
12. **Reconciliation result.** The full result is a Sync Run of the type Reconciliation. The connection keeps PASS or FAIL and the time. A PASS after a complete migration sets `reconciled`, which D2 needs for a sync mode. These flags are written on the side connection, so a job that read the connection row earlier never meets MariaDB error 1020.
13. **The report.** The Script Report shows the stored result of the last reconciliation up to the as-of date. A new reconciliation runs as a job from the Reconcile step or with the SPEC 10 command.
14. **Gate step 7.** `reconcile/gate.py` runs the masters and opening steps on the recorded data in a test company and rolls them back. It sets `frappe.flags.in_test`, so that the side connection writes join that transaction.
15. **Records that cannot post.** An opening invoice or party row that ERPNext refuses (for example an item that is not migrated, or a date with no fiscal year) goes to a QuickBooks Review Item with its party and amount, and the step continues (D19). Checks R2, R3, and R5 show that amount in the "in review" column and subtract it, as SPEC 10 says.
16. **Opening jobs in a chain.** Each opening step is a job, and the invoice, bill, and party steps run in slices of 200. A slice counts the records that it handled (posted or sent to review). The chain has its own id in the lock, and each job refreshes the lock while it holds that id. Each opening document also gets a record map row (entity `Opening`), so the unique index refuses a second document for one key. A step keeps one Sync Run and adds the count of each slice. The framework commits each job, so a long opening never runs in one transaction, and a stopped chain continues at the record where it stopped. The last job sets `migration_complete` after its commit, then queues the reconciliation. The reconciliation sets its flags after its own commit.
17. **Exact totals.** Opening invoices set `disable_rounded_total` and do not add taxes from an item tax template, because the QBO balance includes the tax. The adjustment uses the totals that ERPNext calculates on the draft. The QBO number is the document name when that name is free (D25).
18. **Stock tolerance in R5.** A stock value difference within the tolerance (D14) stays in the temporary opening account, so R5 accepts a balance within the same tolerance. R2 uses the tolerance on stock and cost of goods sold accounts (SPEC 10), and it also shows a migrated account that has an ERPNext balance and no trial balance row.
19. **Check R6.** R6 runs all opening steps again inside a savepoint, counts the new documents, and always rolls back. A PASS needs 0 new documents (SPEC 10).
20. **Stock rows in review.** An inventory row of an item that is not migrated, or with a value below zero, goes to review with its quantity and value, and R4 subtracts them. A zero value uses `allow_zero_valuation_rate`. Two QBO items that share one ERPNext item add up in one row.
21. **Foreign amounts.** The aged reports give the open balance in the home currency. A realm with multi-currency also gives the foreign open balance (the CA columns). Without that column, the record's own exchange rate converts the home amount. The ERPNext rate is home / foreign, so the base amount is the QBO home amount exactly, and checks R2 and R3 compare in the company currency. A party row on a foreign currency account with no foreign balance goes to review. A party amount in review always names its account (the party's account, or the company default when the party is not migrated) and a party key, so R2 and R3 can subtract it.

## Earlier tests that changed (rule 4)

- `test_p2_s06_page_state_hides_secrets_and_names_the_current_step`: Reconcile is no longer locked. The test asserts that Sync Mode is locked.
- `masters_connection` in `tests/test_masters.py` takes a caller's values over its defaults, so the opening tests can set the cutover date.

## VERIFY results

Fact 7 is verified: the inventory valuation report takes a past date only as `start_date` and `end_date` together (`docs/api-notes.md`).

## Known limits

- Check R2 compares as of the opening date only. The "as of today" part needs the transactions after the opening date, which phase 5 imports.
- A trial balance account in a foreign currency is posted in the company currency. The US sandbox has multi-currency off. Phase 8 handles the regions with other currencies.
- The reconciliation reads the QBO lists and reports in the job. A realm with a very large customer list makes the job long.
