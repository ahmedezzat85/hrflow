# Invoice template and partner-billed purchase orders (story 2, for discussion)

Story 1 (files attached to sales invoices) is built. This note keeps what was discussed with the owner for story 2.
Nothing below is approved for building; discuss first. In 2026 invoices are written outside the app and attached.

## Direction discussed
- One invoice layout filled from the line items, with an optional reference block (PO number and date, plan,
  effective dates, end user) and payment instructions of the expected receiving account. No template per product
  or customer.
- The app generates the PDF (a draft preview, then a saved copy on issue). An attached outside PDF can replace it.
- Optional PO number on any invoice, with the PO file attached. No separate PO module.
- A partner-billed sale: the partner invoices the client and pays later. The number is the PO number (the app does
  not make one up), it counts as revenue and receivable when recorded, and the due date is an estimate of at most
  30 days.
- One sale can mix the partner's hardware with our cloud subscription.

## Open questions
- On a mixed partner sale, what money reaches the company and which lines earn commission?
- Salesperson and rate per invoice, pre-filled from the customer? (Today: the customer's, on the whole subtotal.)
- Does any invoice need Arabic text?
