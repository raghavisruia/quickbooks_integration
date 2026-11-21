# Phase 3 report: Migrate masters

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve** (round 4: 0 blockers, 1 issue). The open items are under "Follow-up".

## Phase 2 follow-up items (corrected first)

| Item | Correction | Test |
|---|---|---|
| A REST save could change `rate_percent` of a Tax Map row | `rate_percent` is a source field, compared with `flt` at field precision | `test_p2_s06_tax_map_rate_changes_only_through_the_load` |
| PurchaseOrder legacy fields by name were always refused | The profile stores `VendorAndPurchasesPrefs.POCustomField` with the side "purchase". PurchaseOrder names are checked against that side. | `test_p2_s09_purchase_order_legacy_field_uses_the_purchase_names` |
| The wizard reload after "token refused" removed the message | The result has `marked`. The page reloads only when the connection was marked, then shows the message again. | `test_p2_s01_wizard_test_of_the_stored_keys_marks_a_refused_grant` asserts `marked` |
| Path 2 messages showed which company names exist | One message for a missing company and a company the user cannot read | (message change) |
| A second run of path 1 needed the Company create permission | The step checks create only when it will create a company | (permission change) |
| The "Unknown Custom Field" message did not name the profile read | The message says "read the QuickBooks company again" | (message change) |

## Scenarios and tests

| ID | Test |
|---|---|
| P3-S01 | `tests/test_masters.py`: `test_p3_s01_accounts_keep_type_parent_currency_and_state` |
| P3-S02 | `tests/test_masters.py`: `test_p3_s02_parties_with_addresses_contacts_terms_and_parent`. `tests/test_migrate_step.py`: `test_p3_s02_a_quickbooks_manager_can_run_the_masters` |
| P3-S03 | `tests/test_masters_cases.py`: `test_p3_s03_a_masked_tax_id_is_not_stored` |
| P3-S04 | `tests/test_masters_cases.py`: `test_p3_s04_one_name_as_customer_and_vendor_makes_two_records` |
| P3-S05 | `tests/test_masters.py`: `test_p3_s05_service_items_are_non_stock_and_inventory_items_use_fifo`. `tests/test_masters_cases.py`: `test_p3_s05_categories_become_item_groups_and_a_bundle_a_product_bundle` |
| P3-S06 | `tests/test_masters.py`: `test_p3_s06_terms_and_payment_methods`. `tests/test_masters_cases.py`: `test_p3_s06_classes_become_cost_centers_with_their_parent` |
| P3-S07 | `tests/test_masters.py`: `test_p3_s07_each_us_tax_code_has_a_tax_map_row_and_templates`. `tests/test_masters_cases.py`: `test_p3_s07_a_code_the_module_cannot_map_goes_to_the_mapping_step`. `tests/test_wizard.py`: the P2-S06 test asserts that "Load tax codes" maps the US codes. |
| P3-S08 | `tests/test_masters_cases.py`: `test_p3_s08_path_two_pairs_by_exact_name_and_creates_only_the_rest`. `tests/test_migrate_step.py`: `test_p3_s08_accept_needs_a_stored_match_result` |
| P3-S09 | `tests/test_masters.py`: `test_p3_s09_a_second_run_creates_and_updates_nothing`. `tests/test_migrate_step.py`: `test_p3_s09_masters_need_the_earlier_steps` |
| P3-S10 | `tests/test_masters_cases.py`: `test_p3_s10_a_stopped_step_continues_from_its_cursor` |
| P3-S11 | `tests/test_masters.py`: `test_p3_s11_check_r1_passes_for_all_master_entities`. `tests/test_migrate_step.py`: `test_p3_s11_the_step_shows_the_last_stored_r1_result` |
| P3-S12 | `tests/test_masters_cases.py`: `test_p3_s12_a_shared_master_has_one_document_and_two_record_map_rows` |

The US sandbox has no masked tax ID, no category, no bundle, no class, no location, and no name on two party types. The tests for those cases add records by hand in the shape of the recorded records. Their docstrings say so.

## What the phase built

