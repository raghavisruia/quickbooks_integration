# Phase 1 report: Base

Result: **PASS**. All four sandbox regions had a token, so no scenario is blocked. The code review verdict is **Approve** (round 7).

## Scenarios and tests

| ID | Test |
|---|---|
| P1-S01 | `tests/test_oauth.py`: `test_p1_s01_connect_url_has_client_id_scope_redirect_and_state`, `test_p1_s01_callback_refuses_wrong_state`, `test_p1_s01_state_can_be_used_once` |
| P1-S02 | `tests/test_oauth.py`: `test_p1_s02_callback_stores_tokens_realm_and_status`, `test_p1_s02_callback_with_error_keeps_status`. `tests/test_client_edges.py`: `test_p1_s02_saving_the_form_after_connect_keeps_the_tokens` |
| P1-S03 | `tests/test_client.py`: `test_p1_s03_expired_token_refreshes_once_and_stores_new_refresh_token`, `test_p1_s03_two_clients_with_stale_state_make_one_refresh_call`, `test_p1_s03_valid_token_makes_no_refresh_call`. `tests/test_side_connection.py`: `test_p1_s03_client_keeps_the_refreshed_token_without_a_read_through_the_snapshot`, `test_p1_s03_a_401_uses_the_token_that_the_refresh_returned`. `tests/test_client_edges.py`: `test_p1_s03_revoke_sends_json_and_clear_tokens_disconnects` |
| P1-S04 | `tests/test_client.py`: `test_p1_s04_invalid_grant_sets_reconnect_needed_and_stops_jobs`. `tests/test_client_edges.py`: `test_p1_s04_missing_refresh_token_needs_reconnect_without_a_network_call` |
| P1-S05 | `tests/test_errors.py`: `test_p1_s05_classify_each_error_kind`, `test_p1_s05_timeout_and_unreadable_body`, `test_p1_s05_api_error_carries_info_and_code`, `test_p1_s05_server_error_is_retryable_and_validation_is_not` |
| P1-S06 | `tests/test_client.py`: `test_p1_s06_429_waits_and_tries_once_more`, `test_p1_s06_request_rate_stays_under_the_limits`. `tests/test_client_edges.py`: `test_p1_s06_retry_after_header_and_per_minute_limit` |
| P1-S07 | `tests/test_client.py`: `test_p1_s07_metered_calls_count_and_writes_do_not`. `tests/test_client_edges.py`: `test_p1_s07_month_rollover_resets_the_count`, `test_p1_s07_counter_update_is_one_statement_and_the_month_boundary_resets_to_one` |
| P1-S08 | `tests/test_client.py`: `test_p1_s08_each_call_writes_one_log_row_without_secrets`. `tests/test_client_edges.py`: `test_p1_s08_transport_error_writes_an_error_log_row`, `test_p1_s08_non_json_success_body_is_an_api_error`, `test_p1_s08_any_requests_exception_is_a_transport_error`. `tests/test_log_cleanup.py` covers the daily cleanup. |
| P1-S09 | `tests/test_connection.py`: `test_p1_s09_no_decrypted_secret_reaches_the_browser` |
| P1-S10 | `tests/test_connection.py`: `test_p1_s10_unique_company_and_unique_realm`, `test_p1_s10_same_realm_in_another_environment_is_allowed`, `test_p1_s10_empty_company_and_realm_do_not_collide`. `tests/test_record_map.py`: `test_p1_s10_two_outbound_rows_without_qbo_id_do_not_collide`, `test_p1_s10_same_qbo_id_twice_is_refused` |
| P1-S11 | `tests/test_setup.py`: `test_p1_s11_custom_fields_exist_after_install_and_migrate_and_are_gone_after_uninstall`, `test_p1_s11_uninstall_removes_the_role_and_its_assignments`, `test_p1_s11_custom_fields_are_read_only_no_copy_and_prefixed`. `tests/test_client_edges.py`: `test_p1_s11_deleting_a_connected_connection_removes_its_state_and_tokens` |
| P1-S12 | `tests/test_replay.py`: `test_p1_s12_request_with_no_recorded_response_fails`, `test_p1_s12_matching_uses_method_path_query_and_body_hash`, `test_p1_s12_sequence_of_responses_for_one_key` |
| P1-S13 | `tests/test_connection.py`: `test_p1_s13_user_without_manager_role_cannot_call_a_write_method`, `test_p1_s13_manager_role_can_call_the_write_method` |
| P1-S14 | `tests/test_gate.py`: `test_p1_s14_gate_fails_when_a_scenario_id_has_no_test`, `test_p1_s14_audit_fails_when_a_throw_has_no_title`, `test_p1_s14_audit_checks_enqueue_and_whitelist` |
| P1-S15 | `tests/test_live.py`: `test_p1_s15_recorder_reads_company_info_from_the_us_sandbox` (live, runs only when the US token exists) |

