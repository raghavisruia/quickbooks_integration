# UX wireframes for phases 11 to 13

The owner approved these wireframes on 22 Nov 2026. SPEC section 13, phases 11 to 13, points to this file.


**W0 Shell:** a Progress bar with 6 intervals and 6 captions (Before you start · Connect · Company · Map taxes · Move data · Go live). Under it are the title and one sentence, then the cards, then the footer: [Back] on the left and one solid button on the right.

**W1 Before you start: "Move your books from QuickBooks to ERPNext"**
```
 ┌─────────────────────────────────────────────────────────────┐
 │ 1  Create an Intuit developer account ↗                     │
 ├─────────────────────────────────────────────────────────────┤
 │ 2  Create an app and copy its Client ID and Client Secret ↗ │
 ├─────────────────────────────────────────────────────────────┤
 │ 3  Add this redirect URI to the app                         │
 │    https://site/api/method/quickbooks_integration…   [Copy] │
 ├─────────────────────────────────────────────────────────────┤
 │ 4  Choose the date you start in ERPNext                     │
 │    – Usually the last day of your last closed year          │
 └─────────────────────────────────────────────────────────────┘
                                                   [Continue]
```

**W2 Connect: "Connect your QuickBooks account"**
```
 ┌─────────────────────────────────────────────────────────────┐
 │ Environment *                         [ Sandbox | Production ]│
 └─────────────────────────────────────────────────────────────┘
 ┌─────────────────────────────────────────────────────────────┐
 │ Client ID *               Client Secret *                   │
 │ [ABxxxxxxxxxxxxxxxx]      [••••••••••••••••]                │
 │ [Connect to QuickBooks ↗]                                   │
 │   after the return: (✓ Connected) Sandbox Company US 5ea4 · United States · USD │
 └─────────────────────────────────────────────────────────────┘
 ┌─────────────────────────────────────────────────────────────┐
 │ Live updates from QuickBooks                       [  ○]    │
 │ QuickBooks tells ERPNext about changes at once.             │
 ├ (only when on) ─────────────────────────────────────────────┤
 │ Webhook verifier token                  [••••••••••••]      │
 └─────────────────────────────────────────────────────────────┘
 [Back]                                     [Save & continue]
```

**W3 Company: "Set up your company"**: "Your QuickBooks books go into one ERPNext company."
```
 ┌─────────────────────────────────────────────────────────────┐
 │ ERPNext company *             [ Create new | Use existing ] │
 │ Company name   [Sandbox Company US 5ea4                   ] │
 └─────────────────────────────────────────────────────────────┘
 ┌─────────────────────────────────────────────────────────────┐
 │ Start date in ERPNext * (i)                  [31-12-2025]   │
 │ ERPNext takes your balances on this date.                   │
 ├─────────────────────────────────────────────────────────────┤
 │ Bring older transactions                           [  ○]    │
 │ Also copy invoices and bills from before the start date.    │
 ├ (only when on) ─────────────────────────────────────────────┤
 │ From                                         [01-01-2024]   │
 └─────────────────────────────────────────────────────────────┘
 [Back]                                     [Save & continue]
```

**W4 Map taxes: "Map your taxes"**: "Each QuickBooks tax code becomes an ERPNext tax template." The codes load by themselves, and skeleton rows show while they load.
```
 ┌ Sandbox Company US 5ea4 ────────────────────────────────────┐
 │ California 8.25%   [California 8.25% - SC         ▾] (Mapped)│
 │ Tucson City 0.5%   [Select a template             ▾] (To map)│
 │ Out of scope       [— Do not map —                ▾]         │
 └─────────────────────────────────────────────────────────────┘
 ┌─────────────────────────────────────────────────────────────┐
 │ Opening balance account * (i)  [Temporary Opening - SC  ▾] │
 │ ⌄ More options    (warehouse, groups, classes, locations,   │
 │                    stock tolerance)                         │
 └─────────────────────────────────────────────────────────────┘
 [Back]                                     [Save & continue]
```

**W5 Move data: "Move your data to ERPNext"**
```
 Before the start (the check runs by itself):
 ┌ Check your data ────────────────────── Checked just now (↻) ┐
 │ ⚠ 3 customers have the same name as a supplier.  [See names]│
 │ ✓ Nothing else needs your attention.  4 notes (i)           │
 └─────────────────────────────────────────────────────────────┘
 (existing company only)
 ┌ Records that are already in ERPNext ────────────────────────┐
 │ 12 QuickBooks records match ERPNext records. [Review pairs] │  → Dialog + DataTable
 └─────────────────────────────────────────────────────────────┘
 [Back]                                     [Start migration]

 Running:
 ┌─────────────────────────────────────────────────────────────┐
 │ ✓ Customers, suppliers, and items         340 records       │
 │ ◌ Opening balances                        Moving…           │
 │ ○ Older transactions                                        │
 │ ○ Check that the books match                                │
 │ You can leave this page. The migration continues.           │
 └─────────────────────────────────────────────────────────────┘
 Failed: a red alert with the reason and [Resume].

 Done:
 ┌─────────────────────────────────────────────────────────────┐
 │ (✓ Books match)  ERPNext agrees with QuickBooks on 31-12-2025│
 │ 3 records need review.  [Open review]  [See the full check] │
 └─────────────────────────────────────────────────────────────┘
 [Back]                                     [Continue]
```

