# UI audit: the resolve cards on the Accounts and Taxes steps (21 Dec 2026)

This audit checks the cards as they are built now against two skills: **ui-design** (general design rules) and **sketch:ui-basics** (the frappe-ui house rules). I measured the real Taxes step (QBC-0533) and Accounts step (QBC-0534) in the browser.

Limit: the browser window could not go to phone width, so I did not check the phone layout.

## Findings

| # | Rule | What breaks it now | Measured | Fix |
|---|---|---|---|---|
| 1 | One edge per surface (ui-basics 3) | A group header has a gray background **and** a line under it. A stat card has a border **and** a shadow; the open stat card adds a second inset shadow. | group head: bg `#f3f3f3` + 1 px bottom line; stat card: border + shadow | Group header: background only, no line. Stat card: border only; the open card gets a darker border, no shadow. |
| 2 | Information on surfaces, not in boxes (ui-design) | Too many lines inside one card: under the group header, under an open row header, between data rows, above the suggestion, and between rows. | 15 elements with a border inside the Taxes cards | Keep only the lines that separate two items: between rows of a group, and above the suggestion. Remove the line under an open row header and the lines between data rows. |
| 3 | Consistency across the app (ui-basics 9) | Three header styles for the same kind of thing: group header gray `#f3f3f3`, row header white, single card header (Older Tax Accounts, Accounts findings, Other Checks) light gray `#f8f8f8`. | 3 backgrounds | Two levels only: a group header (gray), and an item header (white), wherever the item is. A single card is an item: white header. |
| 4 | Vertical lane alignment (ui-design) | In the DC rows the name inputs start at different points, because the old name before them has a different length. | inputs at x = 943 and 1036 px; old names 21 and 113 px wide | Give the old name a fixed lane, or put the old name on a small line above the input (as for long names now), so the inputs line up. |
| 5 | Hierarchy first: one thing is the largest (ui-basics 8) | The group title, the suggested action and the row title have almost the same weight: 14 px / 600, 14 px / 600, 14 px / 500. | 3 headings, 1 size | Group title 14 px / 600 (strongest). Row title 14 px / 500. Suggested action 14 px / 500. |
| 6 | Text ≤12 px only for dense labels; muted text sparingly (ui-design) | The text of a decided card is 12 px and muted, while the same kind of text on a waiting card is 14 px. | done text 12 px; suggestion text 14 px | One size (14 px) for the text of a suggestion and of a decision. Keep 12 px only for the column headers. |
| 7 | Medium-tight padding p-3 to p-4 (ui-basics 2) | Padding is inside the range (12–16 px) and is not the cause. | headers 8/16 px, band 12/16 px | No change. |
| 8 | Little shadow (ui-basics 3) | See 1: the stat cards. | | See 1. |

## What the two earlier tries did wrong

- **Try 1** removed lines but kept all four left edges and made the rows tighter. It did not fix findings 3, 4 or 5.
- **Try 2** removed the gray headers and all lines inside a row, and indented every level. That removed grouping, which ui-basics 6 keeps ("keep section borders, dividers and grouping").

## Proposed order

Fix 1, 2, 3, 6 together (they are small and follow the rules exactly), then 4 (lanes), then 5 (weights). Each with a before-and-after close-up on the real page.

## Finding 9 (phone, found during step 1)

| # | Rule | What breaks it now | Fix |
|---|---|---|---|
| 9 | Fit: content clipped (ui-design) | At phone width the "- HSD" suffix of the DC rows is cut off at the right edge of the card. | Let the ERPNext cell wrap: the suffix goes under the input on a narrow screen. |

![Phone, before](screens/audit/phone-before.jpg)

## Step 1 preview: fixes 1, 2, 3 and 6 (browser only)

- **1:** no line under a group header; stat cards with a border only, the open one with a darker border.
- **2:** no line under an open row header; no lines between data rows.
- **3:** Older Tax Accounts, the Accounts findings and Other Checks get a white header, as a row in a group has.
- **6:** the text of a decided card is 14 px, as the text of a suggestion.

![Top of the step](screens/audit/a-compare.png)

![Agency Accounts and Older Tax Accounts](screens/audit/b-compare.png)
