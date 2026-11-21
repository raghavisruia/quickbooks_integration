# Phase 7 report: Two-way sync

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The TaxJar tests ran on `quickbooks-taxjar.localhost` with a fake HTTP layer, so no TaxJar token was needed. The code review verdict is **Approve with follow-up** (round 4: 0 blockers, 4 issues). The open items are under "Follow-up".

## Phase 6 follow-up items (corrected first)

| # | Item | Correction |
|---|---|---|
| 1 | `changes.flag_edit` with `opening=True` on an open item changed only the detail. | It also sets the summary, the category Edit Held, and the QBO total, so the item tells the user to change the opening balance. |
| 2 | `history_data.add_future` added `cdc_warnings`, which speaks of transaction dates. | The first poll gives only the warning about the CDC change date, and only for a company that tracks inventory (`tracks_inventory`, from the stored profile). |
| 3 | `inbound.delete` opened an opening item also for a cancelled opening document. | The opening rule applies only to a submitted document (`docstatus` 1). |
| 4 | The opening delete path did not call `stop_retries`, and the ReviewNeeded path reset `retryable` inline. | Both call `changes.stop_retries`. |
| 5 | `test_sync_jobs` hard-coded `-29`; a round 6 test checked too little. | The test uses `CDC_DAYS`. The round 6 I1 test checks that the Sales Invoice stays submitted and that the item keeps the edit's `sync_token`. |

## Sandbox changes and recordings

Two new recorder scenarios write to the US sandbox (SPEC 11.3). Each write has the marker `QMS-TEST-O<n>` or `QMS-TEST-W<n>` and the date 2026-12-10, after the recorded "today" of the history fixtures, so those fixtures keep their content.

- `outbound` (`tests/outbound_scenario.py`): one record of each outbound entity, a sparse update, a write with a stale token, two creates with one request id, a vendor with the name of a customer, and four test masters (`QMS-TEST-Customer`, `QMS-TEST-Vendor`, `QMS-TEST-Item`, `QMS-TEST-Account`). At the end it voids or deletes each transaction and makes each master inactive. A later run uses the same masters again. The removal also finds the test records of a run that stopped early: by query, and by CDC for InventoryAdjustment, which has no query.
- `two_way` (`tests/two_way_scenario.py`): the 10 ERPNext-side changes of P7-S30, then the trial balance, the inventory valuation, and the aged receivables and payables as of 2026-12-15, then the removal.

Both scenarios are in the live check of phases 7 to 10, for the US only (`tests/live.py`, `US_ONLY`). The masters fixtures now have the four inactive test masters; the suite passes with them.

The screen check made two invoices on the live connection (QuickBooks IDs 277 and 278) and voided each one.

## Scenarios and tests

