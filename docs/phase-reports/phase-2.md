# Phase 2 report: Setup wizard and mapping base

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve with follow-up** (round 11: 0 blockers). The follow-up items are at the end of the code review section.

## Scenarios and tests

| ID | Test |
|---|---|
| P2-S01 | `tests/test_wizard.py`: `test_p2_s01_connection_test_success_wrong_keys_and_no_network`, `test_p2_s01_connection_test_without_a_token_says_connect_first` |
| P2-S02 | `tests/test_wizard.py`: `test_p2_s02_company_profile_read_sets_the_fields_from_recorded_data`, `test_p2_s02_generic_region_choice_survives_a_profile_read` |
| P2-S03 | `tests/test_wizard_rules.py`: `test_p2_s03_opening_date_follows_the_cutover_and_history_dates` |
| P2-S04 | `tests/test_wizard.py`: `test_p2_s04_path_one_creates_the_company_from_the_profile`, `test_p2_s04_path_two_refuses_a_currency_that_differs` |
| P2-S05 | `tests/test_wizard_rules.py`: `test_p2_s05_readiness_lists_the_standing_items_and_each_name_collision` |
| P2-S06 | `tests/test_wizard.py`: `test_p2_s06_each_step_saves_and_the_wizard_opens_at_the_first_incomplete_step`, `test_p2_s06_connect_step_saves_a_new_connection_and_keeps_the_secret_on_an_empty_field`. `tests/test_setup_page.py`: `test_p2_s06_page_state_hides_secrets_and_names_the_current_step`, `test_p2_s06_save_mapping_refuses_a_tax_map_row_of_another_connection` |
| P2-S07 | `tests/test_wizard_rules.py`: `test_p2_s07_mode_cannot_change_to_sync_before_migration_and_reconciliation` |
| P2-S08 | `tests/test_wizard_rules.py`: `test_p2_s08_registry_orders_by_dependency_and_refuses_a_cycle` |
| P2-S09 | `tests/test_wizard_rules.py`: `test_p2_s09_field_map_accepts_a_legacy_custom_field_and_refuses_a_missing_field` |
| P2-S10 | `tests/test_wizard_rules.py`: `test_p2_s10_wizard_page_exists_with_a_loading_and_an_empty_state_for_each_screen`, plus the browser check below |

`tests/test_setup_page.py` also has `test_p1_s13_reader_can_read_the_state_and_cannot_run_a_write_step` for the new write endpoints.

## What the phase built

- Recorder scenarios `company` (CompanyInfo and Preferences) and `masters` (14 list entities), recorded for US, GB, CA, and AU.
- The Setup page `quickbooks-setup` with the steps Connect, Company, Dates and Mode, Readiness, and Mapping. The later steps show as locked.
- The connection test, the company profile read, the region selection, the readiness check, and the tax map sync (`setup/`).
- The DocTypes QuickBooks Field Map and QuickBooks Tax Map.
- The mapper registry (`engine/registry.py`) with the master declarations (`mappers/__init__.py`).
- The workspace QuickBooks and the app sidebar with the sections Setup, Tracking, Reports, and Settings.
- The Connection form actions Connect, Test Connection, Pause or Resume, Sync Now (disabled with a reason until phase 6), and Disconnect.
- `api/query.py`, shared by the recorder and the app, so a replay matches the statements.

## Gate output

Command: `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 2 --save`

```
Phase gate for phase 2
[PASS] 1 migrate
[PASS] 2 tests: 105 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 25 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 39 files, 0 findings
[PASS] 6 audit conventions: 
    audit_conventions: 0 finding(s)
[PASS] 7 reconciliation: not required before phase 4
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 2 GATE: PASS
```

## Code review

The owner first removed the limit of 3 review rounds and asked for rounds until a fresh reviewer gave "Approve" with 0 issues. Rounds 1 to 10 each read the whole phase diff. Each fresh reviewer found new edge cases, so the loop did not end. The owner stopped a round before its result, and that round does not count. The owner then set new review rules, now in SPEC section 12: "Approve" is 0 blockers and 2 issues or fewer, open items go to "Follow-up", and the limit is 4 rounds for each phase. For phase 2, one more reviewer (round 11) read only the changes of the round 10 fix.

