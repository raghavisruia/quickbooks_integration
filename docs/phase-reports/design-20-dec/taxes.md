# Taxes step: "Match Your Taxes" (design of 20 Dec 2026, OI-17 and OI-18)

**Purpose:** the Taxes step of the setup now shows the tax codes as the canvas "Setup · Match Your Taxes" shows them, and asks the user only about the items that need a choice. The TaxJar parts of OI-18 and OI-20 are not in this build (deferred by the owner).

**Where to see it:** `http://quickbooks.localhost:8012/desk/quickbooks-setup?connection=QBC-0533&step=taxes`. QBC-0533 is a demo connection, "Harbor Supply (Demo)", with generic US tax data (11 codes in 5 states). It has no QuickBooks sign-in; it only shows the step. The "DC" item is left open, so you can try a choice.

## Screens

The left column is the build. The right column is the same state on the canvas (`#play-MapTaxes`). The canvas shows the client data of the design; the build shows the demo data.

| State | Build | Canvas |
|---|---|---|
| Pending to Review: figures, tabs, the first card | ![](screens/taxes/01-pending-top.jpg) | ![](screens/taxes/canvas/c01-pending-top.jpg) |
| Repeated Names card (final look: the input fills the cell, the company suffix follows it) | ![](screens/taxes/01b-name-card-final.jpg) | ![](screens/taxes/canvas/c02-pending-names.jpg) |
| Agency Accounts: the QuickBooks account, the account ERPNext uses now (struck), the picker | ![](screens/taxes/02-pending-agency-accounts.jpg) | (canvas: under the Repeated Names) |
| "Other option" open | ![](screens/taxes/04-other-option-open.jpg) | same card on the canvas |
| An own name typed in the input | ![](screens/taxes/05-own-name-typed.jpg) | — |
| Done, with Change | ![](screens/taxes/06-done-with-change.jpg) | — |
| After Change: the names are back | ![](screens/taxes/07-change-puts-names-back.jpg) | — |
| Footer while items are pending: Continue gated, the reason beside it | ![](screens/taxes/03-gated-footer.jpg) | — |
| All clear: "Everything is reviewed…", Pending to Review 0 | ![](screens/taxes/08-all-clear.jpg) | — |
| Agency (two choices) and Older Tax Accounts done | ![](screens/taxes/09-agency-and-older-done.jpg) | — |
| Continue open (solid) | ![](screens/taxes/10-continue-open.jpg) | — |
| Successfully Imported: search beside the tabs, legend, first state open | ![](screens/taxes/11-imported-tab.jpg) | ![](screens/taxes/canvas/c03-imported.jpg) |
| A state open: the tax code cards | ![](screens/taxes/12-state-group-open.jpg) | (see c03) |
| Template picker open (pencil on hover) | ![](screens/taxes/13-template-picker-open.jpg) | — |
| Search "Houston" | ![](screens/taxes/14-search.jpg) | — |

## Interactions

- **Fetch Updates** (next to the title): reads the tax codes again (the existing job) and says "ERPNext fetches the tax codes from QuickBooks again. Your choices stay." The choices stay because they are stored rows.
- **Tabs:** Pending to Review opens first while items are pending; Successfully Imported opens first when nothing is pending.
- **Repeated Names:** each code shows its QuickBooks name and rate, and on the ERPNext side the current template name (struck), an input with the suggested name, and the company suffix. Accept renames both templates to the names in the inputs. "Other option › Keep the Current Names" keeps them. Two equal names or an empty name are refused with a titled message.
- **Agency Accounts:** the agency, the QuickBooks payable account of the agency, and the account ERPNext uses now. Accept points every template row of the agency to the picked account (the QuickBooks account by default). "Keep Separate Account" keeps the separate account, or makes one for a waiting rate, and makes the missing template.
- **Older Tax Accounts:** QuickBooks tax accounts that no code posts to. "Keep as They Are", or "Close to New Documents" (the accounts are frozen).
- **Done and Change:** each card stays after a choice with a tick, the action taken, one line of what changed, and "Change". Change puts the books back as they were (names, template rows, accounts, freeze) and the card asks again.
- **Continue:** gated while Pending to Review is not 0; the reason shows beside the button and in the toast on a press.
- **Successfully Imported:** one folding row for each state ("Ready" or "N to review"), a card for each code with its rate parts as one bar, its template, and its use ("Used on N invoices" or "Not used yet"). The pencil (on hover) opens the template picker; a pick is saved with Continue. The search filters by code, state or rate name.

## What changed