**W6 Go live: "Choose how you work after the move"**
```
 ┌─────────────────────────────────────────────────────────────┐
 │ Keep QuickBooks in sync                            [ ●]     │
 │ New changes in QuickBooks come to ERPNext.                  │
 ├ (only when on) ─────────────────────────────────────────────┤
 │ Direction            [ QuickBooks → ERPNext | Both ways ]   │
 │ ⌄ Sync rules   (conflicts, edits, interval, attachments,    │
 │                 TaxJar options when TaxJar is installed)    │
 └─────────────────────────────────────────────────────────────┘
 (only when recurring documents exist)
 ┌ Recurring documents ────────────────────────────────────────┐
 │ ☐ Building lease · Monthly · $900.00                        │
 │ ☐ Telephone bill · Monthly · $74.36                         │
 │ Turn these on only after you stop them in QuickBooks.       │
 └─────────────────────────────────────────────────────────────┘
 [Back]                                         [Activate]
```

**W7 Summary** (no step bar, no footer)
```
 (✓)  QuickBooks is connected                [✎ Edit configuration]
 ┌ Connection ─────────────────────────────────────────────────┐
 │ Environment                                        (Sandbox)│
 │ QuickBooks company           Sandbox Company US 5ea4 · USD  │
 │ Sync                 QuickBooks → ERPNext · checked 2 min ago│
 └─────────────────────────────────────────────────────────────┘
 ┌ Sandbox Company US 5ea4 (ERPNext) ──────────────── 14 taxes ┐
 │ Start date        31-12-2025                                │
 │ Migration         (Books match)  340 records                │
 │ Needs you         3 records in review  →                    │
 └─────────────────────────────────────────────────────────────┘
```

**W8 QuickBooks Sync page**
```
 QuickBooks Sync                                       Checked 2 min ago (↻)   [Export]
 ⚠ Sync is paused.  [Resume]        (only when paused, failed, or budget above 90 %)
 [Company ▾]  [From]  [To]  [Type: All ▾]  [Direction: All ▾]

  All              Needs you                         In progress      Done
 ┌────────┐       ┌────────┐ ┌───────────┐          ┌────────┐       ┌────────┐ ┌──────────┐
 │ 1,300  │       │ Failed │ │ In review │          │ Queued │       │ Synced │ │ Excluded │
 │        │       │   2    │ │    3      │          │   1    │       │ 1,284  │ │   10     │
 └────────┘       └────────┘ └───────────┘          └────────┘       └────────┘ └──────────┘
 [ All | Failed  In review | Queued | Synced  Excluded ]

 [ ] Date        Document        Type       Direction   Amount      Status
 [ ] 21-11-2026  SINV-00042  ↗   Invoice    → QB        $1,250.00   (Failed) (i)
 [ ] 21-11-2026  Cool Cars   ↗   Customer   ← QB                    (Synced)
 Rows [20 | 50 | 100]                     ‹ 1 2 3 ›           [Retry selected]
```

**W9 Sidebar and workspace**
```
 ⌂  Home                               ┌────────────────────────────────────────────────┐
 ⚙  Setup                ⌄             │ (i) Set up QuickBooks Integration               │
    QuickBooks Setup                   │     Go to guided setup →                       │
 ⟳  Sync                 ⌄             └────────────────────────────────────────────────┘
    QuickBooks Sync                    ┌ Sync ───────────┐ ┌ Reports ────────┐ ┌ Other ────────┐
    Review                             │ QuickBooks Sync ↗│ │ Reconciliation ↗│ │ API Logs ↗    │
 ▤  Reports              ⌄             │ Review ↗         │ └─────────────────┘ └───────────────┘
    Reconciliation                     └─────────────────┘
 ⋯  Other                ›  (closed)
    QuickBooks API Logs · QuickBooks Settings · Field Maps
```

**W10 Document sidebar row**
```
 SINV-00042
 Sales Invoice · Submitted
 ─────────────────────────────
 [qb logo] QuickBooks          (Synced)   ← hover: "Synced 10 minutes ago · Open in QuickBooks"
 ─────────────────────────────
 Attachments · Tags · Share
```