Each round had a new reviewer subagent that loaded `frappe-code-review`. The fixes came from the main loop, not from the reviewer.

### Round 1: Request changes (0 blockers, 9 issues, 6 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | A REST save could set `migration_complete`, `reconciled`, or `company` and skip D2. | `setup/connection_rules.py`: `check_step_fields` refuses a change to a step field unless a wizard step sets `flags.qbo_step`. |
| Issue | Path 1 linked any existing company with the QBO name, which can hold live data. | Path 1 reuses a company only when this connection created it. Otherwise the user must take path 2. |
| Issue | `set_company` did not check the Company permission. A company change kept the old defaults and templates. Path 2 accepted any currency before the profile was read. | A permission check, a required profile, and `company_change_values`: clear the old defaults and templates, and refuse a change after the migration starts. |
| Issue | The company filters of the accounts, warehouse, and tax templates existed only in the browser. | `check_mapping_links` on the connection, `validate_company` on the Tax Map. |
| Issue | A company with no tax codes could never complete Mapping. | New field `tax_codes_loaded_on`. Mapping is complete when the codes are loaded and none needs mapping. |
| Issue | The name collision check raised KeyError when names differed only in case or trailing spaces. | The check keys each name stripped and case-folded. |
| Issue | The revoke skipped the provider interface, used the snapshot token, and the form ignored a failed revoke. | `get_provider(connection).revoke(connection, committed_token)`. `revoked` is None, True, or False, and the form shows an orange message for False. |
| Issue | "Save & continue" left an unhandled promise rejection on a server error. | A `.catch` after the save chain. |
| Issue | The page script had 484 lines (rule 16). | The step renderers moved to `public/js/quickbooks_setup/` through `page_js`. The page file has 276 lines. |
| Nit | The `status` field had the `default` key twice. | Removed one. |
| Nit | The registry set `_loaded` before the import and ignored an unknown dependency. | The flag is set after the import. An unknown dependency raises. |
| Nit | The connection test put raw exception text in the user message. | The detail goes to the error log. The message is one sentence. |
| Nit | `default_cutover_date` ran one query for each fiscal year and included disabled years. | One query for the company links, and `disabled: 0`. |
| Nit | The page used `frappe.show_alert`. | `frappe.ui.toast`. |
| Nit | A Field Map row accepted any entity and table or password fields. | The entity must be registered or a D27 transaction. Table, password, attach, and read-only fields are refused. |

New tests: `tests/test_connection_rules.py` (9 tests), and `test_p2_s04_company_change_clears_the_mappings_of_the_old_company` in `tests/test_wizard.py`.

### Round 2: Request changes (0 blockers, 6 issues, 5 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | A connection save could write the token rows in `__Auth`, and `keep_stored_tokens` read them through the request snapshot. | `validate` sets `flags.ignore_save_passwords` for the two token fields. `keep_stored_tokens` (phase 1) is removed. Only `api/side_db.py` writes tokens. |
| Issue | The step field list left out the readiness and profile fields, so a REST save could accept the readiness or change the QuickBooks currency. | `STEP_FIELDS` now has `readiness_accepted`, `readiness_report`, and the six profile fields. |
| Issue | Step writes used `update_modified=False`, so a stale form save put back old values. | The step writes now update `modified`. A stale form gets the standard "modified after you opened it" refusal. |
| Issue | A Field Map row could target any DocType. | The doctype must be the registry doctype of the entity, or the SPEC 6.2 doctype of a D27 transaction. |
| Issue | The readiness check read every QuickBooks list inside the web request. | `queue_readiness` enqueues `readiness.readiness_job` on the long queue with a `job_id`, `deduplicate`, and `enqueue_after_commit`. The page polls the state. A failed job stores one "check failed" item, and Accept refuses it. |
| Issue | The step action calls had no rejection handler. | Each action call ends with `.catch`. `frappe.xcall` shows the server message. |
| Nit | Pause, Resume, and Disconnect discarded unsaved form changes. | Disabled with a tooltip when the form has unsaved changes. |
| Nit | Disconnect was hidden for "Reconnect Needed". | Shown for "Connected" and "Reconnect Needed". |
| Nit | The dates could change after the migration started. | `check_dates_fixed` in `validate`. |
| Nit | The tax codes empty state could not tell "loaded, none" from "not loaded". | The page reads `tax_codes_loaded_on`. |
| Nit | `save_connect` cleared the client ID when none was sent. | The client ID changes only when a value comes. |

