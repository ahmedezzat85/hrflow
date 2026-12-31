# M12 story plans: UI enhancements

**Status:** Planned. The owner placed this last, after all development is done (December 27, 2026). No code is written.
**Applies to:** HRFlow, Contracts and Support Desk.
**Measured on:** HRFlow `main` at `7e4dd41`, and the accepted mock-ups. Measure again before starting, because the screens will have changed by then.

The UI was reviewed on December 27, 2026: every HRFlow page in light and dark, and the mock-ups of the two new apps.

## 1. Decisions of the owner (December 27, 2026)

| # | Decision |
|---|---|
| 1 | Fix text that is hard to read, in light and dark |
| 2 | Clearer outlines for input boxes and second buttons |
| 3 | Small text a little bigger: minimum 12px, help lines 13px. The left strip keeps 11px |
| 4 | In dark, popups are one step lighter than cards and have a thin edge |
| 5 | On a ticket, good answers lose the green background and keep the green tick and word. Red and orange stay. This changes a screen accepted in D-078 |
| 6 | One set of text sizes: 12, 13, 13.5, 15, 18, 22, 28 |
| 7 | Navy stays the main dark theme, and the one people get first |
| 8 | More dark themes to choose from: Midnight (with violet), Graphite and, added December 31 (D-096), Indigo. Which of them ship is decided later |
| 9 | No "Same as device" option |
| 10 | Light / Dark stay, and when Dark is on, small pictures show the dark themes (approved December 31) |
| 11 | Without a saved choice every app starts in light (December 31) |

The build plan is in [m12-dark-themes-plan.md](m12-dark-themes-plan.md).

**Still open**
- Which of Midnight, Graphite and Indigo ship.
- Which findings of UI-7 to do.

## 2. The stories

| Story | Size | Depends on | Owner sees it first |
|---|---|---|---|
| UI-1 Readable text in HRFlow | M | M11 | Seen |
| UI-2 Outlines, small text and dark popups in HRFlow | M | UI-1 | Small text and popups: before and after pictures needed |
| UI-3 The same in Contracts and Support Desk | M | UI-1 | Seen on the mock-ups |
| UI-4 Colours from tokens, and the theme choice | L | UI-2 | Choice approved |
| UI-5 Midnight | M | UI-4 | Seen |
| UI-6 Graphite | S | UI-5 | Seen |
| UI-8 Indigo | S | UI-6 | Seen |
| UI-7 Repairs from the UI review | L | - | The owner chooses the list |

### UI-1 Readable text in HRFlow
- Normal text has a contrast of 4.5 or more on every page and popup, in light and dark. A UI test checks it.
- Known places: "Continue run" on Payroll runs in dark (2.0), menu group names, the number on the left strip, the sorted column title, faded filter counts, hint text in popups.

### UI-2 Outlines, small text and dark popups in HRFlow
- Input outlines have a contrast of 3 or more, from one token for each theme.
- No text under 12px except the left strip. No table gets a new line break or a cut-off column at 1366px.
- In dark, a popup is lighter than the page and the cards behind it.

### UI-3 The same in Contracts and Support Desk
- Decisions 1 to 6 hold on every screen, and the mock-ups are updated to match.
- Status words stay on one line.

### UI-4 Colours from tokens, and the theme choice
- No component has a fixed colour that should follow the theme. Known ones: the first dashboard card, the payroll banner, the sign-in side, and white text on buttons.
- Status labels use status colours, never the main action colour.
- One choice counts in all apps on the same browser, if the setup allows it; otherwise this is agreed with the owner first.
- Without a choice, every app starts in light. Today the new apps follow the computer's setting (`support/fe/src/shared/theme.ts`).

### UI-5 Midnight and UI-6 Graphite
- The contrast test of UI-1 and UI-2 also runs for the new theme.
- In Midnight, violet means only "you can act here". "Scheduled" and payroll "Recorded" become teal, and "Approved" uses the info colour. Part-paid labels become pink (proposed), so that teal means one thing.

### UI-8 Indigo
- Colours taken from a public website the owner liked. The same contrast test runs for it.

### UI-7 Repairs from the UI review
Not approved yet. The most important findings:
- Finance tables are cut off at 1440px. Sales invoices hides the amount; Cheques, Ledger and Statements cut their buttons.
- In the Employees list, one icon creates a salary payment document without asking, and the permanent "Remove" sits beside "Archive".
- Add category shows blank colour choices. The bill panel cuts its own title. In Banking, one text is printed over the statement date.
- In payroll step 6, the tick box is far from its text.
- Too many solid blue buttons on one page. This would change D-021.
- Finance reports still have the old look.
- One page has several names, and dates and amounts have several formats.

## 3. Colours tried in the samples

Starting values, tested as temporary styles. They go in as tokens.

| Use | Navy | Midnight | Graphite |
|---|---|---|---|
| Page | `#0b1634` | `#0d1320` | `#0b0c0e` |
| Card | `#101d44` | `#151d2d` | `#141518` |
| Popup | `#15275a` (today `#101d44`) | `#1d2739` | `#1c1e22` |
| Input outline | `#6a7db8` (today `#2f3d67`) | `#71809c` | `#6f757f` |
| Main text | `#e9eeff` | `#eef2f8` | `#f2f3f5` |
| Quiet text | `#9fb0dc` | `#a5b1c5` | `#a9afb9` |
| Main button | `#3566ef` | `#7a5cf0` | `#3566ef` |
| Links | `#8fb0ff` | `#b9a8ff` | `#8fb0ff` |
| Good | `#1fc27a` | `#5fd08a` | `#3ecf8e` |
| Waiting | `#f09228` | `#f5a94a` | `#f5a63d` |
| Problem | `#f58585` | `#ff8d86` | `#ff8a8a` |

- White on the violet button measures 4.55, just above the limit of 4.5. Do not make that violet lighter.
- Light theme: input outline `#7f8db6`, small orange text `#a34d0a`, small teal text `#0a6e62`.
- White numbers on a coloured dot: `#b92424` on the bell, `#b2560f` on the left strip, in every theme.
