# M12 dark themes: implementation plan

**Status:** Accepted by the owner on December 31, 2026 (D-096). Not implemented. Which extra themes ship is decided later. The pink for part-paid labels (section 3) is proposed and not yet seen by the owner.
**Story list:** [m12-ui-enhancements.md](m12-ui-enhancements.md), stories UI-1 to UI-6 and UI-8.
**Designs:** <https://claude.ai/artifact/Pu7VfmLYrXqKhFhT9RmKTK>, page "Four themes" (owner only). Drawn samples, not the running app.
**Checked against:** `main` at `1a3f2574`. Check again before starting, because the screens will have changed.

## 1. Scope

- Dark themes: Navy (main, given first), Midnight, Graphite and Indigo (working name). HRFlow first, then Contracts and Support Desk.
- Appearance keeps Light / Dark. When Dark is on, a "Dark colour" row shows small pictures of the themes, two in a row.
- An app with no saved choice starts in light. There is no "Same as device".
- It stays in M12, after all development.
- No back-end, database, permission or calculation change.
- Not included: the UI-7 repairs and any change to the light theme beyond UI-1 and UI-2.

## 2. How it works

- `<html data-theme="dark" data-dark="midnight">`. Light / Dark stays as today.
- `[data-theme="dark"]` in `fe/src/styles/tokens.css` stays Navy. Each other theme is one block, `[data-theme="dark"][data-dark="..."]`, that only replaces values.
- The colour is saved in the browser as `hrflow-dark`. A missing or unknown value means Navy, so a theme can be removed safely.
- One list of enabled themes drives the chooser. With only Navy in it, the chooser is hidden.
- Contracts and Support Desk import HRFlow's `tokens.css`, so colours come from one place.
- Colours are written only in `tokens.css`.
- HRFlow and the Support service use different hostnames, so a browser does not share the saved choice between them. Each keeps its own. Confirm this with the owner before slice 8.

## 3. Status colours

A status must never look like something to click, and a theme must not give two different statuses the same colour. Today violet marks "Scheduled" bills, "Recorded" payroll stages and part-paid payroll rows, teal marks "Partially paid" in Finance, and "Approved" follows the main colour. In Midnight the main colour is violet, so status colours become their own tokens. Teal for "Scheduled" is the owner's decision. Because teal is already "Partially paid", that label needs another colour in Midnight.

| Status | Navy, Graphite, Indigo | Midnight |
|---|---|---|
| Approved, Sent, Issued | info colour (today: follows the main colour) | info blue `#86a6ff` |
| Scheduled, payroll "Recorded" | violet (today) | teal `#5fd0c0` |
| Partially paid (Finance) | teal (today) | pink `#f394bc` |
| Part paid (payroll) | violet (today) | pink `#f394bc` |

- In Navy, Graphite and Indigo, "Approved" moves to the info colour as well, because a status label never uses the main action colour (UI-4).
- Payroll "Recorded" and "Part paid" are already both violet in light, Navy, Graphite and Indigo. That stays; the test lists it as a known exception.
- Violet used only as decoration (initials, category tiles, chart series) stays. Check in the picture round that none of it looks clickable or selected.

## 4. Colour values

| Use | Navy | Midnight | Graphite | Indigo |
|---|---|---|---|---|
| Page | `#0b1634` | `#0d1320` | `#0b0c0e` | `#0b0f2c` |
| Side strip and menu | `#0f1c42` | `#111827` | `#101113` | `#0d122d` |
| Card | `#101d44` | `#151d2d` | `#141518` | `#131836` |
| Soft surface | `#15275a` | `#1d2739` | `#1c1e22` | `#161d3d` |
| Popup | `#15275a` | `#1d2739` | `#1c1e22` | `#1a2046` |
| Popup footer | `#1b2f66` | `#232e43` | `#22252a` | `#1f2651` |
| Popup edge | `#34498a` | `#3a486a` | `#3a3e46` | `#2e3670` |
| Lines | `#26396f` | `#27334a` | `#2b2e34` | `#282d49` |
| Input outline | `#6a7db8` | `#71809c` | `#6f757f` | `#6870b8` |
| Main text | `#e9eeff` | `#eef2f8` | `#f2f3f5` | `#ffffff` |
| Quiet text | `#9fb0dc` | `#a5b1c5` | `#a9afb9` | `#a7acc9` |
| Main button | `#3566ef` | `#7a5cf0` | `#3566ef` | `#2f33ef` |
| Links | `#8fb0ff` | `#b9a8ff` | `#8fb0ff` | `#a5b4fc` |
| Good | `#1fc27a` | `#5fd08a` | `#3ecf8e` | `#1fc27a` |
| Waiting | `#f09228` | `#f5a94a` | `#f5a63d` | `#f09228` |
| Problem | `#f58585` | `#ff8d86` | `#ff8a8a` | `#f58585` |

