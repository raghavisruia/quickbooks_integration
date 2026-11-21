# Phase 5 report: Transaction mappers and history import

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve** (round 5: 0 blockers, 2 issues). The open items are under "Follow-up".

## Phase 4 follow-up items (corrected first)

| # | Item | Correction |
|---|---|---|
| 1 | The party key held the open amount, so a QBO edit between two runs could post a row two times. | `opening_parties.party_rows`: the key is the transaction type and id and the party. Rows of one party in one transaction get a sequence number in a fixed sort (date, then amount). Test: `test_p4_s05_the_party_key_does_not_depend_on_the_amount_or_the_order`. |
| 2 | A tax failure that a later load fixed still showed on the Migrate and Reconcile steps. | "tax" is not in `jobs.JOB_STEPS`. The Mapping step shows `tax_failure`. Test: `test_p3_s04_only_a_later_tax_code_load_clears_a_tax_failure`. |
| 3 | The Employee clean-up ran on each migrate. | The one-time patch `v1.remove_retired_rights` runs `roles.remove_retired_rights`. `make_read_permissions` no longer removes rights. |
| 4 | `lost_lock` stored a new Failed run when the lock was free and no run was open. | It does nothing in that case. |
| 5 | The key comment was not clear, and one line was too long. | One docstring states the rule in `party_rows`. |
| 6 | Tests missed the copied Employee rows and the case "lock free, no open runs". | Both cases are in `tests/test_opening_keys.py`. |

## History data in the sandbox

The US sandbox had almost no transactions after the recorded opening date (2026-10-31). The inventory items start on 2026-10-25, so an earlier opening date puts the QBO inventory starting values (which no API entity returns) in the history period. The phase therefore made its own history records, as the build list says:

- `tests/seed_history.py` makes 19 records in the US sandbox, dated 2026-11-02 to 2026-11-18, with the marker `QMS-TEST-H<n>` in `PrivateNote`. A second run finds each record and makes nothing. The records stay in the sandbox for the fixtures.
- They cover each D27 entity, a payment for two invoices and a credit memo (P5-S17), a payment to Undeposited Funds and its deposit (P5-S18), a credit memo with the number of an invoice (P5-S19), a stock item on an invoice (P5-S25), and an invoice with a negative quantity line (SPEC 6.3, P5-S21).
- The recorder scenario `history` reads each D27 entity after the opening date, and the trial balance, the aged reports, and the inventory valuation as of the recording day (2026-11-21, `RECORDED_TODAY`). It also reads 3 earlier sandbox purchases after the opening date.

## Scenarios and tests

