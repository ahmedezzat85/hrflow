# Analytics Hub (Gallery, Report List, Customize) — Plan

- **Status:** Design approved by the owner on 6 December 2026. Phases H1 to H5 built (see sections 10 and 11).
- **Design canvas:** https://claude.ai/artifact/JVQerX5ocwy6ry6TVnLdWW (boards 1 to 5 are the approved design; the later boards are discarded ideas).
- **Risk level:** Medium. Navigation and front-end structure; no money figures change in H1. Follow the standard workflow in `AGENTS.md`; the income report (see `income-report-plan.md`) is high risk.
- **Decision to record when accepted:** D-069 (hub structure). The income report is D-070.

## 1. Goal

Make Analytics a place that can hold many reports for years, built a report at a time by the owner, without hard navigation or data nobody asked to see. Today every report is a horizontal tab inside one page; that stops working at about eight reports.

## 2. Owner decisions (6 December 2026)

| Topic | Decision |
|---|---|
| Home | A gallery of report cards, as in design board 1: Pinned row, groups (Money in, Sales team), and an "Available to add" shelf of reports that are switched off. |
| Navigation | Gallery for choosing; a left list of reports once a report is open; search with Ctrl K from anywhere. Reports are never tabs beside each other. |
| Tabs | Only inside one report, for views of the same figures (for example Overview, Transactions, Transfers). |
| Look | Same page style as the existing app (the style of the current Analytics pages). Idea 3's month cards and money-flow graph are used on the income report. |
| Growth | New reports are registered once, arrive switched off, and the owner switches them on in Customize. |
| Reports & Export page | Untouched. Nothing is added to it. |
| Audience | A report is listed, searchable and openable only for roles that hold its permission. |

## 3. How it works

- **Report registry** (one front-end module): each report has `id`, title, one-line description, group, icon, required permission, entity scope (company, Egypt, US), preview kind (spark or bars), and `defaultOn`. The gallery, the left list, search and Customize all read this one list. Adding a report means adding one entry and its page.
- **Pages and addresses:** each report is its own page with its own address, following the app's existing page-routing pattern (confirm in H1; the current page id is `a-finance-analytics`). Browser back returns to the previous report or the gallery. Old links to `#revenue`-style tabs keep working through a redirect.
- **Left list:** same groups as the gallery, a "All reports" link at the top, a find box, Pinned on top once there is a pin, folding groups that remember their state, a fold-to-icons mode on desktop, and on phones a Reports button that opens a bottom sheet.
- **Search (Ctrl K):** searches titles, descriptions and group names of the reports the user may see.
- **Customize:** switch on/off, choose the group, pin, and reorder inside a group. Reports the user may not see are not shown at all.
- **Preferences storage:** per user, in the browser first (no schema change). Moving them to the server, so they follow the user between machines, is an open question (section 8).
- **Previews on cards:** small sparklines and bars come from a light "preview" call per report, loaded after the gallery paints, and never block it. A card without data shows its description only.

## 4. Phases

| Phase | Delivers | Done when |
|---|---|---|
| H1 | The shell: registry, gallery home, left list, search, Customize, pins; the four existing reports (Revenue, Compare, Sales performance, Commissions) moved into it with unchanged content and permissions; the tab bar removed | Every existing figure and export is byte-for-byte the same; a user without a permission sees neither the card, the list entry nor the search hit; mock mode covers admin and employee |
| H2 | Egypt income backend (see `income-report-plan.md`) | Counted + needing review = Local profit and loss revenue, to the cent, for any period |
| H3 | Egypt income page: Overview, Transactions, Transfers views, month cards, flow graph, reconciliation, review flow | Matches the design; no console errors; light and dark |
| H4 | Excel export for the accountant, audited; phone polish | Export equals the screen; formula-injection test |

H1 is a front-end change only. H2 can be built in parallel with H1 because it is backend only.

## 5. Files expected to change in H1

`fe/src/partials/admin/sections/finance-analytics-page.html` (replace the tab bar with the shell and per-report sections), `fe/public/js/finance-analytics-page.js` (split the per-tab logic into per-report modules; keep `TAB_PERMISSIONS` as the registry permissions), a new registry module and shell module under `fe/public/js/`, `fe/public/js/finance-nav.js` (page routing only), `fe/src/styles/modules/finance-v2.css` (shell classes under `.fv`, tokens only), `fe/api/finance/*` mock handlers for previews, and the generated `fe/finance-api.js` via the project's script. No `be/` change.

## 6. Tests

- UI (`finance-analytics-hub.spec.js`): gallery shows only permitted reports; switched-off reports appear only under "Available to add"; switching on adds the card, list entry and search hit; pin appears on Home; each existing report still renders its figures; back button; Ctrl K; phone sheet; light and dark; no console errors.
- Existing specs (`finance-analytics-page-*.spec.js`) updated for the new entry points, not weakened.
- Checks: `npm run build`, `lint:finance-tokens`, `lint:token-drift`, the style baseline, route-guard inventory.

## 7. Risks

- Moving the four existing reports into the shell could change what they show. Mitigation: H1 changes no figure; compare mock outputs before and after.
- Hiding by permission in the front end is not security. Every report endpoint keeps its `require_permission` check; the registry only decides what to show.
- Per-browser preferences mean a different machine starts from the defaults.