- `engine/mapper.py`: the mapper context, the `Outcome` of a mapper, and `upsert`, which changes a document only when a value differs.
- `engine/record_map.py`: find and store record map rows, and `is_current` (the row holds this sync token and the document exists).
- `mappers/masters/`: one file for each master, inbound only: `account`, `currency`, `tax` (TaxRate, TaxCode), `vendor` (Vendor, TaxAgency), `term`, `payment_method`, `dimension` (Class, Department), `customer_type`, `customer` (with Project for IsProject), `employee`, `item` (Item, Category, Group), and `party_links` (addresses, contacts, masked tax IDs).
- `regions/templates.py`: the US tax templates from a tax code.
- `migrate/masters.py`: the masters step. One Sync Run for each entity with a cursor.
- `migrate/jobs.py`: the masters job and the match job on the long queue, with realtime progress. The masters job stores check R1 at its end.
- `migrate/match.py`: the path 2 match step.
- `reconcile/counts.py`: check R1.
- The tax mapping step: "Load tax codes" runs the TaxRate and TaxCode mappers (`setup/taxes.load_and_map`).
- The Migrate step of the wizard (`public/js/quickbooks_setup/steps_migrate.js`) with a progress bar for each entity, the match table for path 2, and the check R1 result.
- The custom field `qbo_parent_customer` on Customer.

## Gate output

Command: `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 3 --save`

```
Phase gate for phase 3
[PASS] 1 migrate
[PASS] 2 tests: 139 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 37 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 45 files, 0 findings
[PASS] 6 audit conventions: 
    audit_conventions: 0 finding(s)
[PASS] 7 reconciliation: not required before phase 4
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 3 GATE: PASS
```

The full suite ran before the gate: 139 tests, 0 failures, 0 errors. A first gate run after the round 3 fix failed on semgrep (`frappe-cache-breaks-multitenancy` on `frappe.cache.set`). The lock now uses `setnx` with the site-prefixed key and `expire`, and the gate passed.

## Code review

The review rules of SPEC section 12 apply: rounds 1 and 2 read all of the phase code, round 3 and later read only the changes from the last fix, "Approve" is 0 blockers and 2 issues or fewer, and the limit is 4 rounds.

### Round 1: Request changes (2 blockers, 12 issues, 7 nits)