| ID | Test |
|---|---|
| P5-S01 | `tests/test_history.py`: `test_p5_s01_invoice_becomes_a_sales_invoice_with_its_tax` |
| P5-S02 | `tests/test_history.py`: `test_p5_s02_sales_receipt_becomes_an_invoice_and_its_payment` |
| P5-S03 | `tests/test_history.py`: `test_p5_s03_credit_memo_becomes_a_return_with_no_original` |
| P5-S04 | `tests/test_history.py`: `test_p5_s04_refund_receipt_becomes_a_return_and_a_paid_refund` |
| P5-S05 | `tests/test_history.py`: `test_p5_s05_payment_becomes_a_payment_entry` |
| P5-S06 | `tests/test_history.py`: `test_p5_s06_estimate_becomes_a_quotation` |
| P5-S07 | `tests/test_history.py`: `test_p5_s07_bill_becomes_a_purchase_invoice_with_item_and_account_lines` |
| P5-S08 | `tests/test_history.py`: `test_p5_s08_vendor_credit_becomes_a_purchase_return` |
| P5-S09 | `tests/test_history.py`: `test_p5_s09_bill_payment_becomes_a_payment_entry_with_the_vendor_credit` |
| P5-S10 | `tests/test_history.py`: `test_p5_s10_purchase_with_a_vendor_and_items_is_a_paid_invoice_else_a_journal` |
| P5-S11 | `tests/test_history.py`: `test_p5_s11_purchase_order_becomes_a_purchase_order` |
| P5-S12 | `tests/test_history.py`: `test_p5_s12_journal_entry_becomes_a_journal_entry` |
| P5-S13 | `tests/test_history.py`: `test_p5_s13_deposit_moves_the_payment_out_of_undeposited_funds` |
| P5-S14 | `tests/test_history.py`: `test_p5_s14_transfer_becomes_an_internal_transfer` |
| P5-S15 | `tests/test_history.py`: `test_p5_s15_credit_card_payment_moves_money_to_the_card` |
| P5-S16 | `tests/test_history.py`: `test_p5_s16_inventory_adjustment_becomes_a_stock_reconciliation` |
| P5-S17 | `tests/test_history_cases.py`: `test_p5_s17_one_payment_for_two_invoices_and_a_credit_memo` |
| P5-S18 | `tests/test_history_cases.py`: `test_p5_s18_undeposited_funds_and_bank_after_the_deposit` |
| P5-S19 | `tests/test_history_cases.py`: `test_p5_s19_a_duplicate_number_gets_a_suffix_and_keeps_the_true_number` |
| P5-S20 | `tests/test_history_cases.py`: `test_p5_s20_a_tax_with_no_mapping_holds_the_document_in_review` |
| P5-S21 | `tests/test_history_cases.py`: `test_p5_s21_an_unsupported_structure_goes_to_review_with_no_journal` |
| P5-S22 | `tests/test_history_cases.py`: `test_p5_s22_a_total_that_differs_goes_to_review_with_the_two_totals` |
| P5-S23 | `tests/test_history_cases.py`: `test_p5_s23_the_import_runs_in_batches_in_date_order_and_continues`, `test_p5_s23_the_migrate_card_has_one_row_for_each_step_in_order` |
| P5-S24 | `tests/test_history_cases.py`: `test_p5_s24_ledger_and_parties_pass_as_of_today` |
| P5-S25 | `tests/test_history_cases.py`: `test_p5_s25_an_invoice_of_a_stock_item_reduces_the_stock` |

Also: `test_p5_a_line_class_maps_to_its_cost_center` (D26), `test_r6_a_second_history_run_creates_nothing` (R6), the round 1 and 2 tests in `tests/test_history_review.py`, and the round 3 tests in `tests/test_history_payments.py`. P5-S20, P5-S22, P5-S23, and the D26 test change copies of recorded records, because the sandbox has no unmapped tax code, no total that differs, no class tracking, and too few records for many slices. Their docstrings say so.

## What the phase built

- `mappers/transactions/base.py`: the shared parts: party, currency, item and account lines, US transaction tax, dimensions (D26), the QBO number as the name (D25), the total check (D20), and `ReviewNeeded` (D19, D21).
- `mappers/transactions/sales.py` (Invoice, SalesReceipt, CreditMemo, RefundReceipt, Estimate), `purchases.py` (Bill, VendorCredit, Purchase, PurchaseOrder), `payments.py` (Payment, BillPayment), `journals.py` (JournalEntry, Deposit, Transfer, CreditCardPayment, InventoryAdjustment, and a Purchase with account lines only).
- `mappers/__init__.py`: the 16 transaction entities in the registry, kind "transaction".
- `engine/inbound.py`: one record in a savepoint, the record map row (with the second document of a SalesReceipt or RefundReceipt), and the review item.
- `engine/review_amounts.py`: the amount on each account and the party of a transaction in review, so R2 and R3 subtract it.
- `migrate/history_data.py` and `migrate/history.py`: the history import as the step "history" of the opening chain (SPEC 7.5 step 10).
- `api/client.cdc`: InventoryAdjustment has no query, so CDC reads it.
- `reconcile/run.py`: R1 counts the history records, and R2, R3, and R4 also run as of today ("R2 today", "R3 today", "R4 today").
- The Migrate card shows one row for each opening step, the history import too, with the count in review.

