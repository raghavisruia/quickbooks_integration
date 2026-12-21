# Preview: the spaces on the frappe-ui grid

A preview only. The new values were added to the open page in the browser, and nothing is saved. 66 spaces in 2 files would change (`_design_parts.scss` and `quickbooks_setup.css`).

## The rule for each value

| Now (canvas) | After (frappe-ui step) | Where |
|---|---|---|
| 18 px side padding | 16 px (`p-4`) | every card, row, strip and section header |
| 14 px top and bottom of a row | 12 px (`p-3`) | record rows, numbered rows, guide steps, section headers |
| 14 px 16 px card padding | 16 px all sides (`p-4`, the frappe-ui card) | resolve card, tax code card |
| 42 px row indent | 40 px | group strips, pattern rows, record rows |
| 9 px strip padding | 8 px | group strips, state rows |
| 10 px gaps | 8 px | section headers, tree, tax card lines |
| 6 px gaps (icon and text, text lines) | 4 px | links, ticks, direction marks, rule rows |
| 14 px gap between cards | 16 px | the card lists of the Accounts and Taxes steps |
| 22 px note padding | 20 px | the "nothing pending" notes |

## Marked: every part whose spacing changes

Each part with a red dashed frame gets new spacing. Look at the space inside each frame. The frames, the colors and the text stay the same; only the space inside moves by 2 px. Parts with no frame do not change.

### Accounts step: the card, its left column and its right column

| Before | After |
|---|---|
| ![](screens/grid/accounts-marked-before.jpg) | ![](screens/grid/accounts-marked-after.jpg) |

### Exceptions: the section headers, the group strips, the rows and the direction marks

| Before | After |
|---|---|
| ![](screens/grid/exceptions-marked-before.jpg) | ![](screens/grid/exceptions-marked-after.jpg) |

### Taxes: the state rows, the tax code cards, the template line and the opening balance row

| Before | After |
|---|---|
| ![](screens/grid/taxes-marked-before.jpg) | ![](screens/grid/taxes-marked-after.jpg) |

## Without marks

## Accounts step

| Before | After |
|---|---|
| ![](screens/grid/accounts-before.jpg) | ![](screens/grid/accounts-after.jpg) |

Close view of the cards:

| Before | After |
|---|---|
| ![](screens/grid/accounts-card-before.png) | ![](screens/grid/accounts-card-after.png) |

## Exceptions

| Before | After |
|---|---|
| ![](screens/grid/exceptions-before.jpg) | ![](screens/grid/exceptions-after.jpg) |

## Taxes: tax code cards

| Before | After |
|---|---|
| ![](screens/grid/taxes-before.jpg) | ![](screens/grid/taxes-after.jpg) |