New tests: six more tests in `tests/test_connection_rules.py`.

### Round 3: Request changes (0 blockers, 4 issues, 2 nits)

The round 3 reviewer also ran `phase_gate.py 2`. That run is outside the allowed commands and rotated the sandbox tokens. The recorder wrote the new tokens back, so no harm followed. Later reviewers have an explicit rule against it.

| Severity | Finding | Fix |
|---|---|---|
| Issue | A new connection could link any company on insert and skip the path 2 currency check. | The `company` field is read-only on the form. A new document without `flags.qbo_step` gets no company. The form fills a Link named `company` from the user default, so the rule clears the value and does not refuse it. A new profile read checks the currency of a linked company again (`check_linked_company_currency`). |
| Issue | `region_module` accepted any value. | `check_region_module`: the region of the QuickBooks country, or Generic (SPEC 7.6). |
| Issue | Disconnect could race a token refresh, so the refresh could store tokens again after the clear. | `revoke_connection` reads, revokes, and clears inside the `qbo_refresh_<name>` file lock of the client. |
| Issue | The connection test never marked a refused grant, and it gave one message for keys and token. | `mark_auth_failure` is off only for keys typed into the form. `errors.py` keeps the OAuth error code. `invalid_client` asks for the keys. Any other refusal asks for a new consent (`token refused`). |
| Nit | The Field Map did not compare the QuickBooks value type with the ERPNext field type. | `COMPATIBLE_TYPES` table. |
| Nit | Class and Department Field Map rows ignored the D26 targets. | The allowed doctype comes from `class_target` or `location_target`. |

New tests: `tests/test_setup_rules.py` (5 tests).

### Round 4: Request changes (0 blockers, 2 issues, 3 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | The readiness job read the lists for minutes inside one snapshot, so its report write could fail with error 1020 and leave the page waiting. | `readiness_job` commits after the reads (`read_lists`) and writes the report from a new snapshot (`store_report`). A failure rolls back, then `record_failure` stores one item. A worker may commit. SPEC 4.3 rule 4 covers lifecycle code only. |
| Issue | The wizard sends the stored client ID back, so a wizard test never marked a refused grant. | Keys count as form keys only when the secret is sent or the client ID differs from the stored one. |
| Nit | `load()` had no rejection handler. | A `.catch` shows the empty state. |
| Nit | A new readiness run showed the old report under the loading state. | `poll_readiness` clears the old report and the readiness status before the first render. |
| Nit | Three error messages did not give the cause first and then the action (rule 15). | Rewritten. |

New test: `test_p2_s01_wizard_test_of_the_stored_keys_marks_a_refused_grant`. The job test now runs the read and `record_failure` separately, because the job commits and rolls back. The browser check runs the real job through the worker.

### Round 5: Request changes (0 blockers, 3 issues, 2 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | Frappe renders a group button as a link, so the "disabled" state of the form actions did not hold. A test with an unsaved client ID could mark a healthy connection "Reconnect Needed". | Each form action calls `require_saved`, which refuses on unsaved changes. The doc methods `test_connection`, `set_paused`, `disconnect`, and `get_connect_url` work on `self.stored()`, the saved row, not the browser copy. Sync Now explains in its handler that it comes later. |
| Issue | A tax code with sales and purchase rates counted as mapped with one template. | `templates_complete()` requires a template for each side of `tax_type`. An explicit "Mapped" without them is refused. |
| Issue | One failed poll left the Readiness step in the running state until a browser reload. | The poll chain resets the state in its `.catch`. `load()` resets it too. |
| Nit | The "takes longer than usual" warning showed when the user left the step. | The warning shows only after the last try, and only on the step. |
| Nit | A REST save could set the status copy. | `keep_mirrored_state` copies the mirrored fields from the committed token state on each save. A new row starts Not Connected. |

