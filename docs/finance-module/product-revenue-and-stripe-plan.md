# Revenue by Product, Stripe Account and Payment Imports: Plan

- **Status:** Draft for the owner's approval. No code is written.
- **Date:** December 30, 2026.
- **Checked against:** `origin/main` (M6 billing merged). `production` is at v1.4.19 and does not have the M6 Stripe fee yet.
- **Risk level:** High (money, imports, migration). Follow the High-Risk steps in `AGENTS.md`.
- **Decision to record when accepted:** next free number (D-094 at the time of writing). It replaces the "no Stripe account" part of D-029.

## 1. Goal

Every payment from a customer is in HRFlow once, with a product, however it was paid. Revenue by product is then complete, and Stripe payouts can be checked later without waiting for US bank statements.

## 2. Owner decisions (December 30, 2026)

| Topic | Decision |
|---|---|
| Unit of revenue | The individual customer payment, for VPAX and Chiropax alike |
| Stripe | Its own account in HRFlow |
| Payouts | Transfers from the Stripe account to the US account, entered when known |
| Commission on subscription payments | In scope (S5): rate per salesperson per product, on every renewal, on the full amount before the Stripe fee |
| Commission on invoices | Unchanged: the customer's salesperson and rate |
| Stripe company and currency | US, USD only |
| Start date | January 1, 2025; the owner sets the opening balance |
| Plans and subscriptions | Managed in Chiropax. HRFlow keeps the plan name as text only; a sync between the services is later |
| VPAX PR | A purchase order from a distributor or customer; an invoice is made for it |
| Bank statement matching | Later |

## 3. How each sale is recorded

| Case | Record |
|---|---|
| Stripe payment with no HRFlow invoice (a subscription charge, or a one-off payment) | Revenue receipt into Stripe (full amount) with product, customer and period, plus the fee as a bank fee out of Stripe |
| Payment of an HRFlow invoice through Stripe | Receipt on the invoice into Stripe, "Paid by: Stripe link" with the fee (M6, BIL-3c) |
| VPAX paid by cheque or transfer (purchase order, then invoice) | HRFlow invoice, receipt into the real bank account |
| VoyanceX and Support | HRFlow invoices, including drafts made from Contracts (M6 sets the product) |
| Stripe payout | Transfer: Stripe to US account. Never revenue |

A subscription charge is one receipt per charge. HRFlow records the money, not the subscription: it does not know the plan, the renewal date or a cancellation.

## 4. What exists and what is missing

| Need | Today | Gap |
|---|---|---|
| Product list, product on invoice lines and receipts, revenue by product | Built | Products must be created |
| Stripe fee on an invoice receipt | On `main` only | Release it |
| Stripe account, revenue receipts, fee as money out, transfers | Built | A receipt's fee is a separate row with no link, so reversing the receipt leaves the fee |
| Product on an issued or imported invoice | Locked | S1 |
| Product on a money-in row that came from a bank or cashbook import | No way | S1 |
| Invoice import | One line, Draft, no product, no payment | S2 |
| Stripe file import | None | S3 |

## 5. Stories

### S0 Set up (no code, after the next release)

1. Products: VPAX, Chiropax, VoyanceX, Support.
2. Account "Stripe": type Bank (a cash account refuses "Paid by"), currency USD, book Overseas, account number "STRIPE", opening date January 1, 2025, opening balance set by the owner.
3. Rename the revenue source "Stripe payout" to "Stripe".
4. Before entering 2025 payments, check that no 2025 Stripe payout is already recorded as revenue.

### S1 Set the product on what is already recorded (M)

- Change only the product on lines of an issued or paid invoice. Amounts and everything else stay locked (D-022).
- Set product and source on an existing money-in row that has no invoice.
- Bulk by customer, with a preview. Audited. Permission `finance.invoice.write` for invoices, `finance.account.write` for rows.
- Not on invoices made from Contracts: their product comes from the request.

### S2 Invoice import with product and payment (M)

- New optional columns: `product`, `paid_date`, `paid_into_account`, `payment_reference`. Filled together, like paid bills (D-052).
- A row with payment is created, sent and paid through the settlement service, so status and closed months behave as for a typed invoice.
- If a matching money-in row already exists (same account, amount, close date), the preview offers to link it. No second ledger row is written.
- Customers must exist.
- The purchase order number goes in the existing `notes` column.
- As built: the account column is `paid_into_account`; `withheld_amount` records tax the customer kept; `ledger_match` takes the money row to link, or `new` when it is another payment. A row whose money is already recorded is not imported without it.
- A paid row accrues the salesperson's commission like any receipt; the dry run says so.

### S3 Stripe file import (L)

- Upload a CSV of Stripe payments. Preview, then confirm. No live Stripe connection.
- Columns:

