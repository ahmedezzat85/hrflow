# Income Report (Money Received from the US Company) — Plan

- **Status:** Owner answered Q1 to Q9 on 6 December 2026 (§3). Nothing is built. Phase 1 can start.
- **Origin:** Raised by the owner on 3 December 2026 while accepting D-068 (Analytics): money received from the US company is not revenue, so Analytics leaves it out. "We can cover that matter in another kind of reporting as income reports, which accounts for the taxes and legal matters in Egypt."
- **Risk level:** High (finance figures that may support tax filings). Follow the high-risk workflow in `AGENTS.md`.
- **Decision to record when accepted:** D-069 (next free number).

## 1. Goal

One report, for the owner and the accountant, that answers: **how much money did the Egyptian company receive from the US company, in which period, in what form, and with what paperwork behind it?** Amounts are in USD, the currency transferred, with the invoice behind it, and reconciles to the existing Local profit and loss.

HRFlow does not decide tax or legal treatment (D-028). The report gathers and labels the facts an accountant needs and makes gaps visible. It never calculates tax.

## 2. What the system holds today (verified in code)

| Fact | Where |
|---|---|
| Money between the two companies is an inter-book transfer between accounts of different books (`Local`, `Overseas`). It is one row with the USD sent, the EGP received (`from_amount`, `to_amount`), the rate (`fx_rate`), the bank exchange reference, the fee, the settlement status and a free note. A wrong one is voided, never edited (D-054). | `finance/models.py` `AccountTransferDB`, `books.py` |
| The Local view reads such a transfer as "Income from overseas entity" and counts it as Local revenue; Overseas reads it as "Transferred to local entity"; Consolidated eliminates it. | `cash_basis.classify_view`, D-028 |
| A local invoice to the US company uses a customer marked `is_intercompany`; its receipt is eliminated in Consolidated and shown as "Intercompany income" in Local. | `cash_basis._is_intercompany_receipt` |
| Transfers **cannot be linked to an invoice**. A payment by the US company can be recorded as a transfer, or as a receipt on an intercompany invoice; doing both would count it twice in the Local view. | `cash_basis.py`, `settlement` code |
| The overseas account is partly visible: its balance is known movements plus owner checkpoints (D-028). | D-028 |
| Analytics Egypt revenue excludes this money on purpose (D-068), so Analytics Egypt can be lower than the Local profit and loss. | D-068 |

Data readiness (measure on production first): number and size of inter-book transfers per year; transfers with no note; two numbering gaps in US transfer references (`240012`, `25010007`) still to be confirmed; no US customer revenue is recorded for 2025.

## 3. Owner answers (6 December 2026)

| # | Question | Answer | Effect on the plan |
|---|---|---|---|
| Q1 | What is each transfer legally? | **Payment for services** (software development). Everything else between the companies is internal. | No "nature" field and no classification work: every transfer from the US company is a service payment. |
| Q2 | Agreement and invoices? | An invoice exists for each payment. There is **no written agreement yet**; it is under development. | The invoice is the evidence. The report links money to invoices (§4.4). The missing agreement is shown as a standing note in the report and export (§9). |
| Q3 | Audience | Only the owner and the accountant. | Working report plus an audited Excel export. No sign-off or period lock. |
| Q4 | Which EGP value counts? | The money is transferred **in USD**. | USD is the figure. EGP received is shown only when the receiving account is in EGP (what the bank actually credited); it is never computed from a rate. To confirm in Q9. |
| Q5 | Periods | All: month, quarter, half, year. | Same chips as the other Analytics tabs. |
| Q6 | VAT or withholding per item | None: **0% VAT**. | No VAT field. The report shows each invoice's VAT and flags any that is not 0 as a check. |
| Q7 | Costs paid by the US company | None; it is only payment for development services. | Out of scope. |
| Q8 | Documents per transfer | **An invoice.** | No transfer attachments. The invoice (already stored and authorized) is the document. |

### Q9 (answered)

| # | Question | Answer | Effect on the plan |
|---|---|---|---|
| Q9 | How is such a payment recorded today: as a transfer from the US account to the Egyptian account, as a receipt on the invoice of the intercompany customer, or both? Does the Egyptian account receive USD or EGP? | HRFlow has both ways. Recording the same money both ways counts it twice in the Local view (income from the US company and intercompany income). The answer decides the link rule in §4.4 and the EGP column. | **Recorded as a transfer** from the US account to the Egyptian account. Whether the Egyptian account receives USD or EGP was not stated; the report handles both (§4.2). | A transfer is the one record of the money. Phase 2 links it to the invoice it pays and the invoice then needs no second receipt. Phase 1 flags any invoice receipt on the intercompany customer that matches a transfer in amount and date as a possible double record. |

## 4. Design

### 4.1 Placement

A new tab **Income** in the Analytics page, beside Revenue, Compare, Sales performance and Commissions. It reuses the period chips and `.fv` styling. Access: `finance.report.read`. The Excel export is audited with the existing export audit. (A section in Reports & Export was rejected: that is the crowded page.)

