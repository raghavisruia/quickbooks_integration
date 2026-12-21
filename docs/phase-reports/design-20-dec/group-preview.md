# Group boxes on the Taxes step (21 Dec 2026)

The Taxes step shows one box for each group of cards. The owner approved the preview, and the build matches it.

- **Group box:** the group heading ("Repeated Names", "Agency Accounts") is the gray header of one box. The items of the group are rows in the box, with a line between rows.
- **Item row:** the header of each item is white, and its title is medium weight. It keeps **Change** and the arrow. The first item that waits is open inside the box.
- **Single sections:** "Older Tax Accounts" and "Other Checks" stay as their own cards, under a larger gap.
- **Accounts step:** no change, because it has no groups.

![Taxes step with group boxes](screens/groups/01-taxes-group-boxes.jpg)

## The build

![Built: the two group boxes](screens/groups/02-built-groups.jpg)

![Built: the single cards under the groups](screens/groups/03-built-single-cards.jpg)

### Files

| File | Change |
|---|---|
| `public/js/components/design_parts.js` | New part `P.card_group`: a box with the group heading as its header. The cards put in it are its rows. |
| `public/js/quickbooks_setup/steps_tax_review.js` | "Repeated Names" and "Agency Accounts" use `P.card_group`. |
| `public/scss/_design_parts.scss` | Styles of the group box and its rows, and the gap before a single card. |
