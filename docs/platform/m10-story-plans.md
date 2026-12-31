# M10 story plans: deadlines and paid work

**Status:** Written December 31, 2026. **Approved by the owner on December 31, 2026,** with the screens in section 6 and the proposals in section 2 (D-095). Coding starts only on the owner's go-ahead, and after M9 is accepted. Progress is in [implementation-status.md](implementation-status.md).
**Read first:** [architecture-plan.md](architecture-plan.md) (section 4, "When a ticket is opened", "The life of a ticket", "SLA clocks"), [implementation-plan.md](implementation-plan.md) (M10), [m9-story-plans.md](m9-story-plans.md), [round 4 screens](mocks/round-4/README.md) (approved December 27, 2026).

M10 is **5 pull requests**, one for each thing you can try, about **10,500 changed lines** in all. The seven stories of the implementation plan are kept as acceptance points and joined as below (owner, December 31, 2026: few, large, balanced stories).

## 1. What M10 does

Each ticket gets deadlines that are measured fairly. Sessions and time are recorded, and an upgrade updates the site's version. Work that no contract covers is priced, accepted, invoiced, paid and only then started, with the exceptions a manager controls. Critical faults get a report, and one fault at many clients is one "shared fault".

## 2. Decisions

### Answered by the owner, December 31, 2026 (D-095)

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | Where does the price of one paid hour come from? | **A saved rate per currency** in Settings. It fills in and can be changed on the ticket | M10-4 |
| 2 | Critical fault with no cover: must the client accept the price first? | **No.** After the work the engineer sets the price, sends the message, and Finance is asked at once. A manager can waive | M10-5 |
| 3 | When work starts before payment, when is Finance asked? | **When the work is done** (on Resolve), for the accepted price. Unused hours are not taken off | M10-5 |
| 4 | Do critical deadlines count support hours only? | **No. Critical counts around the clock,** including weekends and holidays | M10-1 |

**What answer 4 means in practice:** notices show only inside the app (no email or phone alert). A critical ticket logged at night is seen only if someone has Support Desk open, so someone has to be on duty.

**How answer 3 applies to a release.** A client who pays first is invoiced on acceptance. If a manager releases the job after that, Finance already has the request, and it stays. "When the work is done" applies to trusted clients, and to any job where Finance has not been asked yet.

### Proposed by this plan, approved with it on December 31, 2026

| # | Rule | Why |
|---|---|---|
| A | The queue is ordered by **the next deadline,** overdue first; tickets with no running clock follow, by priority. "Due" replaces "Age" (screen 1) | Replaces M9's order, which had no deadlines |
| B | "Deadline near" is the **last quarter** of the time. Near and missed notify the owner; with no owner, everyone who works tickets. Managers see the overdue list on "Decisions and unpaid" | No new data about staff is needed from HRFlow |
| C | **A session can start only when work may start.** M9's "May work start?" becomes a lock | Test 20 of the architecture plan |
| D | The version record is asked for **install and upgrade** tickets of installed software, and the incident report for **critical** tickets, **when resolved as solved.** A duplicate or cancelled ticket needs neither. A cloud product has no version | A resolved ticket closes by itself, so the check cannot wait for closing |
| E | Incident reports and shared-fault messages are **shown and copied as text.** No PDF yet | The PDF site report is later |
| F | A price with **no answer for 3 working days** reminds the ticket's owner once | The same rule as M9's waiting reminder |
| G | **Waiving:** an invoice not yet sent is cancelled with it; a sent one is voided by Finance, and the screen says so; a paid one cannot be waived (a refund is made in HRFlow). Nothing is refunded by itself | No credit notes (architecture plan) |
| H | Paid jobs show on the client's page and under a "Paid jobs" filter in Contracts. They never appear in renewals | They end with their ticket |

## 3. The stories