## What the phase built

- DocTypes: QuickBooks Settings, Connection, Connection State (shared worker state, a design choice), Record Map, Sync Run, Review Item, Webhook Event, API Log.
- Role `QuickBooks Manager`, made in code from `setup/roles.py`.
- Custom fields `qbo_*` on the seven synced transaction DocTypes, made in code from `setup/custom_fields.py`.
- Auth provider interface (`auth/base.py`) and the own-app provider (`auth/own_app.py`).
- OAuth connect and callback (`api/oauth.py`).
- API client, transport, throttle, call budget, error function, and API log with daily cleanup (`api/`).
- Replay transport, redaction, recorder, scenarios, and live check (`tests/`).
- `scripts/phase_gate.py` and `scripts/audit_conventions.py`.
- Connection form script with the status badge, the secret hints, and the Connect action.

## Gate output

Command: `python apps/quickbooks_migrate_sync/scripts/phase_gate.py 1 --save`

```
Phase gate for phase 1
[PASS] 1 migrate
[PASS] 2 tests: 49 tests, 0 failures, 0 errors
[PASS] 3 scenario IDs: 15 IDs
[PASS] 4 ruff
[PASS] 5 semgrep: 57 files, 0 findings
[PASS] 6 audit conventions: 
    audit_conventions: 0 finding(s)
[PASS] 7 reconciliation: not required before phase 4
[PASS] 8 live check US
[PASS] 8 live check GB
[PASS] 8 live check CA
[PASS] 8 live check AU
PHASE 1 GATE: PASS
```

## Code review

Each round used a fresh subagent with the `frappe-code-review` skill. The author fixed the findings between rounds. The spec allows three rounds. This phase used seven, because rounds 2, 3, and 4 each found a production-only concurrency fault that the test suite could not see on its own, round 5 found an uninstall fault, and round 6 found a wrong note on a VERIFY fact. The owner should read this deviation (SPEC 14.4, item 4).

| Round | Verdict | Blockers | Issues | Nits | What it found |
|---|---|---|---|---|---|
| 1 | Request changes | 0 | 8 | 6 | Empty QBO ID collided on the unique index. Plaintext tokens on the in-memory document. A second worker could refresh with a stale refresh token. Revoke sent a form body. Read-then-write throttle counters. A realm already linked raised an IntegrityError in the callback. The live test reached the network inside the suite. Log cleanup on the default queue. |
| 2 | Request changes | 2 | 3 | 3 | A form save removed the stored tokens, because the token columns held no dummy. The cross-worker read still used the job snapshot. Reconnect Needed did not survive a failed job. A mid-transaction commit. The call counter held a row lock for the length of a job. |
| 3 | Request changes | 2 | 3 | 3 | The access token was read back through the job snapshot after a refresh. The side path rendered values inline, an injection vector on MariaDB. A NULL status on the state row. The recorder wrote the refresh token on the main transaction. The state row was deleted before the link check. |
| 4 | Request changes | 1 | 1 | 2 | The side connection ran REPEATABLE READ, so its read-then-write failed after a concurrent commit. A connected connection could not be deleted because of the links from the state row and the API log. The month boundary of the counter was a check-then-act. A token body without an access token raised a KeyError. |
| 5 | Request changes | 0 | 1 | 2 | Uninstall left role rows on users, so those users could not be saved. Only two requests exceptions became transport errors. The Postgres branch of the counter returned a wrong count. |
| 6 | Request changes | 0 | 1 | 2 | The note on VERIFY fact 6 claimed a charset that the recordings do not carry. The token exchange used the 120 second timeout inside the callback request. Two tests depended on committed site data. |
| 7 | **Approve** | 0 | 0 | 3 | The throwaway company in one test used a country with a regional setup that commits on a fresh site. Two tests were missing from this table. The state row delete ran on the side connection and was not atomic with the connection delete. All three nits were fixed after the approval: the test company is Canadian, the table is complete, and `on_trash` deletes the state row in the same transaction. |

All findings of rounds 1 to 6 are fixed in the committed code. The nit on the 400-line gate limit stays as it is: SPEC 12.1.6 names 400 for the gate, and rule 4.3.16 is a target that the code keeps where it can.

## Screen check

User: `qms-manager@example.com` with the roles QuickBooks Manager and Accounts Manager. Browser: Chromium through Playwright. Console errors: none.

