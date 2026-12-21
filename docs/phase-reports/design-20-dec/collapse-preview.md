# Preview 3: cards close after a decision

A preview only. The behaviour was added to the open page in the browser; the build has no change. (On the Taxes step, Accept and Change ran for real on the local demo connection; Change put the names back.)

**How it works in this preview** (on top of preview 2: 880 px, the band under the rows, the buttons on the left):
- A card that waits stays open, with its rows, the suggestion, **Accept** and **Other option**.
- When you click **Accept** or **Use This Instead**, the card closes to one line: **✓ Done**, the action, a short text (cut with "…" when it is long), **Change**, and an arrow.
- The arrow, or a click on the line, opens the card again to show its rows. The arrow closes it again.
- **Change** opens the card with its choices, as before.
- On the Taxes step, the name of the code or agency (for example "DC", "Comptroller of Maryland") stays on the closed card.

## 1. Accounts: every card is done, so every card is one line

![](screens/collapse/1-accounts-all-done-closed.jpg)

## 2. Accounts: one card opened with its arrow

![](screens/collapse/2-accounts-one-opened.jpg)

## 3. Taxes: a card that waits is open

![](screens/collapse/3-taxes-card-waits.jpg)

## 4. Taxes: after Accept, the card closes to one line

![](screens/collapse/4-taxes-after-accept.jpg)

## 5. Taxes: after Change, the card opens again with its choices

![](screens/collapse/5-taxes-after-change.jpg)
