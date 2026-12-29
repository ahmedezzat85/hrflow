# M6 story plans: billing through Finance

**Status:** Written December 29, 2026. The owner answered the questions in section 1 the same day (D-091). The [new screens](mocks/round-2/m6-screens.md) wait for approval. No M6 code is written. Coding starts after the owner accepts the M5 demo and gives the go-ahead.
**Read first:** [architecture-plan.md](architecture-plan.md) (sections 2 and 4, "Clients, products and payers"), [implementation-plan.md](implementation-plan.md) (M6), [round 2 screens](mocks/round-2/README.md), [M5 story plans](m5-story-plans.md).

This page splits the M6 stories into small ones, one pull request each. The working rules are in `AGENTS.md`, "Delivery rules for milestones". The approved rules are not repeated here.

**Instalments are not built** (owner, December 29, 2026). BIL-4 is removed. A contract is asked for, invoiced and paid once. A site or product added during the year is still its own request and invoice.

## What the code has today

Checked on `main`, December 29, 2026. Check again before building.

| Area | Today | So M6 must |
|---|---|---|
| HRFlow invoices | Draft, sent, partially paid, paid, void. The number is required, unique and typed. Only a void and a new invoice correct an issued one | Give drafts from Contracts a `DRAFT-` number, mark their source, add the payment link and the reissue |
| Receipts | Amount, account, payment type, withheld tax. No fee, no "Stripe link" | Record how it was paid and the Stripe fee |
| Customer duplicate check | Keeps only `a-z` and digits, so two Arabic names never match | Compare Arabic names too (BIL-7) |
| Message link | Outbox and inbox on both sides. HRFlow accepts only the test message. It already watches saves of products, staff and holidays | Add the billing messages, and watch invoice saves the same way |
| Support, cover | `start_cover` already takes "payment" and the day the money came | Call it when an invoice is paid in full |
| Support, import | Keeps the HRFlow invoice number of a row, marked "not matched" | Link it after the accountant confirms |
| Support, clients and permissions | A client has a tax number and an address. `contracts.billing.request` exists | Send them as the payer's details; use the permission |

## 1. Decisions of the owner

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | How is a contract paid? | One invoice and one payment. No instalments | All; BIL-4 removed |
| 2 | An imported contract names an invoice that is already in HRFlow: how is it linked? | The accountant confirms each link | BIL-3d |
| 3 | A test copy with real data before M6? | Yes, for the owner only. An exception to the made-up-data rule | TEST-1 |

**Defaults,** taken from the approved screens and plan. Say if one is wrong.

- An officer presses **"Ask for invoice"** on an agreed contract, as on the approved Billing requests screen. Agreeing a contract sends nothing by itself.
- One request per contract, with one line per product and site. Lines added later get their own request.
- On a draft from Contracts, Finance sets the number, dates, VAT, withholding and payment link. **Customer, currency and lines are locked;** to change them, Finance refuses the request.
- After a refusal, "Send again" makes a new request linked to the refused one.
- While a request is out, the deal cannot go back to "proposed". Finance refuses the request first.
- A contract cancelled while a request is out tells Finance. The draft is flagged; the accountant refuses or voids it. Nothing is voided by itself.
- "Asked for" is before tax. "Open" is what Finance still waits for, with tax.
- Cover starts when the invoice is paid in full, from the day the money came. Withheld tax counts as paid. A part payment is shown and starts nothing.
- A reversed payment or a voided invoice never stops cover.
- A difference in the daily check leaves the list only when the two systems agree. It cannot be dismissed.

## 2. The small stories

| Story | Size | Depends on | Screens |
|---|---|---|---|
| BIL-1a Base for M6 | M | M5 accepted | No |
| BIL-1b Ask for an invoice (Contracts) | M | 1a | Approved |
| BIL-1c Receive it and make the draft (HRFlow) | M | 1a | No |
| BIL-7 Match the payer | M | 1c | **Waiting** |
| BIL-2a Finance completes or refuses the draft | M | 1c | Approved |
| BIL-2b See why, send again, cancelled contract | S | 1b | Approved |
| BIL-3a Invoice state reaches Contracts | M | 1c | No |
| BIL-3b Payment on the Contracts screens | M | 1b, 3a | Approved |
| BIL-3c Stripe link and fee on a receipt | S | 1a | Approved |
| BIL-3d Link imported invoices | S | 3a | **Waiting** |
| BIL-5 Reissue a voided invoice | S | 3a | **Waiting** |
| BIL-6 Daily check | M | 3a | **Waiting** |
| BIL-8 Choose a customer quickly | S | Nothing | **Waiting**, see the story |
| TEST-1 Test copy with real data | M | Nothing | No |