| Column | Needed | Use |
|---|---|---|
| Payment date | Yes | Date of the revenue |
| Customer name | Yes | Linked when it matches an HRFlow customer exactly; otherwise kept as text on the receipt. No customer is created |
| Plan name | No (blank for a one-off payment) | Kept as text in the receipt description. No plan list in HRFlow |
| Amount | Yes | Full amount, in USD |
| Fee | No | Bank fee out of Stripe |
| Stripe id | Proposed yes | Stops double import; the key for a later sync |
| Salesperson | No | Exact name of an HRFlow salesperson. Remembered for the subscriber, so later files may leave it blank |

- The product is chosen once for the file and can be changed per row.
- Without a Stripe id, a row with the same date, customer and amount is flagged as a possible duplicate.
- The customer report groups only linked customers; text names show on the receipt.
- The same file can also carry refunds and payouts, marked by a `type` column (blank means payment).

| Stripe row | HRFlow |
|---|---|
| Charge or payment for an open HRFlow invoice (matched by number, or chosen in the preview) | Invoice receipt into Stripe, Stripe link, fee |
| Other charge or payment | Revenue receipt into Stripe, plus linked fee |
| Stripe fee not tied to a charge | Bank fee out of Stripe |
| Refund or dispute | Reverses the receipt and its fee. A part refund reduces revenue by that part |
| Payout | Transfer Stripe to the chosen account |
| Anything else | Listed as not imported, with the reason |

- A row with no product is not imported.
- One new table for the imported ids and their ledger rows, including the fee link (one migration).
- Part refunds need care: today a receipt can be reversed only once and in full (migration 0083), and an invoice reversal equals the receipt.

### S4 Checks (S)

- Stripe account page: HRFlow balance beside the balance Stripe reports, entered or read from the file.
- Revenue with no product, shown with a link to fix it (S1).

### S5 Commission on subscription payments (L)

- A rate per salesperson and product, set by the owner.
- Every revenue receipt with a salesperson and no invoice, imported or typed, earns commission on the full amount, on its payment date. The rate is copied to the commission row.
- Rows go into the existing monthly or quarterly settlement, next to invoice commissions.
- The salesperson is remembered for the subscriber. A change applies to later payments only.
- A missing rate never blocks revenue: the payment is listed as waiting for a rate.
- A refund or reversal cancels unpaid commission, in proportion for a part refund. If already paid, it is deducted from the next settlement.
- A commission start date: payments before it earn none, so 2025 imports do not repeat commission paid outside HRFlow.
- One migration: a commission row may belong to a receipt instead of an invoice; rates; subscriber to salesperson.
- Invoice payments keep today's rule, so no payment earns twice.

### Later, not in this plan

- Match US bank statements to payout transfers.
- Any change to commission on invoices.
- Subscribers, renewals and churn from the VPAX and Chiropax services.
- A live Stripe connection, or billing requests sent by VPAX and Chiropax through the M6 link.

## 6. Order

S0, then S1, S2 and S3 as separate pull requests; S3 can follow S2 or run beside it. S4 and S5 follow S3. S3 already reads and stores the salesperson, so files are not imported twice.

## 7. Tests

- Revenue by product equals the sum of receipts; payouts and transfers never count.
- Stripe account balance = charges − fees − refunds − payouts.
- Importing a file twice, or two overlapping files, adds nothing.
- Reversing a receipt also reverses its fee.
- Linking an existing money-in row does not change any account balance.
- Subscription commission: once per payment, taken back on refund, none before the start date, settled by month and quarter.
- Permissions, closed months, both currencies, mock mode, light and dark.

## 8. Open questions

| # | Question | Proposed |
|---|---|---|
| 1 | A sample Stripe export (masked) before S3 | Needed to map its columns; the plan name may need a different export from the fees |
| 2 | The commission start date | Set before the first import with a salesperson |

## 9. S3 as built

- Import kind "Stripe payments", columns as in S3 plus `type`, `product`, `invoice_number`, `payout_account`; up to 500 rows per file. The product and the payout account can be chosen once for the file.
- Rows are recorded in the order payments, fees, refunds, payouts, whatever the file's order.
- Without a Stripe id, a row that matches money already recorded is left out; give it its id to import it.
- The column names are the plan's. They are adjusted when a sample Stripe export is available.

## 10. S4 as built

- The Stripe account takes balance checkpoints (enter the balance Stripe shows; the difference from HRFlow is shown, never posted), whatever its visibility. Reading the balance from a file waits for a sample export.
- The revenue report lists each amount with no product, with "Set product".

## 11. S5 as built

- Start date and rates: Finance > Settings > Salespeople. Without a start date nothing is earned.
- A receipt takes the salesperson given, else the one remembered for the subscriber, else the customer's.
- A refund replaces unpaid commission with the smaller amount; paid commission gets a negative row dated on the refund.
- Payments without a product or a rate wait and are listed on the same page.
- Deleting a payment's ledger row does not cancel its commission; reverse the receipt instead.