| Screen | Action | Screenshot |
|---|---|---|
| Connection form, new | Open the form | `docs/phase-reports/screens/phase-1/01-connection-new.png` |
| Connection form, saved | Enter the client ID and secret, save | `docs/phase-reports/screens/phase-1/02-connection-saved.png` |
| Connection form, QuickBooks menu | Open the menu, use Connect to QuickBooks. The browser went to the Intuit authorize URL with the client ID and a state value. | `docs/phase-reports/screens/phase-1/03-connection-quickbooks-menu.png` |
| Connection list | Open the list | `docs/phase-reports/screens/phase-1/04-connection-list.png` |
| QuickBooks Settings | Open the single form | `docs/phase-reports/screens/phase-1/05-settings.png` |

## Design choices (rule 7)

1. **Connection name.** The name is `QBC-####`. The company is optional on the row, because the wizard connects before it creates or selects the company (SPEC section 8). An empty company or realm is stored as NULL, so the unique indexes ignore it.
2. **Password columns hold a dummy.** After a connect the two token columns hold `********`, the value that Frappe skips on save. Without it a later save of the form removed both tokens. A regression test saves the form after a connect.
2a. **Realm uniqueness.** The unique index on (environment, realm ID) is made in `on_doctype_update`, so `bench migrate` creates it. The company field has its own unique index from the field flag.
3. **Token storage.** `store_tokens` writes the refresh token first, then the access token, with `set_encrypted_password`. The expiry columns are set with `db_set` and `update_modified=False`, so a background refresh never conflicts with an open form.
4. **Refresh lock.** The client takes a file lock for the connection name, re-reads the expiry from the database, and refreshes only when the token is still expired. A 401 forces one refresh, unless another process already stored a different token.
5. **Request id.** A write without an explicit request id gets a SHA-256 of connection, method, path, and body, cut to 50 characters.
6. **Throttle.** The per-second and per-minute counters live in Redis under the realm ID. The clock and the sleep function are parameters, so tests are deterministic.
7. **Call budget.** The counter lives on the state row. One `INSERT ... ON DUPLICATE KEY UPDATE` statement adds one in the same month or restarts at one in a new month, so two workers never lose a call. The statement commits alone on the side connection.
8. **API log.** A success row is a plain insert. An error row goes through `deferred_insert`, so it survives a rollback. Every stored text passes through `redact`, which removes the known secrets and any bearer, basic, or token-like value.
9. **OAuth callback.** The callback is a GET. It sets `frappe.local.flags.commit`, because a GET does not commit on its own. The state value is bound to the connection and to the user for ten minutes and works one time.
10. **Secret hints.** `get_secret_hints` allows POST as well as GET, because `frm.call` sends a doc method as POST. The method writes nothing and returns only the last four characters.
11. **Recorder connection.** The recorder keeps one `QuickBooks Connection` row for each sandbox realm on the dev site, with no company. The site config token wins when it differs from the stored one. After each run the newest refresh token goes back to the site config.
12. **Fixture format.** One JSON file for each region and scenario with a list of interactions. A request is matched by method, path, query (without `requestid`), and a body hash. A token request stores no body and no body hash.
13. **Synthetic fixtures.** `tests/fixtures/synthetic/oauth.json` and `errors.json` hold the hand-written responses that SPEC 11.4 allows. The sandbox cannot produce a 429, a 5010, a 6210, a 6240, or a 610 on request, so these stay synthetic. The company info response was replaced by the recorded one for the four regions.
14. **Gate semgrep scope.** The gate scans every changed or new Python file of the phase, not only the changed lines. This is stricter than SPEC 12.1.5.
15. **Gate junit parsing.** The Frappe runner writes one XML document for each test category into one file. The gate splits the file and sums the suites.
16. **Side connection and a state table for shared state.** MariaDB 11.8 runs with `innodb_snapshot_isolation` on. A job transaction cannot see a commit by another worker, and a write of its own to a row that changed after its snapshot fails. So the tokens (`__Auth`), the status, the expiry times, and the call counter live in rows that only a side database connection writes (`api/side_db.py`, `api/token_store.py`, the DocType `QuickBooks Connection State`). Each write commits alone and at once. The job transaction never commits (rule 4.3.4) and never writes these rows, so no lock waits and no snapshot conflicts occur. A worker that waits on the refresh lock reads the committed tokens and expiry on a fresh snapshot, so it never refreshes with a rotated token (SPEC 5.1). Reconnect Needed survives a failed job. The `QuickBooks Connection` row keeps copies of the status and the expiry times for the list view and the form: the form refreshes them on load, and the OAuth callback writes them in its own short request. Tests run every side operation on the test transaction and roll back. The side connection runs with READ COMMITTED isolation, because under REPEATABLE READ with snapshot isolation a read followed by a write fails when another worker committed in between, and the lost side transaction would drop a rotated refresh token. It also has a lock wait timeout of 5 seconds, so a conflict fails fast. A probe with two side sessions confirmed the read-then-write after a concurrent commit. The path was exercised by hand with the bench Python outside a test: write, read, counter, status, clear, and side writes while the main transaction held an uncommitted write on the connection row.
16a. **Bound parameters on the side path.** `side_db.sql` runs each query builder object through Frappe's `prepare_query`, so every value is a bound parameter. A rendered literal would let a backslash in a text value, for example an OAuth `error` parameter, break out of the quotes on MariaDB.
16b. **Access token in the client.** The client keeps the token it uses. After a refresh it never reads the token back through the job transaction, whose snapshot cannot see the committed side write. A 401 makes one refresh and the retry sends the returned token.
16c. **State row defaults.** A new state row starts with the status of the connection row. The state row owns every value after that, and a NULL status in it falls back to the row copy.
16e. **Uninstall of the role.** `remove_roles` deletes the role rows on users before it deletes the role, so no user keeps a link to a missing role.
16g. **Token request timeout.** The token endpoint gets a 30 second timeout, so a hung Intuit endpoint cannot hold the OAuth callback request for the full 120 seconds of the API timeout.
16f. **Transport faults.** Every `requests` exception becomes a `TransportError` of kind connection, so a socket that closes mid-body gets a log row and counts as retryable.
16d. **Delete order.** `hooks.py` lists the state row and the API log in `ignore_links_on_delete`, the pattern Frappe uses for its own log DocTypes, so a connected connection can be deleted. `on_trash` deletes the state row in the same transaction, because a delete is a short request and not a job. Frappe removes the `__Auth` rows, and record map rows still block a delete.
17. **Live scenario in the suite.** The test for P1-S15 checks the recording that the gate's live step leaves in `tests/fixtures/US/company_info.json`. The suite itself never reaches the network (rule 4.5.2). The gate's step 8 makes the recording for each region with a token.
18. **Revoke body.** The Intuit revoke endpoint takes a JSON body, the token endpoint takes a form body. `OwnAppProvider._send` has an `as_json` switch.
19. **Jobs stop on Reconnect Needed.** `can_run_jobs` returns False when the status is not Connected or the connection is paused. The phase 6 poll job will check it.

