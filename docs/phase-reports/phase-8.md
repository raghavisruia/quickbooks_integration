# Phase 8 report: Regions

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve** (round 4: 0 blockers, 2 issues). The open items are under "Follow-up".

## Phase 7 follow-up items (corrected first)

| # | Item | Correction |
|---|---|---|
| 1 | A transaction could lose the QBO version after a stale token. | `ConflictKept` carries the record that the push read, and `kept()` maps it at once. Test: `test_quickbooks_wins_maps_the_qbo_version_of_a_transaction`. |
| 2 | The retry and the outbound "Try again" pushed inside an older transaction. | Both queue the push job (`outbound.queue_job`), which runs in its own transaction after the lock; a success closes the open outbound item. |
| 3 | `retry_push` caught deadlock and lock timeout errors. | They pass through. |
| 4 | An Excluded master stopped each transaction. | Only a master that the user ignored ("Ignore with a reason") stops it. Test: `test_an_excluded_master_stops_the_transaction`. |
| 5 | The `push` docstring was wrong. | Corrected. |
| 6 | A deleted document left its row Queued. | `push_locked` checks the document after the "nothing waits" check; the row is Failed and not retryable. |
| 7 | "Try again" read the row before the lock. | It reads the row with a lock. |
| 8 | `purchase_lines` sent masters before the tax check. | The check runs first. |
| 9 | Missing tests and a docstring line break. | Tests: two-way off, a deleted document in `retry_push`, the transaction case; the docstring is corrected. |

## Sandbox changes and recordings

- `tests/seed_regions.py` added to the GB, CA, and AU sandboxes, with the marker `QMS-TEST-R`: an invoice with exclusive tax (R1) and one with inclusive tax (R2), dated 2026-11-15; a GB customer with accents (ID 68); and a CA combined tax code with two rates (code 7, through the TaxService endpoint). They stay in the sandboxes. The masters and history fixtures of the three regions were recorded again with them.
- The history scenario now also reads the GeneralLedger report of the history days, so the history fixtures of all four regions were recorded again.
- The new scenario `outbound_region` (`tests/outbound_region_scenario.py`) writes one invoice in the form that the push sends outside the US, in GB, CA, and AU, and voids it. It is in the live check of phases 8 to 10 for those regions (`tests/live.py`, `NOT_US`).

## Scenarios and tests

| ID | Test |
|---|---|
| P8-S01, P8-S02, P8-S03 | `tests/test_regions.py`: `test_p8_s01_to_s03_each_tax_code_maps_and_two_rates_make_two_rows` |
| P8-S04, P8-S05, P8-S06 | `tests/test_regions.py`: `test_p8_s04_to_s06_inclusive_and_exclusive_invoices_have_equal_amounts` |
| P8-S07, P8-S08, P8-S09 | `tests/test_regions.py`: `test_p8_s07_to_s09_the_full_migration_reconciles`; gate step 7 for GB, CA, and AU |
| P8-S10, P8-S11, P8-S12 | `tests/test_regions.py`: `test_p8_s10_to_s12_an_outbound_invoice_has_line_codes_and_an_equal_total` |
| P8-S13 | `tests/test_regions_generic.py`: `test_p8_s13_a_country_with_no_module_maps_its_codes_by_hand` |
| P8-S14 | `tests/test_regions.py`: `test_p8_s14_a_region_only_entity_is_a_region_limit` |
| P8-S15 | `tests/test_regions.py`: `test_p8_s15_a_non_us_company_decodes_accents` |
| P8-S16 | `tests/test_regions.py`: `test_p8_s16_a_sync_of_one_connection_leaves_the_other_alone` |

## What the phase built

- `regions/base.py` and the modules `us`, `gb`, `ca`, `au`, and `generic` (SPEC 7.6): the tax model, the template builder switch, and the region limits.
- The template builder for GB, CA, and AU; a code with no rate is mapped with no template.
- Line-level tax codes on the inbound side (`mappers/transactions/tax.record_codes`), sales lines with no item, and the tax rows of a Purchase journal.
- Opening invoices in a second currency, and the company field "Round Off for Opening".
- `migrate/opening_differences.py` and `migrate/history_ledger.py`: the QBO balances and ledger entries that no record carries.
- `engine/region_limits.py` (P8-S14), and the currency rule of a shared customer or supplier.