New tests: two more in `tests/test_setup_rules.py`. One test in `test_connection_rules.py` now sets `tax_type`, because a row with no type needs both templates.

### Round 6: Request changes (0 blockers, 4 issues, 3 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | A reconnect that picked another QuickBooks company kept the setup of the old realm. A REST save could change `realm_id`. | `_finish_connect` refuses another realm when the connection has a profile or a company, and records the reason in `last_error`. `realm_id` is a step field. |
| Issue | Class and Department Field Map rows required the literal doctype "Accounting Dimension". | `dimension_doctypes()`: for the target Accounting Dimension, the document type of each enabled dimension. The registry doctype of a master is phase 3 work. |
| Issue | A legacy custom field row passed for any entity and any DefinitionId. | `validate_legacy_field`: the six entities of SPEC 5.5, and DefinitionId 1 to 3. |
| Issue | The cached page kept a step that was no longer open. | `load()` keeps the step only when it is open. Else it lands on the first incomplete step. |
| Nit | An unknown connection name showed "No QuickBooks connection yet". | `setup_state` falls back to the first readable connection. A failed load shows an error state with "Try again". |
| Nit | A double click on "Load tax codes" could race on the unique index. | One load at a time (`tax_loading`). |
| Nit | The OAuth callback always opened the connection form. | The state entry keeps `return_to`. A connect from the wizard returns to the wizard. |

Test changes: `test_oauth.py` reads the connection from the state entry, because `pop_state` now returns the whole entry. A P1-S02 test sets `realm_id` with `db_set` after the insert, because the realm is a step field. The P2-S06 test of an unknown connection name expects the fallback to the first readable connection. The recorder sets `flags.qbo_step` and the country when it creates its sandbox connection. New tests: three more in `tests/test_setup_rules.py`.

### Round 7: Request changes (0 blockers, 1 issue, 3 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | A pasted client ID with spaces counted as the stored ID but went to Intuit with the spaces, so a test could mark a healthy connection "Reconnect Needed". | `run_connection_test` strips the form keys once and uses the same values for `form_keys` and the provider. |
| Nit | The realm check ran after the code exchange, so a refused realm still got a grant. | `realm_refusal` runs before `exchange_code`. |
| Nit | Duplicate copied the step fields and then failed the step field rule. | `no_copy` on each step field, `opening_date`, `connected_on`, and `region_module`. |
| Nit | A reader saw the write actions on the form. | `add_buttons` returns early without the write permission. |

New tests: two more in `tests/test_setup_rules.py`.

### Round 8: Request changes (0 blockers, 2 issues, 3 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | A QuickBooks failure in "Read QuickBooks company" or "Load tax codes" reached the user as an HTTP 500 with no title. | `wizard.quickbooks_errors()` turns an auth error, an API error, or a transport error into one titled sentence. After a failure the page reads the state again, so a refused token locks the later steps. |
| Issue | The wizard's Connect button used the saved keys, not the keys on the screen. | `connect()` saves changed keys first, then asks for the authorize URL. |
| Nit | The wizard saved a pasted secret with its spaces but tested it without them. | `save_connect` strips the secret and the verifier token. |
| Nit | The collision text showed internal labels such as "ERPNext Supplier". | `kind_label`: translated "Supplier in ERPNext" and "Customer in QuickBooks". |
| Nit | The callback wrote `realm_id` without a new `modified`, so a form open in another tab failed with "Realm ID changes only through QuickBooks Setup". | The realm and `connected_on` update `modified`. The mirrored state fields do not. |

New tests: two more in `tests/test_setup_rules.py`.

### Round 9: Request changes (0 blockers, 1 issue, 3 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | A failed connect attempt returned to the wizard with no reason on the screen. | The Connect step shows `last_error` as a red alert with a title. A failed callback adds `&step=connect` to the wizard URL, so the wizard opens that step. |
| Nit | Before the profile read, the region error said "select Generic or Generic". | A region needs a read profile first, with its own message. |
| Nit | One code that changed its side stopped the whole tax code reload. | `upsert_tax_map` moves such a code back to Needs Mapping. |
| Nit | The form kept the old status after a test. | The form reloads after the test. |

