# Analytics Page — Build Plan

- **Status:** D1 to D5 and the stricter revenue rule (§2.1) accepted by the owner (3 December 2026). Phases 1 (Revenue), 2 (Compare), 3 (Commissions) and 4 (Sales performance) built. Phase 5 (converted total) needs a new decision. Recorded as D-068.
- **Chosen design:** Idea A "Dashboard", with the Compare tab from Idea B "Matrix".
- **Prototype (sample data):** https://claude.ai/artifact/FSN98zMvxq9r2XZ9rFuARj (Round 3; Sales performance comes from Round 2).
- **Risk level:** High (finance figures, commission payment records). Follow the high-risk workflow in `AGENTS.md`.

## 1. Goal

A new **Analytics** page under Finance that answers, without report-hunting: how much came in (Egypt, US, total, by product and customer), how one period compares with another, how each salesperson performs, and what commission to pay. The existing **Reports & Export** page stays unchanged.

## 2. Owner decisions

All accepted. The owner added for D2: money received from the US company is **not** revenue.

| # | Question | Decision |
|---|---|---|
| D1 | One total across EGP and USD? D-026 and D-028 forbid converted totals. | Ship with a **USD / EGP switch**, one currency at a time. Add a converted total later (Phase 5) only with a new decision and an owner-maintained monthly rate. |
| D2 | What do "Egypt" and "US" mean? In today's Local view, money received from the US company counts as Egypt revenue, so Local + Overseas is more than Consolidated. | Use the **Consolidated** figures split by the book of the receiving account. Egypt + US = Total. Money between the two companies is excluded, so Egypt here can be lower than the Local profit and loss. The screen says so. |
| D3 | What is "Sales collected" for a salesperson? | The commission base (invoice net before VAT, recorded when fully paid). It ties exactly to the payout and does not change when a customer is reassigned. It leaves out partly paid invoices and customers at 0%. |
| D4 | May a period that is still running be marked as paid? Today the server allows it. | No. Block it on the server. |
| D5 | Who can see the page? | `finance.report.read` for Revenue and Compare, `finance.commission.read` for Sales performance and Commissions, `finance.commission.write` to record or undo payment. No external-viewer role in this version. |

### 2.1 D2 check (read-only, ledger rows dated up to 31 December 2026)

- Every money-in row on every account is either a movement between own accounts (including all US company money) or an invoice receipt. Nothing is counted twice, and no US company money counts as revenue.
- The overseas account has **no money-in rows**. The owner confirms no US revenue is recorded for 2025 so far (it may be added later) and that 2026 will have it.
- No money-in is recorded for 2026.
- **Weak spot in the code:** `cash_basis.classify` counts any money-in as revenue unless it is a recorded transfer or has a cost category. US money entered as a plain deposit would count.
- **Approved rule:** Analytics counts only money-in that is linked to an invoice, is a revenue receipt, or has a revenue category (intercompany still excluded). Anything else shows as "Not counted, needs review". Current figures do not change. The existing reports keep their rule.

## 3. Screens

All tabs sit in the existing finance shell, use `.fv` styling and tokens, and work in light and dark.

### 3.1 Revenue (Idea A)
- Period chips Month / Quarter / Half / Year, then "Show *period* compared with *period*".
- Company switch Egypt / US / Consolidated, currency switch (D1), product and customer filters.
- Four cards: total (hero card), Egypt, US, top product.
- Monthly stacked columns (Egypt, US), product bars with change, customer table with change.
- An **Untagged revenue** row whenever money has no product.

### 3.2 Compare (Idea B)
- Table: rows Product / Company / Customer, columns months, quarters, halves or years, darker cell = more money.
- Click two column headings to compare. Panel below: total change, percentage, and what moved up or down.
- **Equal months only** (on by default): when one period is not finished, compare the months present in both, and say so.

### 3.3 Sales performance (Round 2)
- Buttons: Whole team, then one per salesperson.
- Team ranking; per person: sales collected, change, commission earned, share of team, quarterly trend, customers, link to their commission report.
- The product mix splits each commission base across invoice lines by line total.
- No targets or quotas.

### 3.4 Commissions (Idea A)
- Cards: To pay now, Paid this year, Earned in the running period.
- Status pills All / To pay / Paid / In progress, salesperson filter.
- One row per salesperson per period (month or quarter, following `settlement_frequency`).
- **Review** opens a side panel: invoice, customer, date fully paid, net before VAT, rate, commission, totals per currency, Mark as paid (date, reference), Undo, Print statement, Download Excel.
- A "Not earned yet" list: open invoices of that salesperson's customers.
- Commissions are never converted between currencies.

The three-step pay run (Idea C) is **not** in scope.

## 4. Rules the numbers follow

- Revenue is **cash basis** (money received, including VAT collected), the same classification as `finance/cash_basis.py`. Reversals reduce the period they are dated in. Money from the US company is never revenue. Analytics uses the narrower rule of §2.1.
- Invoice receipts are split across invoice lines by line total to give product figures (existing behaviour).
- Commission is earned when an invoice is fully paid, on the net before VAT, at the rate stored on the commission row. Void rows are excluded.
- A period is "To pay" when it has ended and has unsettled rows; "In progress" when it has not ended.
- Every screen total must equal the sum of its rows, and the Revenue figures plus "Not counted, needs review" must equal `revenue-breakdown` for the same filters.
- A year with no US receipts shows **"No US revenue recorded"**, not zero. A comparison involving such a year says that US and Total are not like for like, and gives no US percentage change.