## Gate output

The last run of `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 8 --save` (also in `docs/phase-reports/phase-8-gate.txt`):

```
Phase gate for phase 8
[PASS] 1 migrate
[PASS] 2 tests: 384 tests, 0 failures, 0 errors
[PASS] 2b TaxJar site tests: 3 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 140 IDs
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
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 8 GATE: PASS
```

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds. A blocker always needs a fix and a new round.

### Round 1

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: all of the phase code. Result: **Request changes** (3 blockers, 6 issues, 7 nits).

| # | Finding | Fix |
|---|---|---|
| B1 | A difference item took the whole gap between QBO and ERPNext, so R2 and R5 could not catch an error of the app. | Design choice 7 is changed: the gap comes from QBO data only. Test: `test_p8_s07_to_s09_the_full_migration_reconciles` checks the gap amounts. |
| B2 | The push outside the US sent one code on each line, "NON" for no tax, no code on expense lines, and found rates by account. | Design choice 13. Test: `test_p8_s10_a_mixed_rate_invoice_and_a_bill_have_the_code_of_each_line`, and the S10 to S12 test checks the rate IDs. |
| B3 | An open invoice in a second currency lost its item lines (D10), and the company field stayed set. | Design choice 6 is changed. |
| I1 | A lock miss used up a retry. | A lock miss gives the retry back. Test: `test_a_lock_miss_is_no_retry`. |
| I2 | One bad ledger entry stopped the history import. | Each group has a rollback point; an error sends it to review. Test: `test_a_ledger_entry_that_fails_goes_to_review`. |
| I3 | "Post as Journal Entry" posted the new items on today's date, or failed. | A ledger entry item keeps its date; a difference item refuses the action with the reason. Test: `test_a_difference_item_refuses_the_journal_action`. |
| I4 | A foreign open invoice took any account in that currency. | It takes the mapped A/R or A/P account of that currency, else the company default; with B1 fixed, R2 shows a wrong account. |
| I5 | A stale difference item stayed open. | A run with no gap closes the item of its check. |
| I6 | The S10 to S12 test did not check the tax lines. | It compares the rate IDs with the QBO answer. |
| N1 | The module fields `no_tax_code` and `line_codes` were not used. | `no_tax_names` is used by the push outside the US; the US keeps TAX and NON (SPEC 5.5). |
| N2 | A user message named a build phase. | Corrected. |
| N3 | The P8-S16 test checked nothing when no request was made. | It checks that no request reaches the AU realm and that the GB record maps to the GB company. |
| N4 | A ledger entry with no transaction id could merge with another. | It keeps its own group. |
| N5 | A ledger amount on a parent account was not subtracted. | The ledger account (`ledger_for`) is used. |
| N6 | The currency comment gave the wrong reason. | Corrected. |
| N7 | A code with tax on tax becomes "On Net Total". | No sandbox has such a code; it is a known limit. |

### Round 2

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: all of the phase code. Result: **Request changes** (1 blocker, 6 issues, 7 nits). The fixes of round 1 hold, except B2 in part.

| # | Finding | Fix |
|---|---|---|
| B1 | A document with more than one tax code sent the tax lines of one code with the net of all lines. | Design choice 13 is changed: a document with two codes, or a row whose Item Tax Template has no QBO code, goes to review. Test: `test_p8_s10_a_mixed_rate_invoice_and_a_bill_have_the_code_of_each_line`; the S10 to S12 test checks `NetAmountTaxable`. |
| I1 | The rate fit summed the amounts before the discount, and ended with no message. | It sums the net amounts; with no fitting rate the invoice goes to review. Test: `test_round2_the_rate_fit_uses_the_net_amounts_and_can_refuse`. |
| I2 | Rates matched by position with no check. | Position only when each template row has the account of the rate at that place. |
| I3 | A US company set to Generic sent GlobalTaxCalculation and lost InventoryAdjustment. | Design choice 14. Test: `test_round2_a_us_company_set_to_generic_keeps_the_us_facts`. |
| I4 | An item start could take the quantity of another ledger-only entry. | With another ledger-only entry on its stock account, the item start goes to review. |
| I5 | A gap item that the user closed opened again. | Design choice 7: a closed item with the same gap stays closed. Test: `test_round2_a_closed_gap_item_stays_closed`. |
| I6 | A document with no tax sent no GlobalTaxCalculation. | It sends `NotApplicable` and the no-tax code on each line. Same test as B1. |
| N1 | A lock miss gave back a retry on each push. | Only on a Failed row, which only the retry sends. |
| N2 | "Round Off for Opening" takes the round-off account. | It is empty again after the step; the path runs only on a rounding of an opening entry. |
| N3 | The message of a difference item said to ignore it after a posting. | It says to keep the item open. |
| N4 | The `outbound_region` recording cannot show that QBO keeps a tax that differs from its own. | Known limit. |
| N5 | A skipped gap check left its old item open. | It closes the items of its accounts. |
| N6 | `record_codes` did not read the lines of a bundle. | It reads them. |
| N7 | The P8-S16 check passes with no request. | The test also checks that the GB record maps to the GB company. |

