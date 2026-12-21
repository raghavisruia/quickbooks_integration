# Resolve cards: hierarchy and folding (21 Dec 2026)

This change gives the resolve cards on the Accounts and Taxes steps a clear structure. It also folds each card after the user makes a decision.

- **Status:** built, tested and checked in the browser on quickbooks.localhost. Nothing is committed.
- **Demo data:** no decision changed. QBC-0534 (Accounts) and QBC-0533 (Taxes) are as before.

## What changed

### The structure of a card
- **Header:** the heading and its ⓘ are inside the card, on a gray band (`--surface-gray-1`).
  - Accounts: the finding heading, for example "Same Number Twice".
  - Taxes: the card title, for example "DC" or "Comptroller of Maryland". The group headings "Repeated Names" and "Agency Accounts" stay above the cards. "Older Tax Accounts" uses its heading as the header.
- **Rows:** one list. The cells have no box. A thin line goes under each row. "In QuickBooks" and "In ERPNext" are column headers.
- **Suggested part:** the last part of the card, under a line.

### The states of a card

| State | What shows |
|---|---|
| The first card that waits for a choice | The whole card: header, rows, and the suggestion with **Accept** and **Other Option**. The header has an up arrow that folds the card. |
| Another card that waits | The header only, with a down arrow. |
| A card with a decision | The header only, with **Change** and a down arrow. Open, it shows the rows and the choice. |

- The arrow, or a click on the header, opens and folds the whole card.
- There is no "Done" label.
- **Change** undoes the decision and opens the card.
- After a choice, the page draws its cards again, so the next card that waits opens.
- **Other Option** is an underlined text link with no arrow, the same as **Change**.
- **Other Checks** has the same header as the cards: the heading and ⓘ on the left, the arrow on the right.

## Screens

### 1. Components page: the first card is open
The first card waits and is open, with the up arrow. The second card waits and is folded. The third card has a decision.

![First card open](screens/cards/01-first-card-open.jpg)

### 2. Components page: the first card folded, the second card opened
A click on the arrow folds the first card. A click on the header of the second card opens it.

![First card folded, second card open](screens/cards/02-first-folded-second-open.jpg)

### 3. Taxes: the first card that waits
DC is the only card that waits, so it is open.

![Taxes step, DC card open](screens/cards/03-taxes-first-card.jpg)

### 4. Taxes: cards with a decision, and Other Checks
The agency cards and "Older Tax Accounts" have a decision, so they are folded. "Other Checks" uses the same header.

![Taxes step, folded cards](screens/cards/04-taxes-folded-and-other-checks.jpg)

### 5. Accounts: all cards folded
All four findings have a decision.

![Accounts step, all folded](screens/cards/05-accounts-all-folded.jpg)

### 6. Accounts: Other Checks open

![Accounts step, Other Checks open](screens/cards/06-accounts-other-checks-open.jpg)

### 7. Accept and Other Option
**Other Option** is on the middle line of **Accept**, at the same text size (14 px).

![Accept and Other Option](screens/cards/07-accept-and-other-option.png)

### 8. The mark of a suggestion
Two gray sparkles, a large one and a small one at its top left, in place of the word "Suggested". Each comes in once, small from the left, and grows as it moves right to its place (0.9 seconds). The small one comes in 0.3 seconds later. Then they stay in place and pulse as one: they grow a little and go back to their size, every 2 seconds. The screen reader and the tooltip say "Suggested". The motion stops when the user asks for reduced motion.

![The sparkle](screens/cards/08-sparkle.gif)

### 9. Text on the left, actions on the right
The title and its text are on the left. The text starts under the title. **Accept** and **Other Option** are on the right.

![Actions on the right](screens/cards/09-preview-actions-right.png)

### 10. Column headers, divider and lines (built)
- **Column headers:** "QuickBooks" and "ERPNext", on the outer edge, with no "In" and no line under them. The rows sit 8 px inside their header.
- **Divider:** a short vertical desk divider (`frappe.ui.divider`), 48 px high and centered, between the text and the buttons. It does not touch the top or bottom of the band. It is hidden on a narrow screen.
- **Lines:** each sentence of a text is on its own line. A text has two sentences at most; a test checks this.
- **Decided card:** the action taken and its text start 24 px in, in line with the text of a suggestion.
- **Arrows:** no gray box on hover, on the cards and on Other Checks.

![Taxes step](screens/cards/11-built-taxes.png)

![Accounts step](screens/cards/11-built-accounts.png)

### 11. State icons, no ⓘ in headers, and the No Action list
- **State icon** before each card heading: an amber warning while the card waits, a green tick after a choice. The screen reader reads "Waits for a choice" or "Done".
- **No ⓘ** in any card header: resolve cards, group boxes and Other Checks.
- **No Action list:** the legend sits on the outer edge, with its meaning in an ⓘ. The long sentence and "Ready" on each state are gone.

![State icons](screens/cards/12-built-state-icons.png)

![No Action legend](screens/cards/13-built-no-action-legend.png)

## Files

| File | Change |
|---|---|
| `public/js/components/resolve_card.js` | The header inside the card. The whole card folds to its header, except the first card that waits. The arrow and the header open and fold it. **Other Option** is a text link. A new option `open` overrides the default. |
| `public/scss/_design_parts.scss` | The header band, the list rows, the folded state. All spaces are on the 4 px grid. |
| `public/js/components/design_parts.js` | `P.section` has a new option `arrow_end`: the header of a resolve card, with the arrow on the right. |
| `steps_accounts.js`, `steps_tax_review.js` | "Other Checks" uses `arrow_end`. |
| `resolve_card.js` (`P.magic_icon`) | The sparkle, drawn as an SVG, in place of the word "Suggested". |
| `docs/setup-wizard.md` | The user text tells how the cards open and close. |

## Tests

| Module | Tests | Result |
|---|---|---|
| test_chart_review | 11 | OK |
| test_tax_step_review | 17 | OK |
| test_setup_ux_rules | 28 | OK |
| test_review_page | 27 | OK |
| test_phase10_docs | 2 | OK |

## Not changed

- "More options" on the Taxes step still has its arrow on the left. It is a text toggle, not a card.
- "Data Patterns" on the Exceptions page still has its arrow on the left.