**Order:** BIL-1a goes first and alone. After it is merged, BIL-1b, BIL-1c and BIL-3c can run at the same time. BIL-8 and TEST-1 can run at any time. The longest chain is four (1a, 1c, 3a, then 3b, 3d, 5 or 6).

**Two builders:**

| Builder | Stories, in order |
|---|---|
| A: HRFlow | BIL-1c, BIL-7, BIL-2a, BIL-3a, BIL-5, BIL-6 |
| B: Contracts | BIL-1b, BIL-2b, BIL-3c, BIL-3b, BIL-3d |

BIL-3a and BIL-3c change Finance. Each gets a review by a session that did not write it.

**Checkpoints for the owner** (rules in [implementation-plan.md](implementation-plan.md), section 2a):

| Checkpoint | Ready when these are on `main` |
|---|---|
| 6.1 A draft in Finance | BIL-1a, 1b, 1c, 7, 2a, 2b |
| M6 demo (section 8) | All stories |

TEST-1 should be ready for checkpoint 6.1, so that payer matching can be tried on real customers. It does not block the checkpoint.

## 3. Rules for every story

- **High-Risk:** every story that touches money, permissions or messages follows the High-Risk steps in `AGENTS.md`.
- **Hidden in production:** with `PLATFORM_LINK_ENABLED` off, HRFlow shows nothing of Contracts and sends nothing. The payment link, the Stripe fee, the Arabic duplicate check and the customer search are ordinary HRFlow improvements and are visible.
- **Only BIL-1a adds migrations,** one in each service. A story that needs a missing column says so before adding one.
- **Money** is an exact decimal with its currency, and a string in messages. Currencies are never added together or converted.
- **Messages:** every new message has a contract file, an example with made-up data and a test on both sides. A repeat or an older version changes nothing.
- **Nothing is deleted.** Refused, cancelled and replaced records stay, with who and why.
- **Privacy:** messages carry the payer's billing details and nothing else about people, except the name of who asked, refused or recorded. Logs carry no names, tax numbers or addresses.
- **Permissions,** all of which exist:

| Action | Permission |
|---|---|
| See billing requests, invoice state and payments in Contracts | `contracts.agreement.read` |
| Ask for an invoice, send again, ask to link | `contracts.billing.request` |
| Note a reversed payment | `contracts.cover.release` |
| Complete, refuse, confirm a link, reissue, act on the daily check | `finance.invoice.write` |
| See the daily check | `finance.invoice.read` |
| Match a payer, or correct a match | `finance.customer.write` |

## 4. Stories

### BIL-1a Base for M6 (M)

- **Delivers:** the tables and message contracts, so that both builders can start from `main`. No screen, and nothing is sent.
- **Support migration,** in the `contracts` schema:

| Table | Holds |
|---|---|
| `billing_request` | Agreement, kind (contract, added lines, existing invoice), billed to, currency, existing invoice number, note, the request it replaces, state, refusal or withdrawal (who, when, why), asked by, version |
| `billing_request_line` | Request, agreement line, product, site, description, period, amount. A live agreement line is in one open request at most |
| `invoice_ref` | Request, the copy of Finance's state (number, status, amounts, dates, payments, replaced numbers), version |
| `payment_alert` | Request, the reversed payment, noted by, when, reason |

- **HRFlow migration:**

| Table or column | Holds |
|---|---|
| `finance_billing_requests` | Source and request id (unique together), the request as received, state, invoice, earlier invoices, version |
| `finance_payer_matches` | Source and payer id (unique together), customer, who and when |
| `finance_billing_differences` | Daily check: kind, request, what each side holds, first and last seen, resolved |
| Invoice and receipt columns | Payment link; paid by; the fee's ledger row |

- **Messages:**

| Message | From | Carries |
|---|---|---|
| `billing.requested` | Support | Kind; agreement number; client name; payer (id, ids of merged duplicates, name, Arabic name, legal name, tax number, address); currency; lines; asked by; note; replaced request; existing invoice number |
| `billing.cancelled` | Support | Request id and reason |
| `billing.state` | HRFlow | The whole current state: waiting for the payer or the link, drafted, refused or withdrawn; refusal; invoice number, status, dates, total, paid, withheld, open; payments with who recorded them; earlier numbers |