| # | Story | Holds | Size (lines) | Depends on | High-Risk | Screens |
|---|---|---|---|---|---|---|
| M10-1 | Deadlines | SLA-1, SLA-2 | L, about 2,000 | M9 | No | 1, 2 |
| M10-2 | Remote sessions and versions | OPS-1, OPS-2 | L, about 1,500 | M9 | No | 6, 7 |
| M10-3 | Shared faults and incident reports | OPS-3 | L, about 1,800 | M9 | No | 6 |
| M10-4 | Paid work on a ticket | PAY-1 | XL, about 3,000 | 1, 2 | **Yes: money** | 3, 4, 8 |
| M10-5 | Manager decisions | PAY-2 | L, about 2,200 | 4 | **Yes: money, permissions** | 2, 5 |

M10-4 is the largest. Offer, acceptance, invoice, payment and start cannot be tried apart.

### Order and what may run side by side (two builders)

| Step | Builder A | Builder B | Why safe together |
|---|---|---|---|
| 1 | M10-1 | M10-2 | Clocks and the queue; sessions and the site's history |
| 2 | M10-4 | M10-3 | Price and billing; fault pages and reports |
| 3 | M10-5 | - (reviews M10-4 or M10-5) | |

- **Migrations.** Each story adds its own migration to Support, taking the next number (from `0013`) when its pull request is opened. **Never two open pull requests with a migration:** in steps 1 and 2 the second story is built meanwhile and opened after the first is merged. No HRFlow migration is expected.
- **No HRFlow change is expected.** The permissions exist since SIGN-1a, and a paid job uses the billing request and payment status of M6. A story that finds it needs one says so before starting it.
- **No base story.** A missing table is added by the story that needs it.
- **The one hand-over between stories:** M10-1 stores the moment work was authorised on the ticket. M10-4 and M10-5 write it for paid, released, trusted and critical work.
- **Shared files:** `support/fe/src/api/schema.d.ts` (on a conflict, generate it again), `i18n/en.json`, `shared/nav.ts` and its copy in `be/routers/auth.py`, `support/be/app/main.py`, the ticket page.
- **Longest chain:** three (1, 4, 5).
- **Review:** M10-4 and M10-5 are reviewed by a session that did not write them.

**Checkpoint 10.1** (after M10-1 and M10-2): you check deadlines, pauses and session time with your own examples. M10-4 and M10-5 build on them and wait for your answer; M10-3 goes on.

## 4. Rules for every story

- **The rules of M9, section 4, apply:** lists look like HRFlow's Employees page, typed text never reaches logs or audit, times are stored in UTC, and `desk` reads other modules only through what they offer.
- **Money** is exact decimals with a currency. Amounts are before tax; Finance adds tax. Currencies are never added together or converted.
- **Every manager decision** (release, waive, trusted limit, continue or pause) needs a written reason, is audited with old and new values, and is in the monthly list of CON-5.
- **A repeated press or message changes nothing:** one acceptance makes one billing request.

| Action | Permission |
|---|---|
| Start and record sessions, record versions, shared faults, incident reports | `desk.ticket.write` |
| See a price or an amount owed (otherwise the server sends none) | `desk.charge.price`, `contracts.agreement.read` or `contracts.unpaid.read` |
| Set a price, record the client's answer, ask for the invoice | `desk.charge.price` |
| Release a job, continue or pause after a reversal | `contracts.cover.release` |
| Waive a charge | `desk.charge.waive` |
| Trusted clients, hourly rates | `contracts.trusted_client.manage` |
| See the unpaid list | `contracts.unpaid.read` |

## 5. Stories

### M10-1 Deadlines (SLA-1, SLA-2)

- **Delivers:** the first reply and solution clocks, the two bars on the ticket, the "Due" column, the Overdue filter, "deadline near" and "deadline missed" notices, pauses.
- **Rules:** the table in the architecture plan, "SLA clocks". Targets come from the covering contract's policy, else Standard, and are **copied to the ticket.** Critical counts every hour; high and normal count support hours without HRFlow holidays. Waiting for the client, remote access, a price or a payment pauses the solution clock; waiting always has a reason, and the history shows each pause. The solution clock starts when work is authorised. Order: proposal A. Notices: proposal B. The right answer does not depend on the background worker having run.
- **Tickets already open** get clocks from their first contact and history.
- **Migration:** the clock, its pauses, the copied targets, the authorisation moment, two notice kinds.
- **Tests:** every row of the SLA table; a critical ticket across a weekend and a holiday; a high one across the same; a ticket typed three hours after the call; priority changed to and from critical; reopening; product changed; policy changed after opening; 2,000 tickets sorted by deadline in under 2 seconds with a fixed number of queries.

