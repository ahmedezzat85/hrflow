# Round 2: Finance side, in HRFlow

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- Built on HRFlow's Sales invoices page. The draft shows where it came from and what to complete.
- **New field:** an optional Stripe payment link. HRFlow invoices have no such field today.
- **Not drawn:** reissuing a voided invoice (BIL-5), the daily check (BIL-6), matching the payer to a customer (BIL-7) and the customer search in the invoice form (BIL-8). These are not approved and need screens first.

## Finance: the draft from Contracts (accountant, HRFlow’s Sales invoices page)

| Screen | Id | Stories |
|---|---|---|
| [Finance: sales invoices](screens/FinInvoices.webp) | `FinInvoices` | BIL-2 |
| [Finance: invoice sent](screens/FinSent.webp) | `FinSent` | BIL-2 |
| [Finance: invoice paid](screens/FinPaid.webp) | `FinPaid` | BIL-3 |
| [Finance: request refused](screens/FinRefused.webp) | `FinRefused` | BIL-2 |
| [Finance: review the draft](screens/FinDraft.webp) | `FinDraft` | BIL-2 |
| [Finance: refuse the request](screens/FinRefuse.webp) | `FinRefuse` | BIL-2 |
| [Finance: record receipt](screens/FinReceipt.webp) | `FinReceipt` | BIL-3 |
