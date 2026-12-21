# Tabs: views of one list (21 Dec 2026)

This change uses the desk component Tabs (`frappe.ui.tabs`) where a bar switches between views of one list. Tab Buttons (`frappe.ui.tab_buttons`) stays where the bar picks a value.

## Where each control is used

| Place | Bar | What it does | Component |
|---|---|---|---|
| Taxes step | Pending to Review, Successfully Imported | Two views of the same tax codes | **Tabs** (changed) |
| Exceptions page | Manual Review, Auto-Resolved, All | Views of the same exceptions | **Tabs** (changed) |
| Activity page (sync monitor) | The record tabs | Views of the synced records | Tabs (already) |
| Books Check (Reconciliation) | Masters & Transactions, Ledger Balances, Stock Balances, Receivables & Payables, Other checks | A different check in each tab | Tab Buttons. **Proposed: Tabs.** It needs the owner's approval: the decision of 4 Dec 2026 chose Tab Buttons, and a test checks it. |
| Company step | Create a new company, Use an existing one | A choice that the user saves | Tab Buttons (keep) |
| Paginator | The page sizes | A value | Tab Buttons (keep) |

## Screens

![Taxes step: the Successfully Imported tab, with the search on the right](screens/tabs/02-taxes-tabs-built.jpg)

![Exceptions page: the tabs](screens/tabs/03-exceptions-tabs-built.jpg)

## Files

| File | Change |
|---|---|
| `public/js/quickbooks_setup/steps_tax_review.js` | Tabs in place of Tab Buttons. |
| `page/quickbooks_review/quickbooks_review.js` | Tabs in place of Tab Buttons. |
| `page/quickbooks_components/quickbooks_components.js` | The components page shows Tabs for Exceptions and Taxes. |
| `public/scss/_design_parts.scss` | `.qbd-view-tabs`: the bar only. The page paints the view under it. |

## Tests

test_tax_step_review 17, test_setup_ux_rules 28, test_review_page 27, test_review_design_patterns 19, test_sync_page_rules 31, test_chart_review 11: all OK.

## Update: the stat cards are the tabs of the Taxes step (21 Dec 2026)

The Taxes step has no tab bar now. The two stat cards, REVIEW and NO ACTION, are the tabs.
- **REVIEW** counts the cards that wait. A click shows the cards.
- **NO ACTION** counts the tax codes that need nothing. A click shows these codes by state, with the search on the right.
- A code on a card that waits is in Review only. After the choice it moves to No Action.
- The open card has a darker border. TOTAL is gone, and the empty space under the numbers is gone.
- The Opening Balance Account and More options show under the No Action list only.

![Review open](screens/tabs/04-stat-tabs-review.png)

![No Action open](screens/tabs/05-stat-tabs-no-action.png)

Files: `setup/tax_issues.py` and `setup/tax_agencies.py` (the counts and the No Action list), `steps_tax_review.js`, `steps_mapping.js`, `quickbooks_setup.css`, `docs/setup-wizard.md`. New test: `test_no_action_holds_only_the_codes_that_no_card_waits_for`.