Backend:
- `setup/tax_issues.py` (new): the view of the step: the three items, the checks, the counts.
- `setup/tax_agencies.py` (new): the Agency Accounts item and the account choices.
- `setup/tax_cards.py` (new): the code cards and the state groups.
- `setup/tax_decisions.py` (new): the choices and "Change".
- `setup/tax_ledger.py` (new): finds the payable account of a renamed agency from the QuickBooks ledger (GeneralLedger report of each unclaimed payable account, then the tax lines of a few sales documents). It reads no account name. A failed lookup leaves the choice to the user.
- New doctype **QuickBooks Tax Decision** (one row for each choice, with what it changed).
- `mappers/masters/tax.py`: a rate with payable accounts in the realm and no match no longer gets a separate account; it waits for the user's choice. The ledger answer and the user's choice come before the name match fails. Each rate keeps its agency and the agency account.
- `regions/templates.py`: a repeated code name gets its rate (`DC 5.75%`), then its code ID; never "(QuickBooks)".
- `setup/taxes.py`: each rate row keeps its agency when the agencies are read; the load asks the ledger.
- `setup/wizard.py`: `tax_review` in the setup state (added block only). `page/quickbooks_setup/quickbooks_setup.py`: `decide_tax_item`, `change_tax_item` (added block only).

Frontend:
- `public/js/quickbooks_setup/steps_mapping.js` (rewritten): the step frame, Fetch Updates, the gate, the opening balance account, More options (the TaxJar options are unchanged).
- `public/js/quickbooks_setup/steps_tax_review.js` (new): the figures, the tabs, the cards, the imported tab. `hooks.py` loads it.
- `public/js/components/resolve_card.js`: three options for the tax cards (a title inside the card, a one-column form, a line under the rows) and a choice that may wait for the server. `/desk/quickbooks-components` still works (checked).
- `public/scss/_design_parts.scss`: the styles of those options. `quickbooks_setup.css`: the frame of the step, appended at the end.

Tests:
- `tests/test_tax_step_review.py` (new, 17 tests): the kind rule, the state rule, template names, Rename Both and Change, a refused name, Keep, an unknown item, Use the QuickBooks Account and Change, Keep Separate Account for a waiting code and Change, a rate that waits, the agency on each rate, Close and Change, the imported view, the setup state, the ledger lookup (replay transport), no lookup, a failed lookup.
- Coverage of the changed files: `tax_ledger.py` 100%, `tax_decisions.py` 98%, `tax_issues.py` 96%, `templates.py` 94%, `mappers/masters/tax.py` 85%.
- Updated tests: `test_phase11_setup.py` (the Taxes gate, and `steps_tax_review.js` in `SETUP_JS`), `test_setup_ux_rules.py` (the gate test, the empty list test, and `SETUP_JS[:7]` because `SETUP_JS` has more files now).
- Results on `quickbooks-ci.localhost`: `test_tax_step_review` 17 OK, `test_phase11_setup` 14 OK, `test_masters` 7 OK, `test_masters_followup` 6 OK, `test_masters_rules` 11 OK, `test_regions` 8 OK, `test_zero_rate` 5 OK, `test_phase11_migrate` 17 OK, `test_wizard_rules` 7 OK, `test_tax_and_field_rules` 5 OK.
- **Fails:** `test_setup_ux_rules.test_the_page_uses_the_type_scale_and_the_4px_grid` (first value "14px 18px"). The canvas spacing (14, 18, 22, 42 px) is not on the 4px grid. The Check Your Data CSS of another builder trips it too. Owner question below.
- `test_setup_page` and `test_wizard` fail on the new step list (the Accounts step). That is the Accounts builder's change, not this step.

## Differences from the canvas, and why

- The title is the app's step title (24px, bold), as on every step; the canvas title is 22px.
- The product marks are the real QuickBooks and ERPNext logos (as on the components page), not the gray placeholders.
- The Repeated Names card shows the QuickBooks rate only; the canvas also shows the local rate that differs for two codes with the same total. The suggested name uses the code ID in that case (as the goal says).
- "Close to New Documents" freezes the accounts. ERPNext refuses any new entry on a frozen account, also from QuickBooks, so the text says "A later QuickBooks document that posts to them waits in Exceptions." The canvas says "Older documents still post", which is not true with a freeze.
- Fetch Updates and the gate reason beside the button are in the step's own code: the shell has no slot for them.

## Open questions for the owner

1. The 4px grid rule of the setup CSS (an older UX test) and the canvas spacing differ. Keep the canvas spacing and change the rule, or round the spacing to 4px?
2. "Close to New Documents": keep the freeze (later QuickBooks documents on those accounts stop in Exceptions), or only keep the accounts out of the template list?
3. Agency Accounts on a company where documents already posted to a separate rate account: the choice points the templates to the agency account, but the posted amounts stay where they are. Should the step also offer the Journal Entry that moves them (as in the canvas guide)?