New test: `test_p2_s06_reload_moves_a_code_with_a_new_side_back_to_needs_mapping`. The realm test also checks the Connect step in the return URL.

### Round 10: Request changes (0 blockers, 1 issue, 4 nits)

| Severity | Finding | Fix |
|---|---|---|
| Issue | The QuickBooks values of a Tax Map row (connection, code ID, name, tax type, rates) could change in the desk form, so a Both code could pass as mapped with one template. | These fields are read-only, `connection` is set only once, and `validate_source_fields` refuses a change unless the tax code load sets `flags.qbo_tax_sync`. |
| Nit | A user without Company permission got Frappe's untitled refusal in the Company step. | `check_company_permission` runs first and gives one titled sentence. Path 2 gives a titled refusal for a company the user cannot read. |
| Nit | A wizard test that found a refused grant left the old status on the page. | The page reads the state again after a `token refused` result. |
| Nit | A comment sat above the wrong constant. | Moved. |
| Nit | A legacy path `CustomField[Name=...]` passed for a name that QuickBooks does not define. | After the profile read, the name must be one of the stored custom field names. |

Test changes: tests that insert Tax Map rows set `flags.qbo_tax_sync`, because those rows stand in for rows of the load. New tests: `tests/test_tax_and_field_rules.py` (3 tests).

### Round 11: Request changes (0 blockers, 3 issues, 3 nits), final verdict Approve with follow-up

This round read only the changes of the round 10 fix. It found no blocker. Phase 2 had more than the 4 rounds that the new rules allow, so the verdict is **Approve with follow-up**. Phase 3 corrects the items below first.

### Follow-up

| Severity | Item | Planned fix |
|---|---|---|
| Issue | `rate_percent` of a Tax Map row comes from QuickBooks, but a REST save can change it. | Add it to `SOURCE_FIELDS`, and compare at field precision with `flt`. |
| Issue | After the profile read, a PurchaseOrder legacy field by name is always refused, because the profile stores only the sales custom fields. | Store `VendorAndPurchasesPrefs.POCustomField` too, and check PurchaseOrder names against the purchase list. |
| Issue | After a "token refused" result, the wizard reload removes the result message and the typed keys, also when the connection was not marked. | The server returns `marked`. The page reloads only when the connection was marked, and shows the message again after the reload. |
| Nit | Path 2 checks that a company exists before the permission check, so the messages show which company names exist. | Check the permission first, or give one message for both cases. |
| Nit | A second run of path 1 needs the Company create permission even when it reuses the linked company. | Check create only when the step will create a company. |
| Nit | The "Unknown Custom Field" message does not say that the names come from the last profile read. | Add "read the QuickBooks company again" to the message. |

## Screen check

Script: `scripts/screen_checks/phase_2.py` (run with `QMS_SCREEN_USER` and `QMS_SCREEN_PASSWORD` in the environment, so no password is in the repository). User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none. The check ran against the live US sandbox connection `QBC-0007` on the dev site.

The owner asked for two changes before the review:

- The setup page copies the layout of the TaxJar Integration setup page: the Espresso progress bar with step captions, one large title for each step, cards, and a footer with "Back" and "Save & continue".
- Five screen defects, each with a test:

| Defect | Correction | Server test | Browser check |
|---|---|---|---|
| (a) "Existing company" showed for the path "New Company" | A "New company / Existing company" toggle. Each path shows only its own field. | — (browser only) | `company()`: the field is hidden for New Company and visible for Existing Company |
| (b) The stock value tolerance showed an error icon | The item is a warning when items track quantity, else information. | `test_p2_s05_stock_tolerance_is_a_setting_with_no_error_icon` | `readiness()`: the severity matches the count, and the alert is not red |
| (c) The stepper cut "Dates and Mode" | The step captions wrap, so the full label shows. | — (browser only) | `stepper_labels()`: the label text is complete and not clipped |
| (d) The form title showed a "null" badge after the first save | The status defaults to "Not Connected" (JSON default and `keep_mirrored_state`). | `test_p1_s09_new_connection_returns_a_status_for_the_form_title` | `connection_form()`: the badge after the first save is "Not Connected" |
| (e) The temporary opening account had no default and no help | The default is the Temporary account of the company, with a help text. | `test_p2_s06_mapping_step_gets_the_temporary_opening_account_of_the_company` | `mapping()`: the field holds the default and shows the help text |

