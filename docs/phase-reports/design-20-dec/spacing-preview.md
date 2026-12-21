# Preview: spacing and edges of the resolve cards (21 Dec 2026)

Browser-only preview on the Taxes step (QBC-0533). The code is not changed.

## What makes the card noisy now
- **Four left edges** in one card: 16 px (state icon, column headers, sparkle), 24 px (marks), 40 px (titles, suggestion text), 48 px (names).
- **Five or six lines** in one card: under the group header, under the row header, under the column headers' first row, between rows, and over the suggestion.
- The text of a decided card is smaller than the text of a suggestion.

## The change
- **Two edges only.** Icons on the outer edge (16 px): state icon, QuickBooks and ERPNext marks, sparkle. All text on the inner edge (40 px): row titles, column headers, names, suggestion title and text.
- **Fewer lines.** No line between rows; no line under an open row header inside a group. The line over the suggestion starts at the inner edge.
- **One text size** for the suggestion text and the text of a decided card.
- Rows a little tighter (6 px above and below).

## Groups
| Before | After |
|---|---|
| ![](screens/spacing/1-before-groups.png) | ![](screens/spacing/2-after-groups.png) |

## Older Tax Accounts
| Before | After |
|---|---|
| ![](screens/spacing/3-before-older.png) | ![](screens/spacing/3-after-older.png) |

## Second try: one indent step at each level (owner said the first try was worse)

The owner named four problems: too tight, too many layers, too many lines, and edges that do not line up.

- **No gray bands.** The group title is plain bold text in the box. A row has no band either.
- **One indent step of 24 px at each level.** Group title on the box edge. Row: icon on the box edge, title 24 px in. Row content: 24 px in, under the row title; inside it, the icons (marks, sparkle) are one column and the text 24 px further in.
- **One kind of line:** a divider between two rows of a group. No line inside a row.
- **More space:** 20 px box padding, taller rows, 16 px between the data and the suggestion.

| Before | After |
|---|---|
| ![](screens/spacing/1-before-groups.png) | ![](screens/spacing/4-tree-after-groups.png) |
| ![](screens/spacing/3-before-older.png) | ![](screens/spacing/5-tree-after-older.png) |
| ![](screens/spacing/6-before-accounts.png) | ![](screens/spacing/6-tree-after-accounts.png) |