| ID | Test |
|---|---|
| P7-S01 | `tests/test_outbound.py`: `test_p7_s01_a_sales_invoice_becomes_an_invoice_with_equal_totals_and_tax` |
| P7-S02 | `tests/test_outbound.py`: `test_p7_s02_a_pos_invoice_becomes_a_sales_receipt` |
| P7-S03 | `tests/test_outbound.py`: `test_p7_s03_a_sales_return_becomes_a_credit_memo` |
| P7-S04 | `tests/test_outbound.py`: `test_p7_s04_a_pos_return_becomes_a_refund_receipt` |
| P7-S05 | `tests/test_outbound.py`: `test_p7_s05_a_received_payment_becomes_a_payment_linked_to_its_invoice` |
| P7-S06 | `tests/test_outbound.py`: `test_p7_s06_a_quotation_becomes_an_estimate` |
| P7-S07 | `tests/test_outbound.py`: `test_p7_s07_a_purchase_invoice_becomes_a_bill` |
| P7-S08 | `tests/test_outbound.py`: `test_p7_s08_a_purchase_return_becomes_a_vendor_credit` |
| P7-S09 | `tests/test_outbound.py`: `test_p7_s09_a_paid_supplier_payment_becomes_a_bill_payment` |
| P7-S10 | `tests/test_outbound.py`: `test_p7_s10_a_paid_purchase_invoice_becomes_a_purchase` |
| P7-S11 | `tests/test_outbound.py`: `test_p7_s11_a_purchase_order_becomes_a_purchase_order` |
| P7-S12 | `tests/test_outbound.py`: `test_p7_s12_a_journal_entry_becomes_a_journal_entry` |
| P7-S13 | `tests/test_outbound.py`: `test_p7_s13_an_internal_transfer_becomes_a_transfer` |
| P7-S14 | `tests/test_outbound.py`: `test_p7_s14_a_stock_reconciliation_becomes_an_inventory_adjustment` |
| P7-S15 | `tests/test_outbound_rules.py`: `test_p7_s15_a_draft_is_not_sent_and_an_older_document_is_excluded` |
| P7-S16 | `tests/test_outbound_rules.py`: `test_p7_s16_new_masters_go_to_qbo_and_a_name_collision_goes_to_review` |
| P7-S17 | `tests/test_outbound_rules.py`: `test_p7_s17_the_apps_own_write_does_not_come_back` |
| P7-S18 | `tests/test_outbound_rules.py`: `test_p7_s18_an_inbound_document_is_not_sent_back` |
| P7-S19 | `tests/test_two_way.py`: `test_p7_s19_quickbooks_wins`, `test_p7_s19_erpnext_wins`, `test_p7_s19_latest_change_wins`, `test_p7_s19_latest_change_wins_with_an_earlier_qbo_change`, `test_p7_s19_hold_for_manual_review` |
| P7-S20 | `tests/test_outbound_rules.py`: `test_p7_s20_a_cancel_voids_the_qbo_record_or_deletes_it` |
| P7-S21 | `tests/test_outbound_rules.py`: `test_p7_s21_the_override_and_a_total_that_still_differs` |
| P7-S22 | `tests/test_outbound_rules.py`: `test_p7_s22_a_tax_with_no_qbo_mapping_stays_in_review` |
| P7-S23 | `tests/test_two_way.py`: `test_p7_s23_a_delivery_note_a_sales_order_and_a_transfer` |
| P7-S24 | `tests/test_outbound_rules.py`: `test_p7_s24_a_failed_push_does_not_stop_the_submit` |
| P7-S25 | `tests/test_outbound_rules.py`: `test_p7_s25_a_stale_token_causes_one_read_and_one_new_attempt` |
| P7-S26 | `tests/test_outbound_rules.py`: `test_p7_s26_the_same_push_run_two_times_creates_one_record` |
| P7-S27 | `tests/test_outbound_rules.py`: `test_p7_s27_the_app_works_with_no_taxjar` (site `quickbooks.localhost`) |
| P7-S28 | `tests/test_taxjar.py`: `test_p7_s28_an_erpnext_invoice_sends_the_taxjar_tax_as_the_override`, `test_p7_s28_an_inbound_invoice_keeps_the_qbo_tax`, `test_p7_s28_the_filing_switch_controls_inbound_filing` (site `quickbooks-taxjar.localhost`) |
| P7-S29 | `tests/test_outbound_rules.py`: `test_p7_s29_a_write_before_the_book_close_date_goes_to_review` |
| P7-S30 | `tests/test_two_way.py`: `test_p7_s30_after_20_mixed_changes_r1_to_r4_pass` |

## What the phase built

- `engine/outbound.py`: the hooks `on_submit`, `on_cancel`, and `on_update` (masters). They check D22, D23, and loop prevention, write the record map row with status Queued, and queue the push job after the commit. A hook logs each error and never fails the user's action.
- `engine/push.py`: the push job. It builds the payload, writes it with a request id from the row and the payload, stores the last written version, compares the totals (D20), voids or deletes on a cancel (D24), and handles a stale token, a closed period, a duplicate name, and each failure.
- `engine/conflict.py` and `engine/echo.py`: the four conflict rules with a Conflict review item for each conflict (D17), and the echo filter in the poll.
- `mappers/outbound/`: the outbound side of each mapper (`sales`, `purchases`, `payments`, `journals`, `masters`), the lines and the tax override (`lines`), the references (`refs`), and the router with the review and exclusion lists of SPEC 6.3 (`__init__`).
- `integrations/taxjar.py`: D34 for a company with TaxJar.
- The connection field `two_way_enabled_on` (D23), the retry of outbound failures in the retry job and on the form badge, and the doc events in `hooks.py`.
- Tests: the realm state model (`tests/realm.py`, SPEC 11.1), the outbound test base (`tests/outbound_case.py`), four test modules, and the two recorder scenarios.

## Gate output

The last run of `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 7 --save` (also in `docs/phase-reports/phase-7-gate.txt`):