### M10-2 Remote sessions and versions (OPS-1, OPS-2)

- **Delivers:** "Start session" with a running timer, typed times for a past session, "End session" with what was done and whether the version changed, total time on the ticket.
- **Rules:** a session holds engineer, client contact, tool, start, end and summary. One running session per person. Times can be corrected, and the history keeps the old ones; an end is never before its start or in the future. A version change is written through M8's record with the ticket. An install or upgrade ticket is not resolved without one (proposal D). Proposal C: the lock.
- **Migration:** the session; the ticket's link on the version record if missing.
- **Tests:** two timers for one person refused; a forgotten timer; start refused on a ticket that may not start, also through the API; an upgrade ticket without a record; a cloud product; a rollback; the total over several sessions; no `desk.ticket.write`.

### M10-3 Shared faults and incident reports (OPS-3)

- **Delivers:** the incident report of a critical ticket; "Shared faults" in the menu, "Add to shared fault" on a ticket, the fault's page with its tickets and team notes, "Update all clients", one cause report.
- **Rules:** a report holds impact, timeline, cause, fix, dates and follow-up actions. A shared fault starts from a ticket, and each ticket keeps its own client, clocks and report. The cause and fix written on the fault are copied into its tickets' reports; impact is written per client. **No client's report or message names another client.** Proposals D and E.
- **Migration:** incident report, shared fault and its link on the ticket.
- **Tests:** a critical ticket not resolved without a report; a text for one client holds no other client's name, site or contact; adding and removing a ticket; a moved duplicate client; five tickets updated at once; a second press.

### M10-4 Paid work on a ticket (PAY-1)

- **Delivers:** "Set price" with paid hours, a fixed price or annual support; the price message; the client's answer; the invoice request; "Paid?" on the ticket and in the queue; work starts by itself when Finance records the payment; "Ask for more hours"; the hourly rates in Settings.
- **Rules:**
  - Each accepted offer is an agreement of its own with its billing request. Paid hours and fixed prices cover **that ticket only** and end with it. Extra hours need a new acceptance and get their own invoice.
  - **Annual support** prepares a normal contract for the product and site. Accepted, it is agreed and Finance is asked. Once paid or released, it covers this ticket and the year. Buying cover any other way does not make an old ticket free.
  - "Billed to" is filled from "bought through". The accountant matches a new payer as in M6.
  - Declined closes the ticket as "client declined", and nothing is billed. Proposal F for no answer.
  - Paid time left is shown during a session, with a warning before it runs out. Nothing stops a running session.
  - Changing the product checks cover again. If the new one is covered, an unsent request is cancelled; otherwise the offer is made again.
  - A saved rate changes future prices only. Proposal H.
- **Migration:** the offer on a ticket, the on-demand kind on the agreement, hourly rates.
- **Tests:** example 2 of the owner with paid hours and with annual support (refused until paid); extra hours get their own invoice; part paid does not start; a repeated acceptance or payment message; a refused and a voided invoice; two currencies; a distributor as payer; HRFlow down at acceptance; each action without its permission; no amount shown to a person without money permission.

### M10-5 Manager decisions (PAY-2)

- **Delivers:** "Decisions and unpaid", "Ask a manager to release", "Waive", trusted clients and their limits, the charge dialog after a critical job, "continue or pause" after a reversed payment.
- **Rules:**
  - **Trusted:** a limit per client and currency. Acceptance **reserves** the amount while the client's credit is locked; paid, cancelled or waived frees it. Over the limit, the client pays first or a manager releases. Finance is asked on Resolve (answer 3).
  - **Critical, no cover:** starts at once. Price set after the work, Finance asked at once (answer 2). It is in the unpaid list from the start as "To be priced".
  - **Work started before payment or confirmation** always has a reason, an owner and a settle-by date: the next working day for "to confirm", 7 days for the rest. Overdue ones stand out.
  - A ticket closed another way after unpaid work stays on the list until a manager waives it or it is invoiced.
  - **Reversed payment** on started work: a manager continues, or pauses until paid (no new session, clock paused), with a reason.
  - Waiving: proposal G.
