# Preview 5: a Done badge and Change, the details behind an arrow

A preview only. The layout was added to the open page in the browser; the build has no change and no data changed.

**How it works** (on top of preview 2: 880 px, the band under the rows):
- The rows of a card always show.
- While a card waits, its band is open: "Suggested", the action, the why, **Accept** and **Other option**.
- After a decision, the band is one short line: a **Done** badge (`frappe.ui.badge`, green, subtle, with a tick, as the frappe-ui rules ask) and **Change** next to it. An arrow sits on the right.
- The arrow shows the action that was taken and its text under the badge, and hides them again.

## Accounts: each decided card shows only Done and Change

![](screens/badge/1-accounts-closed.jpg)

## Accounts: the arrow shows the action and its text

![](screens/badge/2-accounts-opened.png)

## Taxes: a card that waits, above a decided card

![](screens/badge/3-taxes.jpg)
