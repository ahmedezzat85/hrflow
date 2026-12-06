# Income Report (Money Received from the US Company) — Plan

- **Status:** Owner answers received 6 December 2026; scope narrowed the same day. Nothing is built. Phase 1 can start.
- **Origin:** D-068 leaves money received from the US company out of Analytics revenue. The owner asked for it to be covered in a separate income report that works with the Egyptian tax reports.
- **Risk level:** High (finance figures that may support tax filings). Follow the high-risk workflow in `AGENTS.md`.
- **Decision to record when accepted:** D-069.

## 1. Goal and scope

A picture, for the owner and the accountant only, of what the **Egyptian entity** received from the US company: how much, when, in USD sent and EGP received, and how it adds up in the Local profit and loss. It matters only for the Egyptian entity (the Local view). It is not a company-wide report and it changes no company-wide figure.

HRFlow does not decide tax or legal treatment (D-028). The report shows facts and never calculates tax.

## 2. Owner decisions (6 December 2026)

| Topic | Decision |
|---|---|
| What the money is | Payment for software development services. Everything else between the companies is internal. No classification field. |
| How it is recorded | **A transfer** from the US account to the Egyptian account. That transfer is the only record. |
| Invoices | **Not used.** Intercompany payments are not mixed with customer invoices. No invoice linking, no invoice figures. |
| Written agreement | None yet (under development). The report carries a standing note. |
| VAT | None (0%). No VAT field. |
| Currency | Sent in USD. EGP is shown only when the Egyptian account received EGP (what the bank credited); never computed from a rate. |
| Periods | Month, quarter, half, year. |
| Audience | Only the owner and the accountant. Audited Excel export; no sign-off or lock. |
| Costs paid by the US company | Out of scope. |

## 3. What the system already does

An inter-book transfer is one row: USD sent, EGP received, rate, bank reference, fee, status, note. The Local view counts it as "Income from overseas entity" (Local revenue); Overseas reads it as an outflow; Consolidated removes it (D-028). The new report adds no data entry and no schema change: it reads those rows.

## 4. Plan

| Phase | Delivers | Done when |
|---|---|---|
| 1 | The Income report (read-only, existing data) | Its total equals the Local profit and loss line "Income from overseas entity" for the same period, to the cent; voided and in-transit transfers handled; USD never added to EGP |
| 2 | Excel export for the accountant, audited, with the agreement note | Export equals the screen; formula-injection test |

Backend: `GET /api/finance/reports/income-from-overseas?date_from=&date_to=` (transfers, totals per currency, review flags, reconciliation terms) and an `.xlsx` twin, in `reports_service.py` and `routers/reports.py`. Access `finance.report.read`. No migration.

## 5. The screen

Placed with the Egyptian entity's other reports (Reports & Export, Local view), not in Analytics, because it is local-only and sits beside the Local profit and loss.

- **Header:** "Income from the US company" with a fixed "Egypt entity" label, period chips (Month, Quarter, Half, Year) and a period picker.
- **Cards:** Received (USD sent), Received in EGP (only if converted), Number of transfers, Needs review.
- **Chart:** monthly columns of USD received.
- **Table:** date, bank reference, USD sent, EGP received, effective rate, fee, status (settled / in transit / awaiting match), note. Only settled transfers with both legs confirmed count toward totals; the others are listed apart.
- **Reconciliation strip:** Local revenue (profit and loss) = receipts from customers + income from the US company. Each part links to its report; a difference is shown, never hidden.
- **Review flags (never blocking):** a transfer with no reference; a transfer still in transit; a transfer that looks recorded twice.
- **Standing note:** "No written services agreement is on file."
- **Export Excel** (Phase 2).

## 6. Tests

Backend: ties to `cash_basis.classify_view` Local "Income from overseas entity" for any period; voided, in-transit and one-legged transfers; reconciliation terms; RBAC; export audit and formula injection. UI (`finance-income-report.spec.js`): mock mode, light and dark, no console errors, flags and reconciliation. Checks: build, `lint:finance-tokens`, `lint:token-drift`, style baseline, route-guard inventory.

## 7. Risks

- No written agreement yet: shown as a standing note; tell the accountant.
- Reading a label as a tax opinion: the screen records what happened only.
- Bank account numbers never appear in the report, export or logs; accounts are shown by name.

## 8. Records to update during the build

`docs/project-context/04-decision-log.md` (D-069, linked from D-028 and D-068) and `05-roadmap-and-next-slices.md`.