## Gate output

The last run of `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 5 --save` (also in `docs/phase-reports/phase-5-gate.txt`):

```
Phase gate for phase 5
[PASS] 1 migrate
[PASS] 2 tests: 241 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 75 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 39 files, 0 findings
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
PHASE 5 GATE: PASS
```

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds. A blocker always needs a fix and a new round, so round 4 (1 blocker) had a round 5.

### Round 1

Reviewer: a fresh subagent. Scope: all of the phase 5 code. Result: **Request changes** (1 blocker, 9 issues, 8 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A QBO edit between two runs posts the document a second time. | `inbound.changed_after_import`: the record goes to review as "Edit Held" (design choice 14). Test: `test_a_record_that_qbo_changed_after_the_import_is_not_posted_again`. |
| I1 | A review item stays open after its record posts. | `inbound.resolve_reviews` closes it. Test: `test_a_review_item_closes_when_its_record_posts_later`. |
| I2 | The review amounts miss the tax of an unmapped code, Undeposited Funds, and stock lines. | Design choice 17. Test: `test_the_review_amounts_of_an_unmapped_tax_and_a_stock_line`. |
| I3 | A discount line lowers the income instead of posting to the QBO discount account. | Design choice 15. Test: `test_a_discount_line_needs_discount_accounting`. |
| I4 | Tax rates match template rows by position. | Design choice 4. Test: `test_rate_accounts_come_from_the_tax_map_not_the_template_order`. |
| I5 | A card refund with a vendor and items posts as unpaid. | The paid amount is set before the insert, because ERPNext refuses a paid return with no paid amount. Test: `test_a_card_refund_with_a_vendor_and_items_is_a_paid_return`. |
| I6 | Payments skip the party currency rule and set wrong account currencies. | `payment_entry` calls `check_party_currency`, and a payment in another currency goes to review until phase 8. |
| I7 | A payment before its invoice goes to review for good. | Design choice 16. Test: `test_a_payment_before_its_invoice_fails_and_posts_on_a_later_run`. |
| I8 | The suffix "-1" clashes with a Frappe amendment name. | Design choice 12. Test: `test_p5_s19_a_duplicate_number_gets_a_suffix_and_keeps_the_true_number`. |
| I9 | Each slice reads the record map row of every earlier record. | `history.done_rows` reads the rows of the history entities in one query for each slice. |
| N1 | `base.py` was over 300 lines. | The tax code moved to `mappers/transactions/tax.py`. |
| N2 | A `frappe.throw` in `purchase_order` could never run. | Removed. |
| N3 | `review_amounts` hid every error. | It logs the error, and the undeposited lookup catches only `ReviewNeeded`. |
| N4 | Payment Entries had no dimensions. | `payment_entry` sets the dimensions of the record. Journals have no D20 check, because their lines are equal by construction. |
| N5 | Old inventory adjustments are left out with no warning. | `history_data.cdc_warnings`, on the history run and the Migrate card. Test: `test_the_import_warns_about_inventory_adjustments_older_than_cdc`. |
| N6 | `held()` did not check that the document exists. | It does now, so a deleted document maps again. |
| N7 | The `party_rows` docstring claimed too much. | The docstring states the limit of rows on one date. |
| N8 | The report held placeholders and an old gate file. | The gate ran again (PASS), and the report is filled at the end of the review. |

### Round 2

Reviewer: a fresh subagent. Scope: all of the phase 5 code. Result: **Request changes** (1 blocker, 5 issues, 9 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A payment that uses a credit that was open on the opening date fails on every run, so R1 never passes. | `payments.references` finds the opening Journal Entry and leaves that part unallocated (design choice 18). A linked document in review sends the payment to review. Test: `test_a_payment_can_use_a_credit_that_was_open_on_the_opening_date`. |
| I1 | The review amounts leave out discount lines and deposit cash back. | Both are in `engine/review_amounts.py`. The discount test checks the amount. |
| I2 | A party on an income or expense line makes R3 count the line. | Design choice 20. Test: `test_a_vendor_goes_only_on_a_payable_line`. |
| I3 | A failed history slice is not shown. | "opening:history" is in `jobs.JOB_STEPS`. |
| I4 | Voided QBO transactions come in as live documents. | The void shape is verified and recorded (`QMS-H20`). Design choice 19. Test: `test_a_voided_record_is_excluded_and_counted`. |
| I5 | A Transfer or CreditCardPayment to a non-bank account was a Journal Entry, against SPEC 6.2. | Design choice 8. Test: `test_p5_s15_credit_card_payment_moves_money_to_the_card`. |
| N1 | Dead code. | `inbound.count`, `journals.ref`, and `purchases.account_of` are gone. |
| N2 | The `resolve_reviews` docstring claimed an automatic retry. | The docstring states the rule. The retry is a known limit until the review page of phase 6. |
| N3 | An "Edit Held" record added to the review count on each run. | An open review item of the same category returns Skipped. Test: `test_an_edit_held_counts_once`. |
| N4 | Two account lines on one bill could fail on "allow multiple items". | Not a defect: ERPNext checks multiple items only on the selling side (`selling_controller.py`). A bill accepts the same item on many lines. |
| N5 | A tax code reload drops the rate accounts. | `setup/taxes.upsert_tax_map` keeps the stored accounts. |
| N6 | No patch for the old party key. | Not needed: no site ran the phase 4 parties step before this change outside development, and phase 4 is not released. |
| N7 | The Internal Transfer had no cost center or dimensions. | Design choice 8. |
| N8 | `BODY_KEYS` was copied in the seeder. | The seeder imports it. |
| N9 | A closed period failed the record, and a running import showed no progress. | Design choice 21, and the card shows running steps. Test: `test_a_closed_period_goes_to_review`. |

### Round 3

Reviewer: a fresh subagent. Scope: only the round 2 fix. Result: **Request changes** (2 blockers, 4 issues, 6 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A payment of an opening journal entry fails on every run: only credits took the opening path. | The direction comes from the party line of the opening entry (design choice 18). Test: `test_a_payment_of_an_opening_journal_entry_references_it`. |
| B2 | A QBO payment with a zero total fails on every run ("Paid Amount is mandatory"). | Design choice 22. Tests: `test_a_zero_payment_applies_a_credit_memo_to_an_invoice`, `test_a_zero_payment_with_only_an_opening_credit_is_excluded`. |
| I1 | An opening row in review fails the payment for good. | It sends the payment to review. Test: `test_an_opening_row_in_review_sends_the_payment_to_review`. |
| I2 | Payment Entries skip the closed period check, and the check misses Period Closing Vouchers. | Design choice 21. Test: `test_a_payment_in_a_closed_period_goes_to_review`. |
| I3 | A void leaves the open review item open. | The void closes it. Test: `test_a_void_closes_the_open_review_item`. |
| I4 | An internal transfer sets both rates to 1 for an account in another currency. | It goes to review until phase 8. |
| N1 | The closed period check applied to quotations. | Documents with no ledger effect are skipped. |
| N2 | The opening match ignores the type. | The docstring of `applied.opening_row` states that QBO transaction ids are unique across the types. |
| N3 | The review count looked at one category only. | `inbound.open_review` looks at an open item of any category. |
| N4 | A voided CreditCardPayment has no note. | A known limit for phase 6. |
| N5 | `rates` hid the parameter of the same name. | Renamed to `new_rates`. |
| N6 | The tests missed the journal entry and zero cases, and a vendor on a payable line. | The tests of `tests/test_history_payments.py`. |

### Round 4

Reviewer: a fresh subagent. Scope: only the round 3 fix. Result: **Request changes** (1 blocker, 2 issues, 4 nits). SPEC 12 says that a blocker always needs a fix and a new round, so round 5 follows, although the limit is 4 rounds.

| # | Finding | Fix |
|---|---|---|
| B1 | A payment that applies a history journal entry credit fails on every run: the history entry always became a positive reference. | One rule for all Journal Entries (design choice 18). Test: `test_a_payment_with_a_history_journal_credit_leaves_it_unallocated`. A zero payment with an opening credit now settles the invoice (design choice 22). Test: `test_a_zero_payment_applies_an_opening_credit_to_an_invoice`. |
| I1 | The opening match ignored the party, so the entry of another party could match. | `applied.opening_rows` matches the side, the ID, and the QBO party, and reads each "-n" row. An entry with nothing for the party is an error. Test: `test_an_opening_entry_of_another_customer_does_not_match`. |
| I2 | `apply_credits` skipped the party currency check. | It calls `check_party_currency`. |
| N1 | The Excluded reason was wrong for a zero payment with no lines. | The reason says that the payment applies no document. Test: `test_a_zero_payment_that_applies_nothing_is_excluded`. |
| N2 | The opening query scanned the record map. | It matches the prefix of the side, the ID, and the party. |
| N3 | `owed_on` counted cancelled entries. | It reads only submitted lines. |
| N4 | The `process` docstring left out Excluded, and two cases had no test. | The docstring lists Excluded. The non-zero payment with an opening credit has the test `test_a_payment_can_use_a_credit_that_was_open_on_the_opening_date`, and the multi-party case has the I1 test. |

### Round 5

Reviewer: a fresh subagent. Scope: only the round 4 fix. Result: **Approve** (0 blockers, 2 issues, 3 nits). The fixes of round 4 hold.

### Follow-up

These items are open. Phase 6 corrects them first.

1. **Issue (round 5 I1).** `mappers/transactions/applied.owed_on` counts every party line. ERPNext needs a line on the party account with no reference yet. Filter on the party account and an empty reference, and send the payment to review when no line qualifies.
2. **Issue (round 5 I2).** `applied.journal_references` splits on the full amount of each entry, not on what is still outstanding. Use the outstanding amount of each entry and skip settled entries.
3. **Nit (round 5 N1).** The docstring of `test_a_zero_payment_applies_an_opening_credit_to_an_invoice` says the payment settles the invoice against the opening entry. Say that the invoice is settled and the credit stays open, and assert that the debit line has no reference.
4. **Nit (round 5 N2).** The docstrings of `applied.py` say "stays unallocated". Say "the Journal Entry credit stays open".
5. **Nit (round 5 N3).** `applied.opening_rows` sorts the keys as text, so "-10" comes before "-2". Sort on the number after the last dash.

## Screen check

Script: `scripts/screen_checks/phase_5.py` (run with `QMS_SCREEN_PASSWORD` in the environment). User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none. The check ran on the live US sandbox connection `QBC-0007` with the history start date 2026-11-01 (opening date 2026-10-31) and the cutover date 2026-11-21. The jobs ran in the site worker.

| Screen | Action | Screenshot |
|---|---|---|
| Migrate, Opening balances card | "Migrate opening balances": the opening steps, then the history import | `01-migrate-history-import.png` |
| Reconcile | R1 to R6, and R2 to R4 as of today, PASS | `02-reconcile-today.png` |
| QuickBooks Reconciliation report | Check "R3 today" | `03-report-parties-today.png` |
| Sales Invoice list | The imported sales invoices after the opening date | `04-imported-sales-invoices.png` |
| Sales Invoice | The invoice with tax and a stock item, paid by the imported payment | `05-invoice-with-tax-and-stock.png` |
| Review Item list | The invoice with a negative quantity line is in review | `06-review-items.png` |

All screenshot paths are under `docs/phase-reports/screens/phase-5/`.

The live check found two faults:

1. **Old tax templates on the dev site.** "R2 today" failed by 2.04 on "Board of Equalization Payable". The dev templates were built in phase 3 before the rates posted to the agency payable account. A fresh mapping (the tests and gate step 7) posts there. The two dev templates were corrected and the history documents of `QBC-0007` were cancelled and imported again.
2. **The Migrate card.** It listed the runs of several chains, newest first. It now shows one row for each step, in step order, with the totals of the step's runs. On the dev site those totals include the runs whose documents the checks cancelled, so they are larger than the documents that exist now. On a site where no one cancels migration documents, a second run creates nothing, so the totals equal the documents.

The cancelled dev documents keep their names, so the dev invoice of QBO number QMS-H01 is named `QMS-H01-2`. D25 gives a suffix when the name is taken.

## Design choices (rule 7)

1. **History records in the sandbox.** The phase made its own records (see "History data in the sandbox"). The recorded opening date stays 2026-10-31, so the phase 4 fixtures stay valid.
2. **Date order.** The history import sorts all records by date. On one date, the entity order of SPEC 5.5 applies: documents, then payments, then deposits. A payment always comes after the invoices it pays, and the stock that a bill brings in is there before a later invoice takes it.
3. **The history step is part of the opening chain.** It runs after the stock step, in slices of 200, and does nothing without a history start date. The migration is complete only after it, and the reconciliation then runs as one job.
4. **Tax.** A QBO transaction tax line becomes an "Actual" row on the account of its rate, so ERPNext keeps the QBO tax amount (D35). The app keeps the account of each rate on the Tax Map row when it builds the template. For a user's own template, the account comes from the template row with the rate's name, or from a template with one row. A code with no mapping, or a rate with no account, holds the document in review (D21). (`mappers/transactions/tax.py`)
5. **Lines.** A sales or item line keeps its QBO account. A QBO account line has no item, and ERPNext needs one on a purchase invoice, so it uses the non-stock item "QuickBooks Account Line" with the line's account. A line amount wins over a price with more decimals.
6. **Purchase.** A vendor with item lines is a paid Purchase Invoice (`is_paid`, paid from the QBO account). Account lines only, or no vendor, is a Journal Entry. A QBO "Credit" purchase (a card refund) reverses the signs.
7. **Credits in payments.** A credit memo or vendor credit on a QBO payment is a reference to the return invoice with a negative amount, so one Payment Entry holds all lines (P5-S17).
8. **Transfers.** A Transfer and a CreditCardPayment are Payment Entries of the type Internal Transfer (SPEC 6.2). ERPNext checks only that the two accounts differ (`validate_internal_transfer_accounts`), so a card account is valid. The entry has the cost center and the dimensions of the record.
9. **InventoryAdjustment.** It has no query, so the import reads it through CDC (30 days at most). It becomes a Stock Reconciliation at the current valuation rate, with the QBO adjustment account as the difference account. QBO takes the units at FIFO cost, so the value can differ within the stock tolerance (D14).
10. **Review amounts.** A transaction in review has no document. `engine/review_amounts.py` gives the amount on each account and the party from the QBO record, so "R2 today" and "R3 today" subtract it. The checks as of the opening date leave these items out, because they come after that date.
11. **Checks as of today.** With history data, R2, R3, and R4 also run on the trial balance, the aged reports, and the inventory valuation as of today. R1 also counts the history records.
12. **Names.** The QBO number is the name when it is free, else the number with "-QB2", "-QB3", and so on. Frappe names an amendment "<name>-1", so a plain number suffix could clash with the cancel and amend of phase 6. A cancelled document keeps its name, so it also takes the number.
13. **Gate step 7.** From phase 5 the gate also imports the recorded history and checks R2 to R4 as of today.
14. **Edits after the import.** A posted record that QBO changed later (a new sync token) is not posted again. It goes to a review item with the category "Edit Held" until phase 6 applies edits (D18). A record in review that posts on a later run closes its review item.
15. **Discounts.** QBO posts a discount line to its discount account. ERPNext does the same only with discount accounting on in Selling Settings, and the app changes no site setting. With it on, the discount posts to the mapped QBO discount account. With it off, the invoice goes to review. A quotation keeps its discount, because it has no ledger effect.
16. **A payment before its document.** A payment whose invoice or credit is not posted yet fails with the reason, and a later run tries it again. It does not go to review, which would hold it for good.
17. **Review amounts.** The amounts of a transaction in review include the tax on the rate accounts (also for an unmapped code), the discount line on its account, the cash back of a deposit, Undeposited Funds for a payment with no deposit account, and the quantity and value of each stock line, so R2, R3, and R4 today subtract them. A stock line uses the current valuation rate, within the stock tolerance.
18. **Journal Entries in a payment.** A history Journal Entry, or an opening entry of a transaction that was open on the opening date (phase 4), gets its direction from its party line. When the party owes on it, a payment references it. When it is a credit, a Payment Entry cannot reference it, so that part stays unallocated and the other allocations go down by the same amount: the party balance is right, and the user matches the advance in Payment Reconciliation. An opening entry matches on the side, the transaction ID, and the QBO party, so the entry of another party never matches. A linked document or opening row in review sends the payment to review. (`mappers/transactions/applied.py`)
19. **Voids.** A void keeps the QBO record with a zero total and "Voided - " in front of `PrivateNote` (verified, `docs/api-notes.md`). The import excludes it with the reason "Voided in QuickBooks.", so R1 still counts it (D24).
20. **Parties on lines.** A customer or supplier goes only on its receivable or payable line, because ERPNext adds each line with the party to the party balance. An employee may stay on an account with no type (D12).
21. **Closed periods.** A record dated on or before the company's frozen date, on or before the end of the last Period Closing Voucher, or in an Accounting Period that is closed for the doctype, goes to review with the category Closed Period (SPEC 6.3). This applies to each document with a ledger effect, Payment Entries too. A quotation or a purchase order has no ledger effect, so the check skips it.
22. **Zero payments.** A QBO payment with a zero total only applies credits. ERPNext refuses a Payment Entry with no paid amount, so a Journal Entry with two party lines settles the documents against each other. ERPNext takes a Journal Entry reference only on the side that settles it, so the line of a credit Journal Entry has no reference, and the user matches it in Payment Reconciliation. A zero payment that applies no document is Excluded with the reason.

## Earlier tests that changed (rule 4)

- The phase 4 tests that moved to `tests/test_opening_keys.py` (the file `tests/test_opening_review.py` was over 400 lines).
- `test_p4_s10_the_report_shows_each_check_with_pass` and the report filter: no change in the test, but the report filter has the three checks as of today.

## VERIFY results

- `CreditCardPayment` answers under the key `CreditCardPaymentTxn` and does not keep `PrivateNote` (`docs/api-notes.md`).
- The US sandbox accepts an `InventoryAdjustment` create, and CDC returns it.

## Known limits

- Transactions in a currency other than the company currency: a journal goes to review, and the other regions' line taxes come in phase 8.
- A stock item on a QBO purchase with no vendor goes to review.
- InventoryAdjustment records older than 29 days before the import cannot be read (CDC limit). The history run keeps a warning with the dates, and the Migrate card shows it.
- A discount line needs discount accounting in Selling Settings, or the invoice goes to review.
- A record in review posts again only with a new sync token. The review page (phase 6) adds "Try again".
- An old credit in a payment stays as an unallocated advance next to the invoice. The user matches them in Payment Reconciliation.
- A transfer with an account in another currency goes to review until phase 8.
- A voided CreditCardPayment cannot be found as a void, because QBO does not keep `PrivateNote` on it. Phase 6 reads voids from CDC.
- The review page and its actions come in phase 6.
