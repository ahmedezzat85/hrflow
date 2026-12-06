# Income Report (Money Received from the US Company) — Plan

- **Status:** Proposed. Nothing is built. Needs the owner's answers in §3, and an accountant's confirmation of anything marked "accountant".
- **Origin:** Raised by the owner on 3 December 2026 while accepting D-068 (Analytics): money received from the US company is not revenue, so Analytics leaves it out. "We can cover that matter in another kind of reporting as income reports, which accounts for the taxes and legal matters in Egypt."
- **Risk level:** High (finance figures that may support tax filings). Follow the high-risk workflow in `AGENTS.md`.
- **Decision to record when accepted:** D-069 (next free number).

## 1. Goal

One report, for the owner and the accountant, that answers: **how much money did the Egyptian company receive from the US company, in which period, in what form, and with what paperwork behind it?** Each amount is shown in what was actually sent (USD) and what was actually received (EGP), with its nature and its supporting documents, and reconciles to the existing Local profit and loss.

HRFlow does not decide tax or legal treatment (D-028). The report gathers and labels the facts an accountant needs and makes gaps visible. It never calculates tax.

## 2. What the system holds today (verified in code)

| Fact | Where |
|---|---|
| Money between the two companies is an inter-book transfer between accounts of different books (`Local`, `Overseas`). It is one row with the USD sent, the EGP received (`from_amount`, `to_amount`), the rate (`fx_rate`), the bank exchange reference, the fee, the settlement status and a free note. A wrong one is voided, never edited (D-054). | `finance/models.py` `AccountTransferDB`, `books.py` |
| The Local view reads such a transfer as "Income from overseas entity" and counts it as Local revenue; Overseas reads it as "Transferred to local entity"; Consolidated eliminates it. | `cash_basis.classify_view`, D-028 |
| A local invoice to the US company uses a customer marked `is_intercompany`; its receipt is eliminated in Consolidated and shown as "Intercompany income" in Local. | `cash_basis._is_intercompany_receipt` |
| The transfer has **no field saying what the money is** (payment for services, funding, loan, profit, other). Only a free note. | model above |
| Transfers cannot be linked to an invoice, and **have no attached documents** (invoices, bills and subscriptions do). | `attachment_refs.py` |
| The overseas account is partly visible: its balance is known movements plus owner checkpoints (D-028). | D-028 |
| Analytics Egypt revenue excludes this money on purpose (D-068), so Analytics Egypt can be lower than the Local profit and loss. | D-068 |

Data readiness (measure on production first): number and size of inter-book transfers per year; transfers with no note; two numbering gaps in US transfer references (`240012`, `25010007`) still to be confirmed; no US customer revenue is recorded for 2025.

## 3. Questions for the owner (and the accountant)

None of these can be answered from the code. The first decides the whole design.

| # | Question | Why it matters | Proposed default |
|---|---|---|---|
| Q1 | What is each transfer from the US company legally: payment for services the Egyptian company performs for it, funding by the owners or shareholders, a loan, a profit distribution, reimbursement of costs, or a mix? | Each kind is treated differently for income tax, VAT and company law. This is an **accountant** question. | A fixed list of natures (§4.2), chosen per transfer, with "Not classified" as the starting value. |
| Q2 | Is there a written agreement between the two companies, and does the Egyptian company issue invoices to the US company for the services? | If yes, the invoice is the document behind the money, and the existing intercompany customer is the link. | Link a transfer to one or more intercompany invoices when they exist. |
| Q3 | Who reads this report: only you and the accountant, or is it handed to a tax authority or auditor? | Decides whether a signed, locked, numbered export is needed or a working report is enough. | Working report plus an Excel export, audited like the other exports. No lock. |
| Q4 | Which EGP value counts: what the bank actually credited (recommended), or the official rate of the day? | The code holds the actual EGP received. An official-rate column would need a rate table (open question Q-004). | Actual EGP received. Show the effective rate it implies. Nothing converted. |
| Q5 | Period: calendar year as everywhere else (D-042), or also tax periods that differ? | Decides the period choices. | Month, quarter, half, year (same chips as Analytics); January to December. |
| Q6 | Should VAT status or withholding be recorded per item? | Only if the accountant needs it in the report. | Not in version 1. Add as a note field only. |
| Q7 | Costs the US company pays for the Egyptian company (overseas salaries, tools) are not transfers. Should they appear here as a second section? | They are value received from the US company too. D-028 keeps them in payroll and spend. | Out of version 1. List as a later section once Q1 is answered. |
| Q8 | Which documents must each transfer have (bank advice, agreement, invoice, board decision)? | Decides the checklist and what counts as "complete". | Bank advice and one supporting document of any kind. |

## 4. Design

### 4.1 Placement

A new tab **Income** in the Analytics page, beside Revenue, Compare, Sales performance and Commissions. It reuses the page's period chips, the Egypt / US wording and the `.fv` styling. Access: `finance.report.read`. Excel export is audited with the existing export audit.

Alternative: a section in Reports & Export. Not recommended: that page is the crowded one the owner wanted to leave alone.

### 4.2 Nature of each transfer

New field on `finance_account_transfers`: `income_nature`, one of a short fixed list (proposal, to be confirmed by the accountant in Q1): `service_payment`, `owner_funding`, `loan`, `profit_distribution`, `cost_reimbursement`, `other`. Nullable; null reads "Not classified needs review". Only inter-book transfers into the Local book use it.