## 8. Open questions

1. **Preferences:** per user in the browser (recommended for H1, no schema), or on the server so they follow the user? A server store needs a small table and a migration.
2. **Default on:** recommended defaults are the four current reports plus Egypt income for owner and accountant; everything else off.

## 9. Records to update during the build

`docs/project-context/04-decision-log.md` (D-069, D-070), `05-roadmap-and-next-slices.md` section 3S.

## 10. What H1 delivered, and what it left for later

Built: registry (`fe/public/js/finance-analytics-hub.js`), gallery home with Pinned, groups and "Available to add", the report list (find box, folding groups, Customize), breadcrumb and Pin on each report, Ctrl K search, Customize (switch on or off, group, order, pin, reset), preferences kept in the browser, a Reports button that opens the list on phones, and deep links such as `#/finance/analytics/compare`. The four reports keep their content and permissions; the tab bar is gone. Spec: `finance-analytics-hub.spec.js`.

Left for later: folding the list to icons, a bottom sheet for the phone list (H1 opens it inline), and moving preferences to the server. Browser back from a report returns to the gallery, not to the previous report, because switching reports replaces the address instead of adding to it.

## 11. What H5 delivered

- **Card previews.** Each gallery card shows a 12-month chart, a headline figure and its change against the 12 months before (`finance-analytics-previews.js`). Previews read the data the report already uses: Egypt income from the income endpoint, Revenue and Compare from the revenue breakdown, Sales performance and Commissions from the commission performance rows. The running month is left out. A card shows one currency: USD when it moved in the window, else the first other currency that did (amounts in different currencies cannot be ranked, and nothing is added across currencies). The caption names the currency. A preview that fails to load is left out and the card still opens its report. Results are cached for five minutes; switched-off cards make no request.
- **Link strip.** Egypt income has a button that opens the Local profit and loss for the period and currency on screen (book view set to Local, custom dates), so the tie-out can be checked there.
- Back button (follow-up): switching reports, or returning to the gallery, adds a history step, so Back steps through them. Still left: folding the list to icons, the phone bottom sheet, server-stored preferences.

## 12. Matching the agreed boards (16 December 2026)

The owner found the built screens unlike the approved boards. Rebuilt to match them:

- **Home:** wide search bar; pinned reports as headline cards (first one highlighted; Egypt income, Revenue and Commissions are pinned by default); compact cards with a small chart, "New" on Egypt income, violet for the sales team. Pinned reports also stay in their groups.
- **Report pages:** full-height report list; Pin and Export Excel beside the title.
- **Egypt income:** one-line toolbar; compares with the period before by default; segmented views; source colours on the cards; whole amounts without ".00" in headline figures (tables and the tie-out keep cents); flow ribbons beside a profit and loss panel; "USD sent / EGP credited" transfers; reconciliation card.
- **Customize:** its own page with drag (or arrow keys on the handle) to reorder.
- **Phone:** the report list is a bottom sheet.

Left out on purpose: the "Whole company" selector (only Egypt income is tied to one entity, and it says so), the "statements to pay" line on the Commissions card (it shows the change against the month before), folding the list to icons, and the future reports the boards used as examples.

## 13. No comparison, and four more reports (17 December 2026)

- **No comparison:** the Compare list on Egypt income (and on each new report) starts with "No comparison". It hides the change badges and the "vs" text, and stays chosen when the period or length changes.
- **Added, switched off by default, no new endpoints:** Cash position (balances and cash flow, all accounts), Profit and loss summary, Spend by category, Tax and statutory (remitted report and withholding credits). The last three are the Local book only, like Egypt income. They share one page shell in `finance-analytics-more.js`. Each links to its full report in Reports & Export.
- **Not done:** proof of payment on the tax page (the remitted report does not carry it), a month-by-month trend chart on these pages, card previews and pinned headlines for the new reports (a pinned one shows its name and "Open the report").
- **Chosen to stay in Reports & Export:** trial balance, balance sheet, general ledger.
- **Later:** Who owes us (receivables aging) was the next one suggested.

## 14. Analytics as its own module, and the chart home (20 December 2026)

Agreed from the "Analytics: new home, shorter income, chart ideas" mockups. Replaces the gallery home and the in-page report list of sections 4 and 5.

- Analytics is a rail item, shown to people with `finance.report.read` or `finance.commission.read`. The report list is in the navigation panel (and so in the phone menu). The address stays `#/finance/analytics/...`, so saved links work.
- Home: "Needs your attention" (deposits to review, overdue invoices, the next statutory obligation), then one chart card per pinned report with a one-line answer. Egypt income also shows the running total against last year.
- One period, comparison and currency for home and the reports. Compare and Commissions keep their own controls. Revenue and Sales performance cannot show "No comparison".
- Egypt income: a one-sentence answer, four source figures, the monthly chart (stacked, or one per source on its own scale), a waterfall from the comparison period (hidden with No comparison), and the flow picture behind "Show where the money lands".
- Cash position: month-end line and months of cover (cash on hand divided by the average money paid out per month of the period; a guide, not a forecast). Month ends come from one balances request each.