| Screen | Action | Screenshot |
|---|---|---|
| Workspace and sidebar | Open the QuickBooks workspace | `00-workspace.png` |
| Wizard, empty state | No connection | `01-wizard-empty-state.png` |
| Wizard, loading state | Skeleton while the state loads | `02-wizard-loading-state.png` |
| Connect | Open the step | `03-connect.png` |
| Connect, tested | Test connection against the sandbox | `04-connect-tested.png` |
| Company | Read the QuickBooks company | `05-company-profile.png` |
| Company, path 2 | Select "Existing company" | `05b-company-existing-path.png` |
| Dates and Mode | Save the company (path 1) | `06-dates.png` |
| Readiness, before the check | Save the dates | `07-readiness-empty.png` |
| Readiness | Run the readiness check (background job) | `08-readiness.png` |
| Mapping | Accept the readiness | `09-mapping.png` |
| Mapping, tax codes | Load the tax codes | `10-mapping-taxes.png` |
| Locked step | Open Migrate | `11-locked-step.png` |
| Connection form | Open the QuickBooks menu | `12-connection-form-menu.png` |
| Connection form, new | Save a new connection | `12b-connection-form-new.png` |
| Tax Map list | Open the list | `13-tax-map-list.png` |

All screenshot paths are under `docs/phase-reports/screens/phase-2/`.

## Design choices (rule 7)

1. **Step completion comes from data.** Each step is complete when its data exists: a connected status, a company, a cutover date, an accepted readiness report, and a temporary opening account with every tax map row mapped or ignored. The wizard opens at the first step that is not complete. A step can run again, because each action is an upsert.
2. **Connection test.** The test refreshes the token with the keys from the form and reads CompanyInfo. The rotated refresh token is stored, because Intuit would otherwise lose it. The form values are not saved. The client runs in probe mode, so wrong keys never mark a healthy connection as Reconnect Needed. The result kinds are ok, not connected, wrong keys, no network, and error.
3. **Doc methods from the page.** A doc method called with a partial document fails Frappe's timestamp check, so the page calls page-level methods (`test_connection`, `connect_url`) that load the document by name and check the write permission.
4. **Path 1 chart of accounts.** The new company gets the ERPNext Standard chart. Phase 3 maps the QBO accounts onto it and creates the missing ones. ERPNext needs a chart to create a company, and the QBO accounts are not known before the masters step.
5. **Path 1 country.** QBO gives an ISO code. The company gets the Country whose code matches.
6. **Readiness items.** Masked tax IDs, payroll, bundles, and the stock tolerance are standing items with the count from the data. A name collision is a QBO party name that exists in ERPNext as a different party type, or one name on two QBO party types. The sandbox data has no masked tax ID, no bundle, and no collision, so the test adds an ERPNext supplier that matches a recorded customer name.
7. **Tax map rows.** The mapping step loads the QBO tax codes and rates into Tax Map rows with the status Needs Mapping. The user maps a sales or purchase template, or ignores the code. The automatic US mapping and the template creation come in phase 3 (P3-S07).
8. **Region selection.** The module is US, GB, CA, or AU from `CompanyInfo.Country`, else Generic. A user choice of Generic survives a later profile read.
9. **Default cutover date.** The last day of the latest Fiscal Year that ended before today. With no such fiscal year the field stays empty and the user selects a date.
10. **Query statements in one place.** `api/query.py` builds every query statement. The recorder scenarios use the same functions, so a replay matches the exact text.
11. **Live recordings change.** The gate's live step records `company` and `masters` again for each region on every run. A recording holds a token call only when the stored token had expired, so the wizard tests add a synthetic refresh response.
12. **Mode step in the dates step.** Saving the dates moves the mode from Not Started to Migrate. The sync modes stay refused until the migration is complete and reconciled (D2).
13. **Pause and Disconnect.** Pause is a flag on the row. Disconnect revokes the refresh token at Intuit when one exists and clears the stored tokens. A failed revoke is logged and the tokens are still cleared.
14. **Page permissions.** The page is open to System Manager, QuickBooks Manager, and Accounts Manager. Every write endpoint checks the write permission on the connection. The state endpoint strips the four secrets and adds the last four characters of the client secret and the verifier token.