- Set when recording the transfer and from the report (bulk classify for history).
- Changing it is an edit of a label, not of money, and is written to the audit trail with the old and new value. Voided transfers are excluded.

### 4.3 Supporting documents

Transfers get document attachments through the same mechanism and storage rules as invoices and bills (`attachment_refs.py`, Drive owned by the service account, authorized on every read). Each transfer shows its documents and a checklist state: complete, partly complete, missing.

### 4.4 The report

For the chosen period, income received from the US company by transfer:

| Column | Source |
|---|---|
| Date, bank reference | transfer |
| USD sent, EGP received, effective rate (EGP ÷ USD), fee | transfer; never converted |
| Nature | §4.2 |
| Status | settled, in transit, awaiting match (only settled with both legs confirmed counts toward totals; the rest are listed apart) |
| Documents | §4.3 |
| Linked invoices | §4.5, when they exist |

Cards: total EGP received, total USD sent, number of transfers, **not classified** and **missing documents** counts. A "by nature" split. A monthly column chart. Totals are per currency; USD sent and EGP received are shown side by side, never merged.

**Reconciliation panel** (the point of the report): Local profit and loss revenue = Analytics Egypt revenue + intercompany income + income from the US company. Each term links to its own report; a difference is shown, not hidden. This closes the gap D-068 left open between Analytics Egypt and the Local profit and loss.

### 4.5 Intercompany invoices

If Q2 is yes: allow a transfer to be settled against one or more intercompany invoices (the existing settlement-linking pattern, FUX-406). The invoice-linked part reads "payment for services" automatically; the rest is classified by hand. If Q2 is no, skip this section.

### 4.6 What it does not do

No tax calculation, no VAT or income-tax return, no period lock or sign-off, no exchange-rate table, no change to the Revenue, Compare, Sales performance or Commissions tabs, and no change to the existing profit and loss reports (D-026, D-028).

## 5. Backend

| Change | Where |
|---|---|
| Migration: `income_nature` (nullable, check constraint on the list) on `finance_account_transfers` | `alembic`, `finance/models.py` |
| `GET /api/finance/reports/income-from-overseas?date_from=&date_to=` returns rows, totals per currency, counts by nature and document state, and the reconciliation terms | `reports_service.py`, `routers/reports.py`, `schemas.py` |
| `PATCH` of nature, audited, blocked on voided transfers | `transfers_service.py`, `routers/transfers.py` |
| Transfer document attach, list, download, with the same authorization as other finance documents | `attachment_refs.py`, `transfers_service.py` |
| `GET .../income-from-overseas.xlsx` with formula-injection defence and an export audit entry | `excel_exporter.py` |
| Optional (Q2): link transfer to intercompany invoices | `settlement_service.py` |

New permissions: none for reading (`finance.report.read`). Classifying and attaching use `finance.account.write` (same as transfers today); confirm in the RBAC inventory.

## 6. Frontend

New script `fe/public/js/finance-analytics-income.js` and a pane in `finance-analytics-page.html`; styles under `.fv` in `finance-v2.css`; no colour literals; mock data in `FinanceMockState` with settled, in-transit, unclassified and undocumented transfers. Nature picker on the transfer dialog and a bulk "Classify" action in the report.

## 7. Phases

Each phase is one pull request with tests.

| Phase | Delivers | Done when |
|---|---|---|
| 1 | Read-only Income tab from existing data: transfers, EGP received, rate, status, reconciliation panel, "Not classified" shown for all | Totals equal the Local P&L "Income from overseas entity" line for the same period, to the cent; voided and in-transit transfers handled; USD and EGP never merged |
| 2 | Nature field, classify from the report and the transfer dialog, audit | Every change audited; voided blocked; counts by nature add up |
| 3 | Transfer documents and checklist | Authorized access only; no Drive IDs or paths reach the browser |
| 4 | Excel export for the accountant, audited | Export equals the screen; formula-injection test |
| 5 (only if Q2 is yes) | Link to intercompany invoices | Linked amounts never exceed the transfer or the invoice |

Phase 1 can start as soon as Q3 to Q5 are answered; it needs no schema change and shows the owner what the history looks like. Phases 2 to 4 need Q1 and Q8.

## 8. Tests

- Backend: the report ties to `cash_basis.classify_view` Local "Income from overseas entity" for any period; voided, in-transit and one-legged transfers; partial overseas account; reconciliation terms add up; RBAC for each endpoint; nature audit; export audit and formula injection.
- UI (`fe/tests/ui/finance-analytics-page-income.spec.js`): mock mode, light and dark, no console errors; unclassified and missing-document counts; classify flow.
- Checks: `npm run build`, `npm run lint:finance-tokens`, `npm run lint:token-drift`, style baseline, route-guard inventory.

## 9. Risks

- **Reading a label as a tax opinion.** The screen says it records and labels what happened; the accountant decides treatment.
- **Misclassifying history.** Existing transfers start as "Not classified" and are never guessed.
- **Totals that do not tie.** The reconciliation panel is the guard; Phase 1 does not ship if it differs from the P&L line.
- **Sensitive data.** Bank account numbers and Drive references never appear in the report, the export or logs; accounts are shown by name only.

## 10. Records to update during the build

`docs/project-context/04-decision-log.md` (new D-069, link from D-028 and D-068), `05-roadmap-and-next-slices.md`, and `06-open-questions.md` if Q4 is deferred (it overlaps Q-004).