| Severity | Finding | Fix |
|---|---|---|
| Blocker | Path 2: the masters step linked existing records by name, also for pairs the user did not accept, and changed live data. | Path 2 never links by name (`MapperContext.match_by_name`). Only accepted pairs link existing records. `queue_masters` refuses on path 2 until a match decision is stored (`match-accepted`). |
| Blocker | A clash on the record map unique index escaped the savepoint and stopped the job on every run. | `record_map.store` runs inside the savepoint, so a clash fails that record only. Each name fallback checks that no other record of the connection holds the document (`unheld`, `shared_by_name`). A duplicate SKU, category name, or account name gets a free name. |
| Issue | A missing parent, group, term, or account fell back to a default and stayed wrong. | `ctx.require` fails the record when a reference is not migrated. The next run maps it after its dependency. A Failed row is not a lookup result. |
| Issue | Excluded rows counted as finished for good. | `is_current` evaluates Excluded rows again on each run. |
| Issue | The resume cursor counted positions in a list with no fixed order. | A run walks the whole list and skips current records. The cursor is progress only. |
| Issue | The masters job had no failure path and no explicit timeout. | Timeout 3600 s. A failure rolls back, marks the open runs Failed with the reason, logs it, and tells the page, which shows a red alert. |
| Issue | An employee with no birth date got no address and failed on update. | The address sync runs on both paths. Insert and update skip the mandatory rule when there is no birth date. |
| Issue | A second realm overwrote a shared item and dropped the links of a shared address or contact. | A shared item that another connection holds gets only this company's Item Default row. Rows of other companies stay as they are. An existing address or contact keeps its links. |
| Issue | Path 1: a QBO account named like a Standard chart group failed, and the company defaults still pointed at the chart. | `free_name` tries the name, the full name, then a marked name. `after_entity` sets the company receivable and payable defaults to the QBO accounts. |
| Issue | A vendor with the name of a tax agency always failed. | The vendor gets its own supplier with " (Vendor)" in the name. |
| Issue | XSS in the match table. | Each cell is escaped. |
| Issue | Tax rates post to new accounts, not to the QBO tax payable accounts. | Corrected after round 1 on owner instruction: a rate posts to the mapped QBO payable account of its agency ("<agency> Payable", else the realm's only GlobalTaxPayable or SalesTaxPayable account). The rate's record map row keeps no document, because several rates share the account. Only a realm with no payable account gets rate accounts. "Load tax codes" maps the accounts and agencies first. The P3-S07 test asserts the account of each template row. |
| Issue | The match step could pair two QBO accounts with one account, or a leaf with a group. | An account pairs only with the same root type and group flag. A name that occurs twice in QBO gives no pair. |
| Issue | Locations went to an arbitrary Accounting Dimension. | Exactly one enabled dimension is needed. Otherwise the record is Excluded with a reason. |
| Nit | `keys` was not type-checked. | Checked. A wrong shape gives a titled message. |
| Nit | "Load tax codes" could run while a masters job runs. | Refused while a masters job is queued or running. |
| Nit | An existing template with the same title is reused without a row check. | Open. |
| Nit | Terms ignore `DueNextMonthDays` and `Active`. | Open. |
| Nit | The masters step did not require a complete Mapping step. | It requires the steps up to Mapping. |
| Nit | The R1 badge text was not translated. | Translated. |
| Nit | Tax rate accounts are always Liability. | Open (phase 8 regions). |

New tests: `tests/test_masters_rules.py` (6 tests). The P3-S08 test gives its new record no reference, because the test connection has no terms.

### Round 2: Request changes (3 blockers, 9 issues, 3 nits)

Round 2 read all of the phase code again. An earlier round 2 was stopped before its result, and it does not count.

| Severity | Finding | Fix |
|---|---|---|
| Blocker | A realm with more than 200 records never finished: skipped records used up each slice, and every slice walked the finished entities again. | Only mapped records count against a slice. Each job chain has an ID (`Sync Run.cursor_after`), and an entity that the chain finished is not walked again. Test: `test_p3_s10_slices_skip_current_records_and_finished_entities`. |
| Blocker | Path 2: the Mapping step mapped every account before the match step, so accounts could never pair. | On path 2, "Load tax codes" maps only the rates and codes. A rate waits for its payable account, and a template only looks the account up, so the code stays Needs Mapping until the masters step maps the accounts. |
| Blocker | Path 2 with no pairs could never start the migration. | An empty match result is a result. "Create all as new" accepts zero pairs. Accepting with no selected pair asks for confirmation. Test: `test_p3_s08_path_two_can_accept_no_pair`. |
| Issue | Two masters chains could run at once for one connection. | One cache lock for each connection. A second start is refused while the lock exists. Test: `test_p3_s09_a_second_start_is_refused_while_a_chain_runs`. |
| Issue | Path 2: a new Cost Center, Item Group, tax agency supplier, or rate account with a name in use failed on each run. | `free_name` gives a free name: the name, then "(QuickBooks)", then the QBO ID. |
| Issue | The tax mapping step runs in the web request. | Open (follow-up). |
| Issue | A second realm overwrote a shared customer, supplier, or terms template. | A document that another connection holds is not changed. |
| Issue | An accepted Item pair never gets this company's Item Default. | Open (follow-up). |
| Issue | A QBO sub-item failed, because its parent item was used as the item group. | `category_of`: a parent category gives the group. A parent item gives its own group. |
| Issue | The selling price went to a price list of another currency, and a shared item's price was overwritten. | The price is written only when the price list currency is the company currency and no other connection holds the item. |
| Issue | The payable account match used a translated string, and a rate lost its payable account for good after one failure. | A literal "<agency> Payable". A rate waits for a payable account that QBO has but the site has not mapped yet. |
| Issue | A failure before the first run, and any match job failure, were invisible. | `fail_runs` stores a Failed run with the reason. The page shows the last failure as a red alert. |
| Nit | A raw IntegrityError on accepting a pair whose document is held. | Open. |
| Nit | A run killed by the job timeout stays Running. | The lock expires after 2 hours. Open: a "Resume" action. |
| Nit | 50 queue lookups for each poll. | The lock key replaces them. |

Test change: the path 2 P2-S06 test expects the codes to stay Needs Mapping after the load (B2). P3-S07 on path 1 is in `test_masters.py`.

### Round 3: Request changes (1 blocker, 3 issues, 3 nits)

Round 3 read only the changes of the round 2 fix.

| Severity | Finding | Fix |
|---|---|---|
| Blocker | 200 or more records that keep failing (Failed, Excluded, or Synced with no document) used up each slice again, so the chain never ended. | In a resumed run, a record before the old cursor that this run tried already is not tried again (`tried_in_run`). Test: `test_p3_s10_a_resumed_run_does_not_try_its_failures_again`. |
| Issue | The run counters grew on each resume. | Records before the old cursor are not counted again. |
| Issue | The start lock was a check-then-set race. | Redis `SET NX` takes the lock in one step. Test: `test_p3_s09_two_starts_at_once_take_the_lock_once`. |
| Issue | Path 1 renamed a reused tax account. | `free_name` runs only when no record links the account. |
| Nit | The "(Vendor)" name did not use `free_name`. | It does now. |
| Nit | `term.py` linked by name on path 2 and did not check the connection's own rows. | It uses `shared_by_name`, and a new template gets `free_name`. |
| Nit | `fail_runs` closed only Running runs. | It closes every open status. |

### Round 4: Approve (0 blockers, 1 issue, 4 nits)

Round 4 read only the changes of the round 3 fix. The lock change from `set` to `setnx` came after this round started. It keeps the same behaviour.

### Follow-up

Phase 4 corrects these items first.

| From | Severity | Item |
|---|---|---|
| Round 4 | Issue | A rate account that a run linked gets the raw QBO name back on a later update. Keep the stored name, as vendor and term do, and add a test. |
| Round 4 | Nit | Resuming by cursor assumes a stable order. Sort by QBO Id before the entity's own sort, or add `ORDERBY Id`. |
| Round 4 | Nit | The lock is removed and "done" is published before the job commits. Do both after the commit. |
| Round 4 | Nit | A later slice overwrites the lock without checking the chain. Refresh only the lock of its own chain. |
| Round 4 | Nit | No tests for the term and tax rate name branches. |
| Round 2 | Issue | The tax mapping step runs in the web request. Queue it on the long queue. |
| Round 2 | Issue | An accepted Item pair does not get this company's Item Default. |
| Round 2 | Nit | A raw IntegrityError when a pair's document is held. Check `unheld` in `find_pairs` and `still_valid`. |
| Round 2 | Nit | A run killed by the job timeout stays Running until the lock expires. Offer "Resume". |
| Round 1 | Nit | An existing tax template with the same title is reused without a row check. |
| Round 1 | Nit | Terms ignore `DueNextMonthDays` and `Active`. |
| Round 1 | Nit | Tax rate accounts are Liability only (phase 8 regions). |

## Screen check

Script: `scripts/screen_checks/phase_3.py` (run with `QMS_SCREEN_PASSWORD` in the environment). User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none. The check ran on the live US sandbox connection `QBC-0007`, and the masters job ran in the site worker.

| Screen | Action | Screenshot |
|---|---|---|
| Mapping, tax codes | "Load tax codes": each US code is Mapped with its templates | `01-mapping-tax-codes-mapped.png` |
| Migrate, before the run | "Save & continue" from Mapping | `02-migrate-before-run.png` |
| Migrate, running | "Migrate masters": the step shows the running alert | `03-migrate-running.png` |
| Migrate, done | Every entity Completed, check R1 PASS | `04-migrate-done-r1-pass.png` |
| Record Map list | Open the list | `05-record-map-list.png` |

All screenshot paths are under `docs/phase-reports/screens/phase-3/`. The saved screenshot of the finished run is from a second run, so each entity shows "skipped": this is rule R6 on live data. The first live run mapped 90 accounts, 29 customers, 26 vendors, 18 items, 2 employees, 2 tax agencies, 3 tax rates, 2 tax codes, 5 terms, and 7 payment methods, with check R1 PASS.

## Design choices (rule 7)

1. **Mapper writes are system writes.** The endpoint that starts a job checks the write permission on the connection. The job then writes masters with `ignore_permissions`, so a QuickBooks Manager without the Selling, Buying, or Stock roles can migrate. The live check found this: the first run failed with PermissionError for each customer, supplier, item, and employee.
2. **Shared masters by exact name (D3).** Supplier, Customer, Item, Mode of Payment, Payment Terms Template, Customer Group, and Item Group are shared by all companies. A QBO record reuses the ERPNext record with the same exact name when no other record of the connection holds it. Supplier names come from the supplier name on this site, so a second realm with the same vendor name would otherwise fail.
3. **Accounts.** The root type comes from Classification. The account type comes from AccountSubType first (Inventory is Stock, SalesTaxPayable is Tax), then from AccountType. A QBO account with sub-accounts becomes a group. A top-level account goes under the company root of its root type. An account name that is already in the chart gets the full QBO name. A path 1 chart account with the same name and kind is reused.
4. **Tax.** A tax rate posts to the QBO tax payable account of its agency, so check R2 compares one account in each system. A tax code becomes a Tax Map row. For a US company, the code gets a sales template (and a purchase template for purchase rates) with one row for each rate, and the row is Mapped. Other regions come in phase 8, so their codes stay Needs Mapping for the user.
5. **The tax mapping step is in the Mapping step.** "Load tax codes" runs the Account, TaxAgency, TaxRate, and TaxCode mappers, so the Mapping step can be complete before Migrate opens. The request does not write the connection row after the QuickBooks calls (MariaDB error 1020). The completed TaxCode Sync Run marks the codes as loaded.
6. **Item price.** The QBO sales price goes to an Item Price on the default selling price list. The mapper does not use `standard_rate`, because ERPNext inserts that Item Price with the user's permissions.
7. **Employees.** QBO often has no birth date and no gender. The gender is "Prefer not to say" when unknown, and a new employee with no birth date skips the mandatory rule. The joining date is the hire date, else the opening date.
8. **Locations.** A Department goes to the first enabled Accounting Dimension. With no dimension, the record is Excluded with a reason, so check R1 still counts it. The user can map locations to Cost Center instead.
9. **Resume.** The cursor is the number of handled records of the entity, in the mapper's sort order. A run that stops before the end keeps the status Running, and the next run continues from its cursor. A run that ends starts from 0 on the next run, so failed records get another try and current records are skipped.
10. **Jobs read first, then write.** Each job reads its QuickBooks lists, commits, and then writes on a new snapshot (MariaDB error 1020, see phase 2). The masters job commits every 25 records to keep the cursor.
11. **Match step.** The match job stores the pairs on a Sync Run. The page sends only the keys of the chosen pairs. The server takes each pair from the stored result and checks again that the ERPNext record still has that name and that no record map row exists.
12. **Check R1 in the job.** The masters job stores check R1 on a Sync Run of the type Reconciliation. The Migrate step shows the latest result.

## Migrate step defect (owner report)

The masters rows did not show after the job started from the page. The browser showed the cause:

1. "Reload tax codes" maps the accounts too, so it takes some seconds.
2. The tax code badges already said "Mapped" from an earlier load, so the user could continue to Migrate before the load ended.
3. When the slow answer arrived, the step action called `load("mapping")` and pulled the page back to Mapping. The Migrate rows were gone. The load also ran while the masters job ran.

Corrections:

- A step action moves the page only when the user is still on that step (Mapping and Company).
- While the tax codes load, "Save & continue" stays gated with a message.
- The Migrate state reports `job_running`. The page shows "The masters migration is running" and polls until the job ends.
- The page renders the Migrate state into a new container and swaps it in only when the render ends. A render error shows a red alert and goes to the console. Before, `.catch(() => {})` left an empty card with no message.
- An unchanged record counts as skipped, so the counts of a run add up to the records read. Before, a run that read 29 customers and changed none showed "0 created, 0 updated, 0 skipped".

Tests: `test_p3_s10_the_step_says_when_the_masters_job_runs`. `test_p3_s09_a_second_run_creates_and_updates_nothing` asserts that the counts of each run add up to the records read. The browser check asserts that the page stays on Migrate after the start, that the "running" alert shows, and that a new check R1 arrives.

## Earlier tests that changed (rule 4)

- `test_p2_s06_page_state_hides_secrets_and_names_the_current_step`: Migrate is no longer a locked step. The test asserts that Migrate is open and Reconcile is locked.
- `test_p2_s06_each_step_saves_and_the_wizard_opens_at_the_first_incomplete_step`: "Load tax codes" now maps the US codes. The test clears the templates of a code to put it back to Needs Mapping, and asserts the mapping.
- `test_p2_s01_wizard_test_of_the_stored_keys_marks_a_refused_grant`: asserts the new `marked` value.
- The path 2 part of the P2-S06 test expects the tax codes to stay Needs Mapping after the load, because path 2 maps the accounts after the match decision (round 2 blocker B2).

## VERIFY results

No new VERIFY fact in this phase. Fact 8 (phase 2: `Item.AvgCost` is not in a query) still holds. The opening stock rate comes from the valuation report in phase 4.

## Known limits

- ExchangeRate (Currency Exchange) reads its own endpoint and is not migrated yet. The US sandbox has multi-currency off.
- The registry doctype of Department is "Accounting Dimension". The mapper writes the value to the dimension's own document type.
- A QBO account with sub-accounts becomes a group. If such a parent account holds its own balance, phase 4 must post that balance to a ledger account under the group.
- The Migrate step shows the QBO entity names, such as "CompanyCurrency", as labels.
- "Load tax codes" maps the accounts in the web request. A realm with thousands of accounts can make this request slow.
- An existing tax template with the same title is reused without a row check. A changed QBO rate does not reach it.
- The wizard file `quickbooks_setup.js` has 295 lines. A new step must go into its own `page_js` file.
