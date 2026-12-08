# Brief: write UI-state flows for the QuickBooks integration app

## Goal
Map every screen and state of your flows as an XState machine, capture each state as a screenshot, and report the implicit-state-machine findings. The screenshots go on a review canvas that the product owner reads instead of clicking through the app.

## Read first
- The skill: `/Users/raghav/launchpad/projects/benches/stable/.claude/skills/review-ui-states/SKILL.md` and `references/flows.md`, `references/findings.md` in the same folder.
- The harness (do not edit): `e2e/ui-states/flow.ts`, `capture.spec.ts`, `manifest.ts`, `scene.ts`.
- The finished pattern: `e2e/ui-states/flows/monitor-load.ts` (hold → skeleton, abort → failed, release + Try again → loaded).

App root: `/Users/raghav/launchpad/projects/benches/stable/apps/quickbooks_integration`. Site: `http://quickbooks-demo.localhost:8012` (Frappe v16 + ERPNext, desk routes under `/desk/...`; it holds a real QuickBooks sandbox connection `QBC-0001`, company "Nova Inc", with about 530 sync rows and 5 review items).

## Own only your flow files
Replace the stub `e2e/ui-states/flows/<id>.ts` for each of your flows. You may add helper files named `flows/<id>-*.ts`. Do not edit `flows/index.ts`, the harness, the app code, or other flows. If the harness needs a change, write it under "Harness problems" in your report.

## Rules
- **Read-only on the site.** The scene refuses app methods that write (only `get_*`, `open_*`, `export_rows` pass) and core saves, submits, deletes, `run_doc_method`. Never try to get around it. Never click Save, Submit, Sync now, Retry (the real one), Connect, Disconnect, Pause, Go live, Accept or similar to change data. You may open dialogs, menus, dropdowns and hover cards, type in filters, switch tabs, change the URL.
- To show a state the site's data does not have (an empty list, a failure, a mid-flight write, a disconnected connection), shape the response with `page.route(...).fulfill(...)` from a modified real body (fetch the real one with `route.fetch()` and change fields), or with `scene.hold`. The description says what the user sees; list the shaped states in your report.
- States you cannot reach: `meta.transient: true` and say why in the description.
- Never write a password, token, session id or secret to a file or log. Never print site config.
- Never name the reference app (TaxJar) in code or comments.
- Light theme, 1440 x 900 (the scene's default). A phone-width presentation, if it matters, is its own state or flow, set with `scene.page.setViewportSize`.
- Do not commit, stash, reset or checkout.

## Run
From `e2e/`: `ui-states/run.sh <flow-id>[,<flow-id>]`. It signs in by itself (no password needed). Several agents run at the same time; that is fine, the site is only read. Output: `e2e/ui-states/out/<id>.json` and `out/<id>/<state>.png`. Typecheck: `npx tsc --noEmit -p .` from `e2e/`.

A flow is done when the run passes, every non-transient state has a PNG, you have **looked at every PNG** (Read tool) and each shows what its description says, and `tsc` passes. The common failure is a screenshot of the previous state: end each event step with an `expect` on something only the target state has. `flow.frame(scene, state)` can return a locator to screenshot a dialog or region instead of the viewport.

## Naming
States are what the user sees (`skeleton`, `failed`, `empty`, `filtered`, `retryDialog`, `paused`), events are what the user or the world does (`LOADS`, `FAILS`, `OPEN_FAILED_TAB`, `PICK_COMPANY`). Every state gets `meta.description`, one plain sentence. Flow `source` names the files where the machine lives today. Use the four questions for each request: before the response, failure, empty result, write in flight.

## Report (your final message; you cannot write report files)
1. Per flow: states captured; transient states and why; states that use a shaped response.
2. Harness problems, if any.
3. Findings as JSON, keyed by flow id, in the format of `references/findings.md` (`title`, `detail` with file paths and line numbers, `fix`). Verify each claim in the code. Three accurate findings beat eight plausible ones. Explicit machines that already exist are not findings.
4. Anything in the UI that looked broken in a screenshot (a defect, not a state), with the PNG path.