- **Migration:** credit limit and reservation, release, waiver and reversal decisions.
- **Tests:** two jobs accepted at the same moment with room for one (test 14); limits per currency; reservation freed by each of the three ways; release after the request and before it; a critical job from start to invoice; waive at each invoice state; reversal, continue and pause; each decision without its permission and without a reason.

## 6. Screens

**Approved** (December 27, 2026): the [round 4 screens](mocks/round-4/README.md) for deadlines, pauses, sessions, shared faults, price, acceptance, exceptions, trusted clients and decisions. Connection details are left out (D-092). "Settings change" and "Downgrade" at the end of a session become M8's version kinds (screen 7).

**New or changed, approved December 31, 2026** ([source](mocks/round-4/m10-new-screens.html), made-up data):

| # | Mock-up | What is new | Needed before |
|---|---|---|---|
| 1 | [The queue](mocks/round-4/screens-m10/queue.webp) | "Due" column, Overdue filter, order by deadline | M10-1 |
| 2 | [Critical ticket, no cover](mocks/round-4/screens-m10/critical.webp) | Clocks count day and night; "To be priced" | M10-1, M10-5 |
| 3 | [Set a price](mocks/round-4/screens-m10/price.webp) | Paid hours with the saved rate | M10-4 |
| 4 | [Offer annual support](mocks/round-4/screens-m10/annual.webp) | Never drawn before | M10-4 |
| 5 | [Charge a critical job](mocks/round-4/screens-m10/charge-after.webp) | No acceptance, Finance asked at once | M10-5 |
| 6 | [Something is missing](mocks/round-4/screens-m10/close-blocked.webp) | Version record or incident report, when resolving | M10-2, M10-3 |
| 7 | [End a session](mocks/round-4/screens-m10/end-session.webp) | M8's version kinds, start and end times | M10-2 |
| 8 | [Price of one hour](mocks/round-4/screens-m10/paid-rate.webp) | New settings page | M10-4 |

Built from existing patterns unless you want to see them: phone versions, loading, error and "no access" states.

## 7. What exists already and is reused

| Need | On `main` today |
|---|---|
| Targets, support hours, holidays | CON-7 (`contracts/sla.py`); Standard critical is 1 h and 8 h, "not confirmed" |
| Working days | `contracts/closing.py` |
| Ticket steps, waiting reasons, notices | `desk/life.py`, `desk/notices.py` |
| Versions and releases | M8 (`desk/versions.py`, `releases.py`) |
| On-demand cover and the "installations" rule | `entitlement` already has the `on_demand` kind; nothing creates it yet |
| Invoice request, payment and reversal | M6 (`contracts/billing.py`, `billing_state.py`) |

**Still yours to do:** confirm the real deadline values on the SLA settings page before go-live (decision 5 of the implementation plan). Choosing a virus scanner stays open (D-093).

**Not in M10:** email or phone alerts, PDF reports, time reports, site follow-ups and the import of systems (SYS-5, SYS-6), a count on the Home page.

## 8. Demo at the end of M10

On the test stack, with made-up clients. At most ten steps:

1. Log a high and a critical ticket on a Thursday evening: their deadlines differ, and waiting for the client stops the clock.
2. A covered ticket: run a session, upgrade the version, resolve.
3. A new client with no cover: price paid hours; no session can start. Accept, pay in Finance, start.
4. The hours run short: ask for more, and a second invoice appears.
5. Offer annual support on another ticket; after payment the client is covered for the year.
6. A trusted client starts before paying; a second job over the limit waits, and a manager releases it.
7. A critical fault with no cover: work, report, charge; a manager waives another.
8. Reverse a payment and pause the work.
9. Add three tickets to a shared fault and copy one message per client.
10. The whole path: client, contract, invoice, cover, ticket, close. Development is then complete.