## VERIFY results

See `docs/api-notes.md`. Verified in part in this phase: fact 6, the text encoding of US responses. The recorded responses declare `application/json` with no charset, and the `requests` library assumes UTF-8 for that type. Phase 8 checks the decoding with a recorded accented value. Fact 1, the redirect URI, cannot be verified by the loop, because it needs a browser consent in the Intuit portal. The other facts belong to later phases.

## Known limits

- The cross-worker visibility of the side path (design choice 16) has no two-connection test. A second test connection cannot see the uncommitted rows of the test transaction, so a write from it waits on the gap locks of the uncommitted insert. Also, `IntegrationTestCase.secondary_connection()` leaves the secondary connection active after its first use. The behavior of the client after a refresh is tested in one transaction (`tests/test_side_connection.py`), and the side path was checked by hand with the bench Python.
- `make_custom_fields` runs DDL, which commits the test transaction. The setup tests keep the role test in its own method, so a role removal is never committed by the DDL. On this dev site a run of the earlier form of the test removed the QuickBooks Manager role from the screen-check user once. The role was added back by hand.
- The Postgres branch of the call counter raises `NotImplementedError`. The upsert expression exists for MariaDB only.
- The recorder commits once after it inserts a new sandbox connection, because the insert holds gap locks on the token rows that the side path writes next. The recorder is a command-line tool and never runs inside a request. Rule for later phases: a job must never write the state row or the token rows through its own transaction, and must not save the connection document before it calls the client. A save of a connection with no stored tokens takes a gap lock on the `__Auth` rows of that connection until the transaction ends, so a concurrent token write waits for it.
- The status on the connection list view is a copy. It updates when the form loads, when the OAuth callback runs, or when a later phase mirrors it at the end of a job.
- The sandbox cannot produce the 429, 5010, 6210, 6240, and 610 bodies on request, so these stay synthetic (SPEC 11.4).
- `scripts/phase_gate.py` has 329 lines, over the 300-line target of rule 16 and under the 400-line gate limit.
- The Connection form shows the Connect action only. Test Connection, Pause, Sync Now, and Disconnect come in phase 2 and later.
- Coverage: 88% of the lines in the app modules (620 statements, 76 missed), measured with `bench run-tests --coverage` and `coverage report` over `quickbooks_migrate_sync/` without the tests. `tasks.py` and the settings validation got tests after this measurement.

## Tools added to the bench environment

`freezegun`, `unittest-xml-reporting`, `coverage`, and `playwright` (Python) were installed into `env/` for the tests, the junit report, the coverage report, and the screen check.