### Round 3

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: the round 2 fix. Result: **Request changes** (1 blocker, 4 issues, 3 nits). The round 2 fixes I1, I3, N1, N5, N6, and N7 hold.

| # | Finding | Fix |
|---|---|---|
| B1 | A zero-rated or exempt invoice went out with the "No VAT" code, because the push dropped tax rows of 0. | Outside the US the push keeps tax rows of 0: the document sends its own code, `TaxExcluded`, and the tax 0. Test: the zero-rated case in `test_p8_s10_a_mixed_rate_invoice_and_a_bill_have_the_code_of_each_line`. |
| I1 | The match by position never ran: `tax_map_of` did not read the templates. | It reads them. Test: `test_round3_rates_match_by_position_when_the_accounts_agree`. |
| I2 | The message of a difference item said to keep it open after a posting, so R2 subtracted the gap twice. | It says to post the gap, then resolve the item. |
| I3 | An item that the app closed held back the same gap later. | The app sets the amount 0 on an item that it closes. Test: `test_round3_a_gap_that_the_app_closed_opens_again`. |
| I4 | Two item starts on one stock account blocked each other. | The start of another item does not count. Test: `test_round3_the_start_of_another_item_does_not_block_an_item_start`. |
| N1 | The lock miss read the row status to find a retry. | The retry job sends `counted=True`. Test: `test_a_lock_miss_is_no_retry`. |
| N2 | The rate fit error added a message to the request. | It raises `ValidationError` with no message. |
| N3 | Tests were missing. | Added with the fixes above. |

### Round 4

Reviewer: a fresh subagent with the `frappe-code-review` checklist. Scope: only the round 3 fix. Result: 0 blockers, 2 issues, 3 nits. All round 3 fixes hold. The verdict is **Approve** (SPEC 12). Phase 9 corrects the open items first.

### Follow-up

These items are open. Phase 9 corrects them first.

1. **Issue (round 4 I1).** `tax_map_of` builds the account heads from all tax rows, also rows of 0. A US invoice with one tax row and a charge row of 0 on another account then goes to review. Build the heads from the filtered rows.
2. **Issue (round 4 I2).** Outside the US, a charge row of 0 on an account that is not a tax account stays in the tax rows, and the document goes to review with "matches 0 QuickBooks rates". Keep a row of 0 only when it is on a tax account, with a test.
3. **Nit (round 4 N1).** On a Generic connection, a rate has no account, because Generic builds no templates, so each taxed outbound document goes to review. Fill the rate accounts from the template rows, as the inbound `rate_accounts` does.
4. **Nit (round 4 N2).** When a gap goes back to an amount that the user closed, an open item of another amount stays open. Close the own open item before the early return of `closed_with`.
5. **Nit (round 4 N3).** The retry path with no waiting operation calls `handle()`, which queues the push with no `counted`. Pass `counted` through.

## Screen check

Phase 8 adds and changes no screen. The manual tax mapping of the Generic module (P8-S13) uses the Mapping step of the setup wizard, which keeps its form: the step stays open while a code is "Needs Mapping", and `test_p8_s13_a_country_with_no_module_maps_its_codes_by_hand` checks it.

## Design choices (rule 7)