### 4.2 The report

For the chosen period, in USD:

- **Cards:** received from the US company, invoiced to the US company, still to be received (invoiced minus received), and a count of items needing review.
- **Money received** (inter-book transfers into the Egyptian company): date, bank reference, USD sent, EGP received only if converted, fee, status (settled, in transit, awaiting match; only settled with both legs confirmed counts toward totals), the invoice it pays.
- **Invoices to the US company** (customers marked intercompany): number, date, amount, VAT (expected 0), status, paid by which transfer.
- A monthly column chart of money received.
- **Reconciliation panel:** Local profit and loss revenue = Analytics Egypt revenue + intercompany income + income from the US company. Each term links to its own report; any difference is shown, not hidden. This closes the gap D-068 left between Analytics Egypt and the Local profit and loss.

Review flags (never blocking): a transfer with no invoice; an invoice with no payment past its due date; an invoice whose VAT is not 0; a transfer and an invoice receipt of the same amount close in date (possible double record, Q9); a transfer that differs from its invoice (fees or rounding). Totals are USD only unless a transfer was converted, and then EGP is shown beside it, never added to USD.

### 4.3 Linking money to invoices

Today a transfer cannot be linked to an invoice. Add the link (Phase 2) with the settlement pattern of FUX-406: a transfer into the Egyptian account can be applied to one or more open invoices of the intercompany customer, the invoice becomes paid or partly paid, and no second ledger row is made, so nothing is counted twice. Applying more than the transfer, or more than the invoice's open amount, is refused. Undoing or voiding the transfer reopens the invoices.

### 4.4 What it does not do

No tax calculation or return, no period lock or sign-off, no exchange-rate table, no change to Revenue, Compare, Sales performance or Commissions, and no change to the existing profit and loss reports (D-026, D-028).

## 5. Backend

| Change | Where |
|---|---|
| `GET /api/finance/reports/income-from-overseas?date_from=&date_to=`: transfers, intercompany invoices, totals, review flags, reconciliation terms | `reports_service.py`, `routers/reports.py`, `schemas.py` |
| Link a transfer to intercompany invoices; refuse over-application; reopen on undo or void | `settlement_service.py`, `transfers_service.py`, `routers/transfers.py`; migration for the link table |
| `GET .../income-from-overseas.xlsx` with formula-injection defence and an export audit entry | `excel_exporter.py` |

Reading uses `finance.report.read`. Linking uses `finance.account.write` (as transfers today); confirm in the RBAC inventory.

## 6. Frontend

New script `fe/public/js/finance-analytics-income.js` and a pane in `finance-analytics-page.html`; styles under `.fv` in `finance-v2.css`; no colour literals; mock data in `FinanceMockState` with settled, in-transit and unlinked transfers, paid and unpaid invoices, and one invoice with VAT. Phase 2 adds an "Apply to invoices" action on a transfer.

## 7. Phases

Each phase is one pull request with tests.

| Phase | Delivers | Done when |
|---|---|---|
| 1 | Read-only Income tab from existing data: money received, invoices to the US company, USD totals, review flags, reconciliation panel. No schema change. | "Received from the US company" equals the Local profit and loss "Income from overseas entity" line for the same period to the cent; voided and in-transit transfers handled; USD never added to EGP |
| 2 | Link transfers to invoices (settlement), over-application refused, undo reopens | Paid invoices equal linked transfers; no double count in the Local view; audit entries |
| 3 | Excel export, audited, with the standing agreement note | Export equals the screen; formula-injection test |

Phase 1 can start now. Phase 2 follows once Phase 1 is reviewed.

## 8. Tests

- Backend: Phase 1 ties to `cash_basis.classify_view` Local "Income from overseas entity" for any period; voided, in-transit and one-legged transfers; VAT flag; double-record flag; reconciliation terms add up; RBAC; export audit and formula injection. Phase 2: partial and full application, refusal of over-application, undo and void reopen invoices.
- UI (`fe/tests/ui/finance-analytics-page-income.spec.js`): mock mode, light and dark, no console errors, flags and reconciliation.
- Checks: `npm run build`, `npm run lint:finance-tokens`, `npm run lint:token-drift`, style baseline, route-guard inventory.

## 9. Risks

- **No written agreement yet.** The report and export carry a standing note: "No written services agreement is on file." It is removed when the owner records the agreement's reference and date (a later small setting). The accountant should be told; this plan does not judge its effect.
- **Double recording** of one payment as a transfer and an invoice receipt (Q9): flagged in Phase 1, prevented in Phase 2.
- **Reading a label as a tax opinion.** The screen records what happened; the accountant decides treatment.
- **Sensitive data.** Bank account numbers and Drive references never appear in the report, the export or logs; accounts are shown by name only.

## 10. Records to update during the build

`docs/project-context/04-decision-log.md` (new D-069, linked from D-028 and D-068) and `05-roadmap-and-next-slices.md`.