```
Phase gate for phase 7
[PASS] 1 migrate
[PASS] 2 tests: 363 tests, 0 failures, 0 errors
[PASS] 2b TaxJar site tests: 3 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 124 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 47 files, 0 findings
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
PHASE 7 GATE: PASS
```

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds. A blocker always needs a fix and a new round.

### Round 1

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: all of the phase code. Result: **Request changes** (5 blockers, 15 issues, 4 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A document submitted while the connection was paused stayed Queued forever. | Design choice 16. Test: `test_a_push_on_a_paused_connection_is_failed_and_retryable`. |
| B2 | A split, part-paid, or written-off POS invoice and a part-paid purchase invoice went as fully paid to one account. | Design choice 18. Test: `test_a_split_or_part_payment_goes_to_review`. |
| B3 | A shipping charge went to QBO as sales tax. | Design choice 18; the override sums only the tax rows. Test: `test_a_charge_row_is_not_sent_as_tax`. |
| B4 | An item update sent `QtyOnHand` 0. | Design choice 19. Test: `test_an_item_update_sends_no_stock_fields`. |
| B5 | A held conflict could not be resolved, and an ERPNext save broke the hold. | Design choice 20. Tests: `TestHeldConflict` (four tests). |
| I1 | A hook error left a Queued row with no job and showed nothing. | Design choice 23. Test: the hook-error part of `test_p7_s24_a_failed_push_does_not_stop_the_submit`. |
| I2 | A create job could run after the cancel. | Design choice 17. Test: `test_a_create_job_after_the_cancel_sends_no_record`. |
| I3 | A master sent first lost its row when the document went to review. | Design choice 17; the customer reference now comes before the tax check. Test: `test_a_master_sent_first_keeps_its_row_when_the_document_goes_to_review`. |
| I4 | A stale token decided for QBO left the row Queued. | The row is Synced with the reason "QuickBooks wins". |
| I5 | "ERPNext wins" was lost when the poll ran before the push. | Design choice 20. Test: `test_erpnext_wins_survives_a_poll_before_the_push`. |
| I6 | "Latest change wins" compared times in two time zones. | Design choice 21; the tests give the QBO time in UTC. |
| I7 | A cancel of a document from QBO did nothing in QBO. | Design choice 22. Test: `test_a_cancel_of_a_document_from_qbo_voids_it`. |
| I8 | An account update overwrote the QBO account type. | Design choice 19. Same test as B4. |
| I9 | Payment deductions were ignored. | Design choice 18. Test: `test_a_payment_with_a_deduction_goes_to_review`. |
| I10 | A second currency on a payment or a journal entry was not found; the JE used account currency amounts. | Design choice 18; the JE uses `debit` and `credit`. |
| I11 | A US purchase tax row of category Valuation or a deduction went as a plain line. | Design choice 18. |
| I12 | The tax restore left the payment schedule on the TaxJar total, and TaxJar was called on each inbound save. | Design choice 24. Test: `test_p7_s28_an_inbound_invoice_keeps_the_qbo_tax` checks the schedule and that TaxJar is not called. |
| I13 | The filing switch covered only the inbound submit. | Design choice 24. Test: `test_p7_s28_the_filing_switch_controls_inbound_filing` also cancels with no delete call. |
| I14 | The push took no sync lock. | Design choice 17. |
| I15 | Some tests proved less than their docstrings said. | The tests above; the TaxJar override test says that it checks the tax override. |
| N1 | The total check used the grand total. | Design choice 25. |
| N2 | A payment against an unsupported document type said "waits for it". | It says that the type has no QuickBooks link. |
| N3 | A stock reconciliation with a new rate went as quantity only. | Design choice 18. |
| N4 | The D23 check ran before the origin check. | The origin check runs first. |

### Round 2

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: all of the phase code. Result: **Request changes** (3 blockers, 9 issues, 5 nits). The fixes of round 1 hold, except on the three paths of B1 to B3.

| # | Finding | Fix |
|---|---|---|
| B1 | An outbound review item had no working action, so a document never went after the user mapped its tax. | Design choice 27. Tests: `test_try_again_sends_an_outbound_item_after_the_tax_is_mapped`, `test_ignore_keeps_an_outbound_document_out_of_qbo`. |
| B2 | After a failed void, the poll or the retry posted a second document. | Design choice 26. Test: `test_a_failed_void_posts_no_second_document_and_is_retried`. |
| B3 | A cancel job read its data before it took the lock, so it could miss the QBO ID of a create that ran first. | Design choice 28. |
| I1 | A master update sent each field, so it could rename a QBO record with a name that the inbound flow made unique. | Design choice 29. Test: `test_a_master_update_sends_only_the_changed_fields`. |
| I2 | A save during a running push was lost (the running job blocked the new one). | Design choice 28: the job id has the change time of the document. |
| I3 | A failed push of a master from QBO was never retried, and the failure moved the time of the last sync. | Design choices 26 and 30. Test: `test_a_failed_update_of_a_master_from_qbo_is_retried`. |
| I4 | A tax included in the item rates was added a second time. | Design choice 31. Test: `test_more_cases_that_qbo_cannot_keep`. |
| I5 | A paid purchase invoice with a write-off, and a payment with taxes, went with other bank amounts. | Design choice 31. |
| I6 | A stock entry receipt at a rate, or rows on more than one account, went as a quantity only. | Design choice 31. |
| I7 | A Conflict item could take the bulk Ignore, and the bulk keep actions failed after the first item. | Design choice 27. Test: `test_a_conflict_item_refuses_the_bulk_ignore`. |
| I8 | A master that failed inside the job left its own row Queued. | The error stays on the master's row too. Test: `test_a_master_that_fails_first_keeps_its_own_status`. |
| I9 | The P7-S18 test passed also without the loop prevention. | The test now has an inbound master save, which the hook would queue without the loop prevention. |
| N1 | The TaxJar override is for the whole process while it lasts. | The docstring of `integrations/taxjar.py` states it. |
| N2 | The API notes said that other entities get a full update. | Corrected: the push sends a sparse update for each entity. |
| N3 | The retry of a row from a failed hook skipped the hook checks. | `retry_push` runs the hook checks again when no operation waits. |
| N4 | A cancel left the open outbound item open, and the form retry could wait 5 minutes in a request. | The cancel closes the item; the form retry waits about 6 seconds at most. |
| N5 | HTML descriptions went to QBO. | The lines send plain text. |

### Round 3

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: only the round 2 fix. Result: **Request changes** (1 blocker, 7 issues, 4 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | The waiting operation stayed set when the conflict rule kept the QBO version, when two-way sync was off, and in "Keep QuickBooks", so the poll skipped the record for good. | Design choice 32. Test: `test_quickbooks_wins_on_a_stale_token_lets_the_poll_map_the_qbo_version`. |
| I1 | A second job with nothing waiting sent each field. | Design choice 32. Test: `test_a_job_with_nothing_waiting_sends_nothing`. |
| I2 | One bad row could stop the whole retry job. | `retry_push` works in a rollback point and writes the error on the row; a missing document is not retried. Test: `test_a_retry_error_stays_on_its_row`. |
| I3 | The job locked the ERPNext document during the QBO calls. | Design choice 28 is changed: only the map row is read with a lock. |
| I4 | A US purchase with the tax in the rate posted the tax two times. | The check runs for each region. Test: `test_a_us_purchase_with_tax_in_the_rate_goes_to_review`. |
| I5 | A change in a child table of a master (item defaults, terms) did not go. | Design choice 33. Test: `test_an_item_default_account_change_goes_to_qbo`. |
| I6 | A later save narrowed a full update that waited. | A full update that waits stays full. Test: `test_a_later_save_keeps_a_full_update_that_waits`. |
| I7 | A master error of another kind left its row Queued, and a master that the user excluded was still sent. | Each error stays on the master's row; an excluded master stops the document with a review item. Test: `test_an_excluded_master_stops_the_transaction`. |
| N1 | The stock entry builder had dead code, and its docstring named the receipt. | Only a Material Issue on one account goes; design choice 3 says so. |
| N2 | Plain text kept HTML entities. | The text is unescaped. |
| N3 | The TaxJar docstring missed the form badge retry. | Corrected. |
| N4 | The Review page did not check `record_map` for an outbound item. | It does, as the server does. |

### Round 4

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: only the round 3 fix. Result: 0 blockers, 4 issues, 5 nits. This is round 4 with 0 blockers, so the verdict is **Approve with follow-up** (SPEC 12). Phase 8 corrects the open items first.

### Follow-up

These items are open. Phase 8 corrects them first.

1. **Issue (round 4 I-1).** A transaction can lose the QBO version: when the poll skipped a change while an update waited, and the retry then meets the stale token and the rule keeps the QBO version, `kept()` sets Synced, but no later poll brings that change. Pass the record that `write()` read into `ConflictKept` and map it in `kept()` (as `keep_quickbooks` does), with a test for a transaction.
2. **Issue (round 4 I-2).** `retry_push` and the outbound "Try again" call the push inside an older transaction, so the document can come from an older snapshot than the locked row. Enqueue the push job from these paths (a fresh transaction), or read the document `modified` with a locking read there.
3. **Issue (round 4 I-3).** `retry_push` catches deadlock and lock timeout errors. Let `frappe.QueryDeadlockError` and `frappe.QueryTimeoutError` through, as `outbound.safely` does.
4. **Issue (round 4 I-4).** An Excluded master stops each transaction, also when the system excluded it ("Two-way sync was off"). Stop only for the user's "Ignore with a reason", and queue the master again in the other cases.
5. **Nit (round 4 N-1).** The `push` docstring still says that the document is read with a lock.
6. **Nit (round 4 N-2).** `push_locked` reads the document before the "nothing waits" check; a deleted document leaves the row Queued. Read it after the check, and handle a missing document as `retry_push` does.
7. **Nit (round 4 N-3).** The outbound "Try again" decides the operation from a row read before the lock. Read the row again after the lock.
8. **Nit (round 4 N-4).** `purchase_lines` builds the lines (which can send masters) before the `included_in_print_rate` check. Check first.
9. **Nit (round 4 N-5).** Add tests: two-way off and "Keep QuickBooks" clear the waiting fields, a missing document in `retry_push`, the next row still runs after an error, and a transaction in the stale-token case. Remove the stray line break in the `integrations/taxjar.py` docstring.

## Screen check

Script: `scripts/screen_checks/phase_7.py` (run with `QMS_SCREEN_PASSWORD` in the environment). User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none. The check ran on the live US sandbox connection `QBC-0007`. It set the connection to Two-way Sync, submitted a Sales Invoice (2 hours at 50.00 with the California tax), waited for the push job of the worker, cancelled the invoice, waited for the void, and then set the connection back to One-way Sync.

| Screen | Action | Screenshot |
|---|---|---|
| QuickBooks Connection form | Mode Two-way Sync, with the time it was enabled | `01-connection-two-way.png` |
| Sales Invoice form | Submit; the badge shows Synced with the QuickBooks ID | `02-invoice-synced-badge.png` |
| Sync Monitor | The Origin filter ERPNext shows the outbound row | `03-sync-monitor-outbound.png` |
| Sales Invoice form | Cancel; the badge shows Excluded with the reason that the QuickBooks record is void | `04-invoice-cancelled-void.png` |
| Review page | The page with its action column (a Conflict item gets "Keep QuickBooks" and "Keep ERPNext") | `05-review-page.png` |

All screenshot paths are under `docs/phase-reports/screens/phase-7/`.

The live check found one fault: the form badge needs `qbo_connection` on the document, and the push did not set it. The push now sets it with the status.

## Design choices (rule 7)

1. **The realm state model (SPEC 11.1).** `tests/realm.py` takes the response shape of each entity and the faults (5010, 6240) from the recorded `outbound` writes. A create gets a new ID and the token 0; an update needs the current token; a void sets the total to 0 and puts "Voided - " in front of the note; a delete removes the record; a known request id returns the first record. The total of a sales or purchase record is the sum of its lines plus `TxnTaxDetail.TotalTax`, as the recordings show. Each other request goes to the recorded replay.
2. **The request id.** The id is a hash of the row name and the payload. The same push run two times sends the same id, so QBO returns the first record (P7-S26). A changed payload gets a new id, because QBO returns the record of an old id also after a delete (recorded).
3. **Which document becomes which entity.** A POS Sales Invoice is a SalesReceipt (a POS return is a RefundReceipt); another return is a CreditMemo. A paid Purchase Invoice is a Purchase (with `EntityRef`, recorded); a return is a VendorCredit. A Payment Entry Receive from a Customer is a Payment, Pay to a Supplier is a BillPayment by check, and an Internal Transfer is a Transfer. Another Payment Entry goes to review. A US Stock Entry of type Material Issue on one account is an InventoryAdjustment; another Stock Entry goes to review (a Material Receipt has a rate, and QBO adjusts at its own cost).
4. **Purchase lines.** A stock item row is an item line, so QBO moves the stock. Another row is an account line on the expense account of the row, so QBO posts to the same account as ERPNext. Many QBO service items have no expense account, so an item line could fail or post elsewhere.
5. **Sales lines.** QBO posts a sales line to the income account of its item. A row on another income account than the item default goes to review.
6. **US tax.** The US line code is TAX when the document has tax rows, else NON. The override is `TxnTaxDetail` with the code of the mapped template and the ERPNext total tax. A US bill has no sales tax, so a purchase tax row becomes an account line on its tax account.
7. **A missing master.** A transaction that needs a customer, supplier, item, or account with no QBO record sends that master first, in the same job (P7-S16). A supplier with the name of a QBO customer gets error 6240 and goes to review.
8. **Status and reason (D23).** The record map row and the form fields of the document hold the status and the reason: Queued, Synced, Failed, In Review, or Excluded. A Queued row keeps its time of the last sync, because the conflict check compares it.
9. **SPEC 6.3 lists.** A Delivery Note, Purchase Receipt, asset document, Landed Cost Voucher, or Subcontracting Receipt has a ledger effect that QBO cannot represent: In Review with an Outbound review item. A Sales Order, Material Request, Supplier Quotation, or Work Order has no QBO form and no ledger effect: Excluded with a reason.
10. **The conflict check.** A master conflicts when its ERPNext document changed after the last sync of its row and QBO sends a new token. "QuickBooks wins" maps the QBO version; "ERPNext wins" skips it and queues the ERPNext version with the new token; "Latest change wins" compares the QBO time with the ERPNext time; "Hold for manual review" sets the row to Conflict and keeps one open item. Each other rule gets a resolved Conflict item. A submitted transaction does not change in ERPNext, so the transaction case is the stale token of the push.
11. **The stale token.** The push reads the record once. When only fields that are not material changed (a payment of the invoice, for example), it writes once more with the new token. Otherwise the conflict rule decides.
12. **Masters updates** go as sparse updates (recorded for Customer, Vendor, and Item).
13. **TaxJar (D34).** See design choice 24.
14. **The TaxJar test.** `tests/test_taxjar.py` makes its own US company with the stored nexus address, configures TaxJar through its setup methods (`save_connection`, `save_company_accounts`, `save_company_address`, `fetch_nexus`, `save_features`), and replaces `requests.Session.request`: a TaxJar URL gets a fake answer, and any other URL stops the test. The token in the test is a fake value. The stored live token is never read.
15. **The live write check of the US only.** The write scenarios use the records of the US sandbox, so the live check runs them for the US only. Phase 8 adds the other regions.
16. **The push and the connection state.** A push on a paused or not connected connection is Failed and retryable with the reason, so the retry job sends it after the resume. With two-way sync off, the row is Excluded with the reason.
17. **The order of the push.** The job resolves the payload first, with no rollback point: a master that it sends to QBO keeps its row also when the document goes to review. Then it writes and stores under a rollback point and under the sync lock of the connection (up to 20 seconds of waiting; else Failed and retryable), so a poll cannot read the new record before its row exists. A create job of a cancelled document does a cancel instead.
18. **What QBO cannot keep (more SPEC 6.3 cases).** A POS invoice paid into two accounts, a part-paid or written-off POS invoice, a part-paid purchase invoice, a charge row on an account that is not a tax account, a US purchase tax row of category Valuation or a deduction, a payment with a deduction, a payment or journal entry in a second currency, a payment against a document type that QBO cannot link, and a stock reconciliation that changes the valuation rate go to review.
19. **Create-only fields.** The type and the stock fields of an item, and the type of an account, go only with a create. An update sends the name, the status, and the accounts.
20. **A held conflict.** A row in Conflict sends nothing. The Review page offers "Keep QuickBooks" (the QBO version is mapped) and "Keep ERPNext" (the ERPNext version goes with the QBO token of now) for a Conflict item. "ERPNext wins" keeps its version: while its push waits or failed, the poll does not map the same QBO version again.
21. **QBO times.** "Latest change wins" converts the QBO time with its offset to the site time zone.
22. **A cancel of a document from QBO.** In two-way mode a user cancel voids or deletes the QBO record also when the document came from QBO (D24).
23. **The outbound hook on an error.** The hook works in a rollback point. On an error the row is Failed and retryable with the reason, and the form shows it. A deadlock or a lock timeout stops the user's action, because its transaction is lost.
24. **TaxJar with one scope.** While the inbound flow saves, submits, or cancels a Sales Invoice, Quotation, or Sales Order (the inbound mapper, the opening invoices, and the cancels of edits, voids, and deletes), TaxJar gets a copy of its company scope with calculation off (when `taxjar_keep_qbo_tax` is on) and filing off (unless `taxjar_file_inbound` is on). TaxJar then does not calculate, so the payment schedule matches the total, and it does not file or delete. This replaces the restore hooks of the first version.
25. **The total check** compares the QBO total with the rounded total when ERPNext rounds, so a rounding difference goes to review (D20).
26. **The operation that waits.** Each outbound row keeps its waiting operation (`pending_operation`: create, update, or cancel) until a push succeeds. The retry job and the form retry send it; the inbound flow skips a record whose row has a waiting operation, so a failed void is retried and posts no second document.
27. **Outbound review items.** "Try again" sends the document again under the sync lock and closes the item when it goes; "Ignore with a reason" makes the row Excluded with the reason. The other two actions refuse an outbound item, and the Review page shows only these two. A Conflict item takes only "Keep QuickBooks" or "Keep ERPNext", one item at a time.
28. **The job and the lock.** The job gets the connection name with its arguments and takes the sync lock before its first database read. It reads the map row with a lock (`for_update`), so it sees the commit of a job that held the lock before it; the document is read with no lock, so a payment or an edit of it does not wait for the QBO calls. The job id has the change time of the document, so a save during a running push gets its own job.
29. **Master updates.** The hook compares each ERPNext field of `masters.FIELD_KEYS` with the saved version and queues only the QBO fields that changed (`pending_fields`). A save that changes no such field sends nothing. "ERPNext wins" and "Keep ERPNext" send each field.
30. **A failure keeps the time of the last sync**, so a QBO change of the same record still meets the conflict check.
31. **More cases that QBO cannot keep:** a tax included in the item rates, a paid purchase invoice with a write-off, a payment with taxes, a stock entry receipt, and a stock entry on more than one account.
32. **A job sends only what waits.** A job with no waiting operation ends with no write. Each path that ends a push clears the waiting operation: a success, a cancel, the conflict rule that keeps or holds the QBO version, two-way sync off, and "Keep QuickBooks". "Try again" and the retry store the operation before the job runs.
33. **Child tables of masters.** An update also sends the account fields of an item when its defaults change, and the due days of a term when its rows change (`masters.CHILD_KEYS`).

## Environment change

The TaxJar Integration checkout of this bench was on the branch `develop`. That branch imports `erpnext.accounts.services.payment_schedule`, which ERPNext 16.60.0 of this bench does not have, so TaxJar stopped each Sales Invoice on `quickbooks-taxjar.localhost` with `ModuleNotFoundError`. The branch `version-16` is the TaxJar branch for ERPNext v16 and has the same setup methods and `company_scope`. The checkout is now on `version-16` (commit b99f398), and the site is migrated. To go back: `git -C apps/taxjar_integration checkout develop`, then `bench --site quickbooks-taxjar.localhost migrate`. The working tree had no change before the switch.

## Earlier tests that changed (rule 4)

- `tests/test_sync_round3.py`: the warning of the first poll names the change date of CDC (phase 6 follow-up 2), so the test looks for "2025-12-31", not "2026-01-01".
- `tests/test_sync_jobs.py`: the CDC read of the first poll starts `CDC_DAYS` before today (phase 6 round 6), so the recorded query of the test uses that date.

## VERIFY results

- Sparse update: works on Invoice, SalesReceipt, Payment, BillPayment, Customer, Vendor, Item, and an active Account. QBO refuses a sparse update of an inactive Account (fault 2010). `docs/api-notes.md` has the details.
- Void and delete for each entity, the stale token fault 5010, the duplicate name fault 6240, and the request id repeat: `docs/api-notes.md`, "Phase 7 facts".

## Known limits

- A line sends its class (D26) when the connection maps classes to cost centers and the cost center of the row has a QBO class. A location (Department) and a project are not sent, and a location has no outbound master mapper: an Accounting Dimension value has no single doctype.
- A discount on an outbound document goes to review, because the QBO discount account is not known.
- A document in a second currency goes to review (SPEC 6.3).
- An ERPNext account that a user enables again after QBO made it inactive needs a full update, which the push does not send; the push fails with the QBO fault, and the row shows it.
