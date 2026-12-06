# Egypt Income Report (Money In, All Sources) — Plan

- **Status:** Owner answers received 6 December 2026; design approved the same day (design canvas boards 2 and 3 in `analytics-hub-plan.md`). H2 (backend), H3 (the page) and H4 (Excel export) are built. The plan is complete; D-070 is recorded.
- **Origin:** D-068 leaves money received from the US company out of Analytics revenue. The owner asked for an income report for the Egyptian entity that shows all money in, with the US transfers as one source, and that works with the Egyptian tax reports.
- **Risk level:** High (finance figures that may support tax filings). Follow the high-risk workflow in `AGENTS.md`.
- **Decision to record when accepted:** D-070. The Analytics shell is D-069 (`analytics-hub-plan.md`).

## 1. Goal and scope

A picture, for the owner and the accountant only, of **all money received by the Egyptian entity**, by source, and how it adds up in the Local profit and loss. It lives in Analytics as a report in the Money in group (Egypt only). It is not on the Reports & Export page, not a company-wide report, and it changes no company-wide figure. HRFlow does not decide tax or legal treatment (D-028); the report shows facts and never calculates tax.

## 2. Owner decisions (6 December 2026)

| Topic | Decision |
|---|---|
| What the US money is | Payment for software development services, recorded as **a transfer** from the US account to the Egyptian account. No invoice, no classification field, no VAT (0%). |
| Written agreement | None yet. The report carries a standing note: "No written services agreement is on file." |
| Currency | The US transfer is in USD. EGP is shown only when the Egyptian account was credited in EGP (what the bank credited), never computed from a rate. USD and EGP are never added. |
| Periods | Month, quarter, half, year, with a compare period. |
| Audience | Only the owner and the accountant. |
| Out of scope | Costs paid overseas. |

## 3. Sources and the one rule

Money in to the Egyptian entity is split into four sources, using the same rules as D-068 so the numbers agree with Revenue:

1. **Customer invoices:** money linked to an invoice.
2. **Direct and other receipts:** a revenue receipt or a revenue category, no invoice.
3. **From the US company:** an inter-book transfer into a Local account (the Local view's "Income from overseas entity").
4. **Needs review:** money in that is none of the above. The Local profit and loss still counts it.

Money moved between the entity's own accounts is shown beside the report as "Not income", never counted.

**Reconciliation (always on screen):** sources 1 to 3 + needing review = Local profit and loss revenue for the same period, with the difference shown, never hidden. Each part links to its report.

## 4. Backend (H2)

`GET /api/finance/reports/income-by-source?date_from=&date_to=&currency=` in `reports_service.py` and `routers/reports.py`: totals per source, per month, the reconciliation terms, the transfer list (date, reference, USD sent, EGP credited, rate, fee, status) and a paged transaction list for the ledger view. Reuse `revenue_breakdown` classification and `cash_basis.classify_view`; no second classifier. Access `finance.report.read`. No migration. The figures follow the ledger exactly as the Local profit and loss does, so a transfer whose money-in row exists counts even while it is still in transit; it carries a "not settled" flag instead of being left out. Bank account numbers never appear; accounts are shown by name.

Review flags (never blocking): money with no source (needs review), a transfer with no reference, a transfer still in transit, a transfer that looks recorded twice.

## 5. The screen (H3, design board 2)

Page in the Money in group, "Egypt entity only" badge, period chips with a compare period, USD/EGP switch, Pin and Export Excel. Views inside the report: **Overview** (four cards, review strip, money by month, by source, month cards, flow graph, US transfers, reconciliation), **Transactions** (every item with source badges and a Classify action for needs-review rows), **Transfers**. Classify opens the existing categorize flow; it does not add a new write path.

## 6. Export (H4)

An `.xlsx` twin of the screen, audited, with the agreement note; formula-injection safe.

## 7. Tests

Backend: the four sources tie to Local profit and loss revenue for any period (including one with voided, in-transit and one-legged transfers, and money between own accounts); USD never added to EGP; RBAC; export audit and formula injection. UI (`finance-income-report.spec.js`): mock mode, light and dark, no console errors, flags, reconciliation, Classify. Checks: build, `lint:finance-tokens`, `lint:token-drift`, style baseline, route-guard inventory.

## 8. Risks

- No written agreement: standing note; tell the accountant.
- Reading a label as a tax opinion: the screen records what happened only.
- Revenue and this report disagreeing: prevented by sharing one classifier and showing the reconciliation.

## 9. Records to update during the build

`docs/project-context/04-decision-log.md` (D-070, linked from D-028, D-068 and D-069) and `05-roadmap-and-next-slices.md`.

## 10. What H2 delivered

`ReportsService.get_income_by_source` and `GET /api/finance/reports/income-by-source` (`date_from` and `date_to` required, optional `currency`, `limit`, `offset`; permission `finance.report.read`; read-only; no migration). The response has totals per currency and source, a monthly series, a reconciliation row per currency (counted, needing review, total, Local profit and loss revenue taken from `get_profit_and_loss`, difference), the US transfers with their flags (`no_reference`, `not_settled`, `possible_duplicate`), and a paged item list for the Transactions view. A receipt on an intercompany invoice is counted with the US company, because the Local view already labels it "Income from overseas entity". Tests: `be/tests/test_finance_income_by_source.py`.

## 11. What H3 delivered

The Egypt income report in the Analytics hub (Money in group, "Egypt entity only" badge): period chips with a compare period, a USD and EGP switch, Overview (four cards, the needs-review strip, money by month, by source, month cards, the money-flow graph, the latest US transfers, the reconciliation strip and the standing agreement note), Transactions (source filters with counts, find box, Classify on needs-review rows through the existing transaction editor, the report reloads when it closes) and Transfers (sent, credited, rate, fee, accounts, flags). Money sent in USD but credited in EGP appears in the EGP figures, and the USD view says how much more was credited in EGP. Files: `fe/public/js/finance-analytics-income.js`, `getIncomeBySource` in `fe/api/finance/reports-api.js` (with mock data), spec `finance-analytics-income.spec.js`. Not in H3: the Export button (H4).

## 12. What H4 delivered

`GET /api/finance/reports/income-by-source/export` (same parameters, permission `finance.report.read`, `Cache-Control: no-store`) returns an `.xlsx` with four sheets: Summary (per currency: the four sources, total, counted, Local profit and loss revenue, difference, not income, plus the standing notes including "No written services agreement is on file"), Monthly, Transactions (every item, not one page) and US transfers. Money cells are numbers, text cells are formula-safe, and currencies are never added. Every download writes an export audit row (`report_key` `income_by_source`, period and currency). The Export Excel button sits in the report's toolbar. Tests: `test_the_export_matches_the_screen_is_audited_and_formula_safe` and the UI export test.