- **Tests:** both migrations on throwaway PostgreSQL, HRFlow's also on SQLite; uniqueness rules; audit rule for every new Support column; each example passes its contract, and a wrong one is refused; HRFlow starts and behaves as before with the link off.

### BIL-1b Ask for an invoice (M)

- **Delivers:** "Ask for invoice" on an agreed or active contract, and the Billing requests page.
- **Rules:**
  - The request and its message are saved in one transaction. It works while HRFlow is down.
  - It takes the lines that have no open request. The first is the contract's; a later one holds only added lines.
  - Imported contracts that were settled outside HRFlow are never offered.
  - A contract with a request out cannot go back to "proposed" (the change from CON-1b's rule is made here).
  - Page: client, billed to, asked for, invoice, payment, open. Until BIL-3b, invoice says "None" with "Waiting for Finance since ..." and payment columns are not shown.
- **Tests:** a double press makes one request; two people at once; a proposed, lost and cancelled contract; a total-priced contract's lines add up; lines added later; no permission through the API; HRFlow down and then up.

### BIL-1c Receive it and make the draft (M)

- **Delivers:** HRFlow handles `billing.requested` and makes the draft invoice. No screen.
- **Rules:**
  - The request is stored for good, unique by source and request id. **A repeat changes nothing and answers the same,** also after its invoice was voided. The 24-hour idempotency registry is not used.
  - Payer matched: a draft appears. Not matched: the request waits, and there is no invoice.
  - Draft: number `DRAFT-<n>`; issue date today; due date from the customer's payment terms; request's currency; the usual VAT default and the customer's withholding; one line per request line with its amount and catalogue product ("invoice its support as"). A description names product, client, site and period.
  - A draft counts nowhere that today's drafts do not count: no revenue, no VAT owed, no money expected.
  - Request and invoice are made in one transaction, through the same invoice service as the screen. Then `billing.state` is sent.
- **Differs from the accepted screen:** it shows two products on one line; there is one line per product and site.
- **Tests:** the same message twice; two workers at once; a crash between request and invoice leaves neither; a repeat after a void; an unknown or archived product (the line keeps its description); `DRAFT-` numbers never collide, also with one typed by hand; USD and EGP.

### BIL-7 Match the payer (M)

- **Delivers:** the list of waiting payers in Sales invoices, the matching window, and the Arabic fix in the duplicate check.
- **Rules:**
  - Likely customers are found by tax number, then name and legal name. Arabic forms (أ إ آ and ا, ة and ه, ى and ي, marks) count as the same.
  - The accountant chooses one, or creates a customer filled from the details sent. Creating checks for duplicates as the Customers page does.
  - HRFlow remembers the payer. All its waiting requests get their drafts. Later requests need nothing.
  - Several payers may be one customer. A wrong match can be changed for later requests; invoices already made do not change.
  - If the payer is the result of a moved duplicate (CON-12), the duplicate's match is suggested.
- **Tests:** identical Arabic names match; near spellings; two customers with one tax number are both shown; two accountants match at once; a change of match leaves old invoices; without customer permission the window is read-only and the API refuses.

### BIL-2a Finance completes or refuses the draft (M)

- **Delivers:** the "From Contracts" mark, the review window and "Refuse".
- **Rules:**
  - The list shows the source and contract number. The review window shows who asked and when.
  - **A `DRAFT-` number cannot be issued,** by screen, API or importer.
  - Customer, currency and lines are locked on the server.
  - The payment link is optional, must be an `https` address, and is shown on the invoice. HRFlow does not send email, so "sent with the invoice" on the accepted screen means it is on the document the accountant sends.
  - Refusing needs a reason. It voids the draft and sends it back. Voided drafts from a refusal are not counted on the Draft tab.
  - A request whose contract was cancelled is flagged; refusing it is one click with that reason filled in.
- **Differs from the accepted screens:** billing details are completed in BIL-7, before a draft exists, so the review window does not ask for them.
- **Tests:** issue with and without a real number; each locked field through the API; refuse an issued invoice (not allowed); a link with another scheme; refuse and issue at once; each permission.

### BIL-2b See why, send again, cancelled contract (S)

- **Delivers:** "Refused by Finance" and "Send again" in Contracts, and `billing.cancelled`.
- **Rules:** the window shows who refused, when and why. "Billed to" can be changed, with a note to Finance. Sending makes a new request linked to the refused one. Both stay in the contract's history. Ending a whole contract (CON-5b) sends `billing.cancelled` for its open requests.
- **Tests:** refused twice; billed to another client (a new payer to match); a second press; cancel while the request is still waiting, drafted and issued; ending one line of an invoiced contract sends nothing.

### BIL-3a Invoice state reaches Contracts (M)

- **Delivers:** HRFlow tells Contracts about every change, Contracts keeps a copy, and payment starts cover.
- **Rules:**
  - HRFlow watches saves of invoices and receipts, so that every path is covered: issue, void, receipt, reversal, import and statement matching. No screen has to remember it.
  - The message holds the whole state with a version. A late or repeated one changes nothing.
  - **Paid in full:** the contract's waiting cover starts through `start_cover`, from the day of the last receipt. Cover already released early does not move. An added-lines request starts only its own lines.
  - Cover that has already ended when the money comes stays ended, and the contract shows why.
  - **Reversed:** cover continues and an alert is opened for a manager.
- **Tests:** architecture tests 1, 2, 3 and 6; paid before and after the start date; paid in two receipts; withholding; released then paid; reversed and paid again; voided after being refused; a message while the deal was moved to another client (CON-12).

### BIL-3b Payment on the Contracts screens (M)

- **Delivers:** invoice and payment on the contract list, contract page, quick view and Billing requests; payments on the contract page; the dashboard lines; the distributor's unpaid amount (CLI-5).
- **Rules:**
  - Two facts, as approved: invoice (none, draft, sent, void) and payment (unpaid, part paid, paid), with the reversal shown.
  - Dashboard: "Agreed, no invoice asked", "Refused by Finance", "Payment reversed" (managers, until noted with a reason or paid again), and "Unpaid on sent invoices" per currency.
  - No link to Finance for a person who may not open it. No zeros where nothing is known.
- **Tests:** every state; two currencies never added; numbers equal the lists they open; a reader without billing permission sees and cannot press; keyboard, light and dark, phone width.

### BIL-3c Stripe link and fee on a receipt (S)

- **Delivers:** "Paid by: bank transfer or Stripe link" and a Stripe fee on "Record receipt".
- **Rules:** the invoice is settled by the full amount. The fee is a separate bank-fee money-out on the same account, in the same transaction, so the account holds what arrived and the client does not look short. Reversing the receipt reverses the fee. Closed periods are respected for both. The other ways to pay stay.
- **Tests:** balance after receipt, fee and reversal; a fee larger than the amount; a fee with bank transfer is refused; closed period; the fee appears once in reports and the accountant sheet as a bank fee.

### BIL-3d Link imported invoices (S)

- **Delivers:** contracts imported with "invoice is in HRFlow" get their invoice, after the accountant confirms.
- **Rules:**
  - Billing requests lists them; "Ask Finance to link" sends one or all.
  - Finance sees the number, its customer, total and status beside the contract's client and payer, and confirms or refuses with a reason. A different payer or currency is shown as a warning. An unknown number can only be refused.
  - Confirming changes nothing on the invoice. It also saves the payer match, if there is none.
  - One invoice may cover several contracts. A paid one starts their cover from the day it was paid.
- **Tests:** unknown number; void invoice; already linked; two contracts on one invoice; wrong currency; confirm twice.

### BIL-5 Reissue a voided invoice (S)

- **Delivers:** "Reissue" on a voided invoice that came from Contracts.
- **Rules:** it makes a new draft with the same lines and customer, linked to the same request. One request has one invoice that is not void. Contracts shows the new one and keeps the old number in the history. Not for a refused or withdrawn request.
- **Tests:** reissue twice; two accountants at once; void again and reissue; a repeated `billing.requested` after it still returns the current invoice; an ordinary invoice has no such button.

### BIL-6 Daily check (M)

- **Delivers:** the comparison, its list in Finance, and "send everything" for billing.
- **Rules:**
  - HRFlow's worker reads the requests from Support once a day, and on "Check now".
  - Differences: Contracts asked and Finance has nothing; Finance has a request Contracts does not know; number, status or amount differ; paid in Finance and cover not started; a billing message is parked.
  - "Send again" repeats the missing message. Both sides apply it by the usual rules, so it is safe.
  - A difference stays, with the day it was first seen, until a check finds the two agree.
  - If Support cannot be reached, the page says when the last good check was, and nothing is marked resolved.
- **Tests:** one test creates each kind and finds it; resend resolves it; Support down; a change while the check runs is not a difference the next time; architecture test 12.

### BIL-8 Choose a customer quickly (S)

- **Delivers:** search by name, legal name or tax number in the invoice form's Customer field, recently invoiced first, keyboard only.
- **Note:** its own session is working on it and asked the owner whether it is worth building now. **If the owner defers it, M6 is complete without it.**
- **Tests:** Arabic spellings; tax number; keyboard; an inactive customer is not offered; an old draft whose customer is inactive still shows it.

### TEST-1 Test copy with real data (M)

- **Delivers:** `deploy/local/test-env.ps1 start -Data Production`: a test copy of HRFlow, Contracts and Support Desk on a clone of production HRFlow.
- **The exception (D-091):** this copy holds real data on the development PC. Only the owner runs it and uses it. It adds to the existing exception for `prod-copy.ps1`.
- **Rules:**
  - Production is only read, once, for a dump.
  - Copied sign-ins are ended before the copy starts. It has its own project name, folder, ports and secrets.
  - The Support database starts empty.
  - The test sign-in page asks for a password.
  - No container of the copy can reach the internet. The accountant sheet translation therefore does not run there.
  - Documents are not copied unless the owner asks.
  - One command deletes the copy and its data.
  - Its output never goes to the laptop, the cloud, a pull request or an AI session. **Agents build and test it with a made-up dump** and never run it on production.
- **Tests:** on a made-up dump: sign-ins ended, no outside connection, delete leaves nothing; without `-Data` the script behaves as today.

## 5. Screens

- **Approved:** [round 2](mocks/round-2/README.md) (draft, refuse, receipt, paid) and the Billing screens of [round 1](mocks/round-1/README.md).
- **Drawn for this plan, waiting for approval:** [match the payer, link an imported invoice, reissue, daily check, choose a customer](mocks/round-2/m6-screens.md). BIL-7, 3d, 5, 6 and 8 wait for it.
- **No new drawing:** the flag on a draft whose contract was cancelled is a warning line in the approved review window.

## 6. Do the stories cover what was approved?

| Approved line | Story |
|---|---|
| BIL-1: one draft, even after a crash, a repeat or a void; lines, currency, period, products; unmatched payer waits | BIL-1a, 1b, 1c |
| BIL-2: source and contract number; no `DRAFT-` sent; refuse and send again; optional Stripe link | BIL-2a, 2b |
| BIL-3: sent, part paid, paid, reversed, voided within a minute; full payment starts cover; reversal alerts; Stripe fee | BIL-3a, 3b, 3c |
| BIL-4: instalments | **Removed** (D-091) |
| BIL-5: only Finance, linked to the same request | BIL-5 |
| BIL-6: differences stay until resolved; each kind tested | BIL-6 |
| BIL-7: match once; Arabic; several payers to one customer | BIL-7 |
| BIL-8: search the customer | BIL-8 |
| M5's "Invoice is in HRFlow" rows | BIL-3d |
| Contracts dashboard: not invoiced, refused, unpaid | BIL-3b |

## 7. Not in M6

- **Instalments** (BIL-4). Cover before payment is still possible with early release (CON-5a).
- **On-demand work** and its invoices: M10.
- **Automatic payment status from Stripe,** email from the platform, credit notes.
- **Real contracts:** loaded only at go-live, after M10.
- **The Contracts count on HRFlow's home page.** The M5 plan says it needs its own story before M6, and none is planned here. The owner decides whether to add it.

## 8. Demo at the end of M6

On the test stack, with made-up clients:

1. A contract is agreed and the officer asks for its invoice. The distributor is new to Finance, so it waits.
2. The accountant matches the payer once, and the draft appears.
3. The accountant refuses it. The officer changes who is billed and sends it again.
4. The accountant sets the number, adds a Stripe link and issues it. Contracts shows "sent".
5. It is paid through Stripe with a fee. Contracts shows "paid", cover starts, and the account holds the net amount.
6. A product is added mid-year and gets its own invoice, without matching again.
7. A payment is reversed: a manager sees it and the client stays covered.
8. An invoice is voided and reissued. Contracts shows the new number.
9. HRFlow is stopped, an invoice is asked for, and it arrives when HRFlow is back.
10. The daily check finds a difference made on purpose, and it clears after "Send again".
11. An imported contract is linked to its old invoice.
12. The main paths of M3 and M5 are repeated.
