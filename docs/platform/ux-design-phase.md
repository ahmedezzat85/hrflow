# UI/UX design phase: Contracts and Support Desk

**Status:** Initial design accepted by the owner, December 27, 2026 (D-078); the client search box was added December 28, 2026 (D-085), and the client, site, contact, product and distributor screens too (D-086). The M5 screens for contracts and cover were approved December 28, 2026 (D-087), and a new [Home page](mocks/round-0/home.md) (D-088). Screens: [mocks](mocks/README.md). Round 2 is accepted in part; try-outs and the accessibility check are still to do.

**Goal:** you click through every screen, with realistic made-up data, and agree it before anyone builds it.

## 1. Rounds

| Round | Covers | Unlocks | State (December 27, 2026) |
|---|---|---|---|
| 0 Foundations | Home page, app switcher, menus of both apps, tables, forms, empty, loading and error states | M2, and all later rounds | Accepted, with the account menu and sign-in screens |
| 1 Clients and Contracts | Clients, sites, contracts, cover, renewals, import | M3, M5 | Accepted; M5 screens complete |
| 2 Finance side, in HRFlow | Drafts from Contracts, clients to review, reissue, daily check | M6 | Accepted in part: reissue and daily check not drawn |
| 3 Installed systems | Systems, versions, connection details, version report | M8 | Accepted, with gaps listed in mocks |
| 4 Support Desk | Tickets, cover, deadlines, sessions, incidents, on-demand charging | M9, M10 | Accepted; file purge not drawn |

Rounds run in this order. **A screen is built only after its round is approved.** Building may follow each approved round, with one limit: step 1 (the work flow) of **all five rounds** is agreed before M5 starts, so a surprise in tickets cannot force changes to finished contracts.

## 2. What happens in a round

| Step | I deliver | You do |
|---|---|---|
| 1 Flow | A short walk-through of the task, step by step, in words | Correct it against how you really work |
| 2 Directions | Two different layouts of the most important screen | Pick one, or mix them |
| 3 Full set | Every screen of the round as a clickable page, light and dark | Click through and comment |
| 4 Try-out | The scenarios in section 4 | Do them yourself, ideally with one colleague |
| 5 Approval | Final pages and a list of what was agreed | Approve |

**Deliverables** are stored in `docs/platform/mocks/`: one clickable prototype for all rounds, and for each round (`round-<n>/`) a screenshot of each screen and a table linking it to its user stories. An approved design is the reference for the build, and tests compare against it.

## 3. Screens

### Round 0: foundations

| Screen | Must answer |
|---|---|
| Home page with app cards | Which apps can I open? Is anything waiting for me? |
| App shell and switcher | Where am I, and how do I get to the other app? |
| Common parts | Table with filters, form, side panel, confirmation, status labels, empty, loading, error, no access, signed out |

### Round 1: Clients and Contracts

| Screen | Must answer |
|---|---|
| Contracts dashboard | What needs my attention this week? |
| Client list and client page | Who is this client, which sites, what is covered? |
| Site page | Which products are covered here, until when? |
| Contract list and contract page | What was agreed, where does it stand, is it paid? |
| New contract, step by step | Client, sites and products, prices, dates, file |
| Renewal, early release, grace, add a site or product | What changes, and what stays the same? |
| SLA policies, supported products, import preview | |

### Round 2: Finance side, in HRFlow

Uses HRFlow's present look, because it extends existing pages.

| Screen | Must answer |
|---|---|
| Draft invoice from Contracts | Where did this come from, and what must I complete? |
| Match the payer (BIL-7) | Who pays, and are they already a customer? |
| Refuse, reissue, daily check | What happens next, and who acts? |

### Round 3: Installed systems

| Screen | Must answer |
|---|---|
| Systems at a site | What runs here, which version, is it covered? |
| Version history and "record a change" | What changed, when, by whom? |
| Connection details | Hidden by default; how do I open them? |
| Version report, product versions | Which sites are behind? |

### Round 4: Support Desk

| Screen | Must answer |
|---|---|
| Queue | What do I work on next? |
| New ticket | How do I log a call while I am still on the phone? |
| Ticket page | What is the problem, may I start, how long do I have, what was said? |
| Price and acceptance | What did the client agree to, and is it paid? |
| Session and timer, version record, incident report, major incident | |
| Manager view | What is overdue, unpaid, waived or waiting for a decision? |
| Trusted clients | What is the limit, and how much is used? |

The ticket page and the queue are the most important screens of the project, so they get the most time.

## 4. Scenarios you will try

| # | Scenario | Good result |
|---|---|---|
| 1 | A client calls. Log it while talking | Under 1 minute, no help |
| 2 | Is product A at this site covered? | Answer in 10 seconds |
| 3 | Same site, product B, not covered: price it and get acceptance | You always know the next step |
| 4 | A critical fault at an uncovered site, 11 at night | Work starts at once and is charged later |
| 5 | Enter a contract for three sites and two products with one total price | No calculator needed |
| 6 | Add a fourth site in month five | The other sites do not change |
| 7 | A client pays half | Everyone sees the same status |
| 8 | Which sites still run the old version? | Two clicks |
| 9 | Finance receives a draft for a new client | The accountant knows what to complete |
| 10 | One fault hits five clients | One incident, five tickets, no names mixed |
| 11 | The ticket has the wrong product; correct it after work started | The change of cover is clear and the first answer is kept |
| 12 | Finance reverses a payment after work started | The manager sees what happened and what to decide |
| 13 | Paid hours run out in the middle of a session | The engineer sees it coming and asks the client |
| 14 | An imported contract has one unpaid part | Cover and open balance are both clear |
| 15 | A request comes for a site we have not registered | The ticket opens at once and is linked later, without a duplicate |

Screens are tried with difficult data: long product names, Arabic names, many installations at one site and several years of history.

## 5. Design rules

- **Same family as HRFlow:** its colours, spacing, light and dark themes from `tokens.css`. No new colours without your approval.
- **Status is never colour alone:** it always has a word, for accessibility.
- **Money and cover are explained:** "Not covered: contract ended on March 3", not only "Not covered".
- **Internal notes and client messages must look different** at a glance, because mixing them up is the costliest mistake.
- **Keyboard first** in the queue and new ticket form.
- **Meets WCAG AA:** contrast, focus, labels, keyboard use.
- **Room for Arabic:** layouts can be mirrored; long names are tested in both languages. The first version is in English.

## 6. Questions before round 0

| # | Question | Default |
|---|---|---|
| 1 | Which devices? | Large screen for work; on a phone: read, reply note, assign, approve |
| 2 | How many people will use Support Desk daily? | Up to 10 |
| 3 | May the new apps look a little more modern than HRFlow, or the same? | Same family, cleaner layout |
| 4 | Is there a tool whose way of working you like, or dislike? | None |
| 5 | Can you share a real contract and a few typical requests, with names removed? They are used here only and never stored in the public repository | I invent examples |
| 6 | Who tries the scenarios besides you? | One support engineer |

## 7. The phase is complete when

- [ ] All five rounds are approved by you, and the date is in [implementation-status.md](implementation-status.md). (Round 2: reissue and daily check still open.)
- [ ] Every story with a screen in the implementation plan points to its approved design. (Done through [mocks](mocks/README.md), except the screens listed there as not drawn.)
- [x] Rules that changed during design are updated in the architecture plan.
- [ ] The scenarios were done by you and at least one other person.