Soft tints, the first card's gradient and the identity hues are not fixed here. Start from the canvas tints and Navy's identity hues, and change one only if the contrast test fails.

## 5. Slices

One branch from `origin/main` and one pull request each, in this order.

| # | Slice | Story | Size | Owner sees first |
|---|---|---|---|---|
| 0 | Contrast test for themes | UI-1 | S | - |
| 1 | Readable text | UI-1 | M | Already agreed |
| 2 | Outlines, small text, dark popups | UI-2 | M | Before and after pictures |
| 3 | Theme tokens and switch, Navy only | UI-4 | L | "Approved" in its new colour |
| 4 | Midnight | UI-5 | M | Pictures of real pages |
| 5 | Graphite | UI-6 | S | Pictures of real pages |
| 6 | Indigo | UI-8 | S | Pictures of real pages |
| 7 | Chooser on in HRFlow | UI-4 | S | Real screen |
| 8 | Contracts and Support Desk | UI-3, UI-4 | M | Real screens |

**0. Contrast test.** One UI test walks pages and popups for a given theme and checks text (4.5) and input outlines (3). Start from `finance-bills-contrast.spec.js` and `finance-restyle-v2-contrast.spec.js`. It also fails when two different status groups on a page have the same colour, apart from the known pair in section 3.
Done when: it runs in light and Navy and lists today's failures.

**1. Readable text.** "Continue run", menu group names, the number on the left strip, the sorted column title, faded filter counts, hint text in popups.
Done when: no normal text is under 4.5 in light and Navy.

**2. Outlines, small text, popups.** New tokens for input outline, popup background, footer and edge. Smallest text 12px; the left strip stays 11px.
Done when: outlines are 3 or more, no table gets a new line break or cut column at 1366px, and dark popups are lighter than cards.

**3. Tokens and switch.**
- Move fixed colours that must follow the theme into tokens: first dashboard card, payroll banner, sign-in side, white text on buttons.
- Add status colour tokens (section 3) and use them in `finance-v2.css`, `payroll-v3.css` and `components.css`.
- Review the dark-only rules in the style files.
- `fe/public/js/ui.js`: apply and save `data-dark`; redraw charts on change.
- `fe/public/js/employee-pay-analytics.js` watches only `data-theme`: also watch `data-dark`.
- Check that the commissions export still prints in light.

Done when: Navy looks as after slice 2 except "Approved", and the style baseline, parity and conformance tests pass.

**4 to 6. One theme each.** Add its token block, add it to the test, and check charts, Analytics, popups, sign-in, payroll steps and the employee portal. Pictures come from the test run; the chooser is not needed yet.
- Midnight: apply section 3; check the violet chart series; never lighten `#7a5cf0` (white on it is 4.55).
- Indigo: confirm popup and outline on real pages. Its button stands out less from the card (2.3) than Navy's.

Done when: the contrast test passes for the theme and the owner accepts the pictures.

**7. Chooser.** "Dark colour" in the admin top bar, the employee top bar and the home screen. The list holds only the themes the owner chose. Keyboard works; the selected picture is marked by a border and its pressed state. The sign-in button stays Light / Dark only.
Done when: the choice survives reload and sign-out, and switching redraws charts.

**8. Contracts and Support Desk.** `support/fe/src/shared/theme.ts` and `AccountMenu.vue` get the same choice. Today they follow the computer when nothing is saved: start in light instead. Apply UI-3, update the mock-ups, extend `support/fe/tests/ui/look.spec.ts`.
Done when: the contrast test passes there for every enabled theme.

## 6. Risks

| Risk | What we do |
|---|---|
| Each theme adds checking for every new screen | The test runs per theme; ship only the themes wanted |
| Fixed colours missed, leaving blue patches in Graphite | Slice 3 first, then a picture round of every page |
| A short flash of Navy while a page loads | Set both attributes where light / dark is set today; check in slice 3 |

## 7. Checks for every slice

`lint:token-drift`, `lint:finance-tokens` and the UI tests. Update a baseline only for an agreed change. Update `docs/ui-design/tokens.md` when token values change.