15. **TaxJar layout (owner instruction).** SPEC section 8 names `frappe.ui.stepper`. The owner asked for the layout of the TaxJar setup page, so the page uses `frappe.ui.Progress` (intervals) with step captions. The step renderers are in `public/js/quickbooks_setup/` and load through `page_js`, so each file stays under 300 lines.
16. **Step fields.** Only the wizard steps and the connect flow change the company, the profile, the realm, the readiness, the tax code marker, and the migration flags (`setup/connection_rules.py`). They write with `db_set` or set `flags.qbo_step`. Frappe does not take `flags` from REST.
17. **Token rows.** A connection save never writes the token rows (`ignore_save_passwords`). It copies the state fields from the committed token state. Only `api/side_db.py` writes tokens.
18. **Readiness as a job.** The check runs on the long queue. It commits once after its QuickBooks reads, then writes the report from a new snapshot. A failure stores one "check failed" item.
19. **Path 1 reuse.** Path 1 reuses a company only when this connection created it. Another company with the QuickBooks name goes through path 2.
20. **Tax codes.** A code is mapped when each side of its `tax_type` has a template. The QuickBooks values of a row change only through the load (`flags.qbo_tax_sync`). `tax_codes_loaded_on` tells "loaded, none" apart from "not loaded".
21. **Connection test kinds.** `invalid_client` gives "wrong keys". Any other refusal gives "token refused" and marks the connection Reconnect Needed, unless the keys came from the form.

## Earlier tests that changed (rule 4)

- `test_p2_s05_readiness_lists_...`: the stock tolerance severity changed from "action" to "warning", because the owner said the tolerance is a setting (defect b).
- `test_p2_s10_wizard_page_exists_...`: it reads the page script and the `page_js` files, because the step renderers moved. The assertions are the same.
- `test_p2_s04_path_one_creates_the_company_from_the_profile`: the profile gets a test name, because path 1 no longer takes over an existing company that the connection did not create. The test also asserts that refusal.
- `test_p2_s06_each_step_saves_...`: an unknown connection name now falls back to the first readable connection.
- `test_oauth.py` (phase 1): `pop_state` returns the whole state entry, so the test reads `["connection"]`. A P1-S02 test sets `realm_id` with `db_set` after the insert, because the realm is a step field.
- `keep_stored_tokens` (phase 1) is removed. `ignore_save_passwords` replaces it. The phase 1 test of a form save after connect still passes unchanged.

## VERIFY results

See `docs/api-notes.md`. Fact 5: `Preferences.AccountingInfoPrefs` is readable, and the `BookCloseDate` key is absent in all four sandboxes, because none has a close date. Fact 8: `Item.AvgCost` does not come back in a query, so the opening stock rate must come from the valuation report (D14).

## Known limits

- The wizard tests use the recorded sandbox realm with the Production environment, so they never collide with the recorder's own Sandbox connection on the site. The replay ignores the host.
- Creating a US company in a test runs the ERPNext US regional setup. On this site a second US company skips its DDL. On a fresh site with no US company, that setup would commit the test transaction.
- The Field Map validation checks the entity, the doctype, the field type, and the legacy field names. The checks against the full QBO schema come with the mappers in phase 3 and phase 9.
- `quickbooks_setup.js` has 295 lines and `setup/wizard.py` has 291. Phase 3 must split them before it adds a step.
- The registry doctype of Class and Department is a fixed value. Phase 3 makes it follow the D26 targets.
- The setup page module itself is covered through the wizard tests and the three endpoint tests. Coverage of the app modules after this phase: 86 percent of the lines (tests excluded) before the endpoint tests were added.
- The live gate step rewrites the recorded fixtures on each run, so the fixture files change when the sandbox data changes.