## 5. Backend

No schema change in Phases 1 to 4.

| Change | Where |
|---|---|
| Add `customer_id` and a `counted` flag (the §2.1 rule) to revenue breakdown rows (additive; existing reports ignore the flag) and test the consolidated split of D2 | `finance/services/reports_service.py` (`get_revenue_breakdown`), `finance/routers/reports.py` |
| New `GET /api/finance/commissions/periods?year=`: per salesperson and period, totals per currency, status, due amount. Include unsettled earlier years so nothing owed is hidden | `finance/services/commissions_service.py`, `finance/routers/commissions.py`, `finance/schemas.py` |
| New `GET /api/finance/commissions/performance`: commission base and amount by salesperson, customer, product, month and currency | same |
| New `GET /api/finance/commissions/pending-invoices?salesperson_id=`: open invoices of their customers | same |
| New `GET /api/finance/commissions/statement.xlsx` with formula-injection defence and an export audit entry | same, `finance/services/excel_exporter.py` |
| Refuse settlement of a period that has not ended (D4) | `CommissionsService.settle` |

Reused as they are: `GET /commissions/report`, `POST /commissions/settlements`, its undo, and the idempotency keys. Filtering and comparison of revenue happen in the browser over breakdown rows; move them to the server only if load time requires it.

## 6. Frontend

- New partial `fe/src/partials/admin/sections/finance-analytics-page.html`, section `a-finance-analytics`, included in `fe/src/index.html`.
- Register it in `partials/admin/sidebar.html`, `public/js/finance-nav.js`, `admin-nav.js`, `router.js` (tab in the URL) and `ui.js` (title).
- New script for the page, API calls beside the existing finance API modules, styles in `finance-v2.css` under `.fv`. No new chart library, no colour literals, no inline styles.
- Reuse `fv-table`, `fv-pill`, `fv-dialog`, `data-hv-dropdown`, the book switcher and the existing drawer pattern.
- Add mock data and handlers to `fe/finance-api.js` (`FinanceMockState`, `FinanceApi`), including monthly and quarterly salespeople, two currencies, a partial period and untagged revenue.
- The page name avoids `finance-analytics`, which an existing UI spec already uses.

## 7. Phases

Each phase is one pull request with tests.

| Phase | Delivers | Done when |
|---|---|---|
| 1 | Page shell and Revenue tab | Egypt + US = Total for each currency; intercompany money excluded; a plain uncategorized deposit is not counted; figures reconcile with `revenue-breakdown`; light and dark |
| 2 | Compare tab | Any two month, quarter, half or year columns compare; equal-months rule tested on a partial period |
| 3 | Commissions tab | Monthly and quarterly salespeople; totals match `commissions/report` to the cent; pay and undo work; running period refused; Excel and print match the screen |
| 4 | Sales performance tab | Figures tie to the commission rows for the same period |
| 5 (only if D1 approves) | Converted total | New decision entry, rate table and migration, every converted figure shows its rate |

Commissions comes before Sales performance because paying people is the stated need.

## 8. Tests

- Backend (`be/tests/`): consolidated split by book; intercompany exclusion; the §2.1 counting rule; period grouping and status including year boundaries; voided and settled rows; refusal of a running period; 403 for each permission; export audit and formula injection.
- UI (`fe/tests/ui/finance-analytics-page-*.spec.js`): one spec per tab, mock mode, no console errors, light and dark.
- Checks: `npm run build`, `npm run lint:finance-tokens`, `npm run lint:token-drift`, style baseline.

## 9. Data readiness (check on production before Phase 1)

- **US customer receipts:** record 2026 (and any later added 2025) receipts on the overseas account against their invoices or as revenue receipts. Money sent from the US company to Egypt stays recorded as a transfer.
- **2026 receipts:** record or import them, or comparisons with 2025 have nothing to compare.
- **US transfer references:** `240012` and `25010007` are gaps in the numbering. Confirm whether those transfers happened.
- **Product tags:** the historical invoice importer sets no product on invoice lines, so older revenue would show as Untagged and product comparisons with 2025 would be weak. Measure the untagged share by year. Tagging history is a separate task.
- **Commission history:** commissions are created only when a receipt is recorded and the customer already has a salesperson and a rate above 0. There is no backfill. Count paid invoices of commissioned customers that have no commission row.
- **Salesperson setup:** confirm each customer's salesperson, rate and each salesperson's monthly or quarterly frequency.

## 10. Records to update during the build

`docs/project-context/04-decision-log.md` (D-068) and `05-roadmap-and-next-slices.md`.

## 11. Not in scope

A later, separate **income report** covering money received from the US company, with Egyptian tax and legal treatment. Changes to the current Reports & Export page, targets or quotas, the pay run, external user access, automatic exchange rates, backfilling product tags or commissions.
