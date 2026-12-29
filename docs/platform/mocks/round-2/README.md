# Round 2: Finance side, in HRFlow

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- Built on HRFlow's Sales invoices page. The draft shows where it came from and what to complete.
- **New field:** an optional Stripe payment link. HRFlow invoices have no such field today.
- **Drawn for the M6 plan and approved December 29, 2026:** [reissue (BIL-5), daily check (BIL-6), match the payer (BIL-7), customer search (BIL-8) and linking an imported invoice (BIL-3d)](m6-screens.md).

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