1. **Region modules.** Each module is one `Region` value: the tax model (transaction or line), if it builds templates, and its limits. The connection selects it from `region_module` (from `CompanyInfo.Country`); an unknown country is Generic.
2. **Line codes on the inbound side.** A record with no document code takes the codes of its lines. Each code must be mapped (D21), and the account of each rate comes from the mapped codes. The template is set when the record has one code.
3. **Inclusive tax.** QBO gives the net line amount on a `TaxInclusive` record, so the import posts net rows and the tax as "Actual" rows, as for exclusive tax.
4. **A code with no rate** (an adjustment code) posts no tax, so the module maps it with no template.
5. **Generic.** The module builds no template. The user maps each code in the Mapping step with ERPNext templates; the rate accounts come from the template rows.
6. **Opening invoices in a second currency.** The invoice keeps its item lines (D10) and posts on the A/R or A/P account that QBO keeps for its currency, else on the company default account. ERPNext sums the rounded base amount of each row, so the app looks for a rate within a few billionths of the QBO rate where the rows sum to the QBO home amount exactly (`fit_rate`). For the cent that is left, the step sets an empty "Round Off for Opening" of the company to its round-off account while it runs, and empties it again at the end.
7. **Differences that QBO holds.** The gap comes from QBO data only: the trial balance of the A/R or A/P account of a currency less its aged rows in that currency (and the employee balances on it), and the trial balance of the stock account less the inventory report total. A gap beyond the tolerance becomes a review item on the account and on the temporary opening account; R2 and R5 subtract it, and an error of the app still shows. A run with no gap closes the item, and an item that the user closed with the same gap stays closed.
8. **Ledger entries with no API record.** The history step reads the GeneralLedger report by month and takes the types that no entity carries (sales tax payments, tax adjustments, item starts, and "Inventory Adjust" outside the US). An item start whose item does not move again becomes a Stock Reconciliation on its date against the account that QBO posts it to; each other entry goes to review with its amount on each account.
9. **Depreciation accounts** get no ERPNext type "Depreciation": ERPNext allows a row on such an account only in a Depreciation Entry, which the opening entry and a QBO journal are not.
10. **Shared parties and currency.** Under D3 a customer or supplier is shared by name only when its currency is the currency of the record: ERPNext refuses an invoice in another currency than the party's.
11. **Region limit.** An InventoryAdjustment in a non-US company goes to review with the category "Region Limit".
12. **Email addresses.** A QBO email that is not a valid address is left out of the contact.
13. **Tax codes on outbound lines outside the US** (`mappers/outbound/region_tax.py`). Each line has the code of the document; a zero-rated or exempt template keeps its code and sends the tax 0. A document with no tax rows sends `GlobalTaxCalculation` `NotApplicable` and the mapped "no tax" code that the region module names (else it goes to review). A row whose Item Tax Template has no QBO code, or another code than the document, sends the document to review, because the override of one code cannot carry the tax of two codes. Expense lines get their code too. Each tax line names its QBO rate by its place in the template when each row has the account of that rate, else by its account when one rate uses it; else the document goes to review.
14. **The country of the QBO company.** The user can set a US company to Generic (SPEC 7.6). The facts of QBO itself (the TAX and NON codes, InventoryAdjustment, no GlobalTaxCalculation, the ledger types) come from `CompanyInfo.Country` (`regions.base.qbo_is_us`), not from the module.

## Earlier tests that changed (rule 4)

- `tests/test_masters_cases.py`, P3-S07: the test used a code with no rate as "a code that the module cannot map". Such a code now has a correct mapping (design choice 4), so the test uses a code whose rate has no account, which the module cannot map.

## VERIFY results

- VERIFY 6 (text encoding): verified in phase 8 with the GB customer with accents. See `docs/api-notes.md`.
- The inclusive amounts, the outbound form outside the US, the TaxService code, and the ledger-only entries: `docs/api-notes.md`, "Phase 8 facts".

## Known limits

- The CA sandbox has no code with two rates of its own; the test code was made with the TaxService endpoint.
- An item start whose item moves again in the history days goes to review, because its start quantity is not in any report that the app reads.
- The US sandbox has no record with an accented character.
- A QBO code with tax on tax (`TaxOnAmountPlusTax`) builds an "On Net Total" template row; no sandbox has such a code.
- A document with more than one tax code goes to review.
- The `outbound_region` recording sends the tax that QBO calculates itself, so it does not show that QBO keeps a different tax (D35); the US recording does.
