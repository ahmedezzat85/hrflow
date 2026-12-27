# Implementation plan: Contracts and Support Desk

**Status:** Order and stages approved by the owner, December 25, 2026. Corrected after the final review. Updated December 27, 2026 with the accepted design (D-078): three new stories (CLI-5, CON-11, SYS-6). Reordered December 27, 2026: all development first, deployment last, with checkpoints inside each milestone (D-081). Progress: [implementation-status.md](implementation-status.md).
**Based on:** [architecture-plan.md](architecture-plan.md) (rules), [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md) (where it runs), [ux-design-phase.md](ux-design-phase.md) (screens).

## 1. The path

```mermaid
flowchart LR
  P[Planning: you approve this plan] --> D[Design phase: you approve the screens]
  D --> B[Build base: M1 to M3]
  B --> C[Contracts: M5, M6]
  C --> S[Support Desk: M8 to M10]
  S --> F{You accept the whole system on the test stack}
  F --> L[Deployment: M4 laptop test, M7 cloud and Contracts go-live, M11 Support Desk go-live]
```

**No screen is built before its design is approved.** M0 runs beside the design phase. Coding starts with M1, after a separate go-ahead from you. **The work flows of all five design rounds must be agreed before M5,** because ticket rules shape the contract tables.

**Development comes first, deployment last (D-081).** The order is M3, M5, M6, M8, M9, M10, then M4, M7, M11. The numbers stay as they were, because other documents and pull requests use them. Until M10 is accepted, the new apps run only on the test stack with made-up data, and the link stays off in production. HRFlow's own releases and backups do not wait for this.

| # | Milestone | You can then | Stories | Needs |
|---|---|---|---|---|
| M0 | Ready to start | Be sure agents follow the right rules and production is safe | 3 | This plan approved |
| D | UI/UX design | Click through every screen before it exists | see design plan | This plan approved |
| M1 | Service skeleton | See an empty Support service pass its checks and exchange messages with HRFlow | 7 | M0, your go-ahead to code |
| M2 | Sign-in and permissions | Sign in once and open both (empty) apps | 6 | M1, design round 0 |
| M3 | Clients and sites | Manage client sites, with clients coming from Finance | 6 | M2, design round 1 |
| M5 | Contracts | Enter contracts, see what is covered, renew | 12 | M3, design round 1, all work flows agreed |
| M6 | Billing through Finance | Go from an agreed contract to a paid invoice | 6 | M5, design round 2 |
| M8 | Installed systems | See what runs at each site, and which version | 6 | M5, design round 3 |
| M9 | Tickets | Log and work every request, with cover checked | 8 | M8, design round 4 |
| M10 | Deadlines and paid work | Track SLAs, sessions and incidents; charge for on-demand work | 7 | M9, M6 |
| M4 | Laptop test | Use it from your phone, outside the office | 4 | M10 |
| M7 | Cloud and Contracts go-live | Run HRFlow and Contracts in the cloud with real data | 7 | M4, M10 |
| M11 | Support Desk go-live | Run support from the system every day | 4 | M7 |

No deployment work (M4, M7, M11) starts before you accept M10.

## 2. How we work

- **One story, one pull request.** Large stories (L) are split before they start.
- **The accepted screens** for each story are listed in [mocks](mocks/README.md), one page per design round. A screen marked there as not drawn or missing is designed before its story is built.
- **Sizes:** S = a few files; M = one feature with its tests; L = several parts, to be split. They compare stories; they are not dates.
- **Your review points:** the plan, each design round, the checkpoints in section 2a, and a demo at the end of each milestone, using made-up data. Work that depends on a milestone starts after you accept its demo (see "Needs" above); other work may continue. At most one design round and one milestone wait for you at a time.
- **Changes after approval** are fine. They are written into the story first, and into the design if the screen changes.
- **A story is done when:** its acceptance points pass as automated tests; permissions are checked on the backend; the screen matches the approved design in light and dark; checks are green; documents are updated.
- **Progress** is kept in [implementation-status.md](implementation-status.md), updated in batches from M3 on (`AGENTS.md`, "Delivery rules for milestones"). Merged does not mean accepted.
- **Outside reviews** look at working software: sign-in after M2, money after M6, production readiness at M7. The first two are not deployment work and stay where they are.
- **Pull requests that touch sign-in, money or permissions** follow the High-Risk steps in `AGENTS.md`.

### 2a. Checkpoints

A checkpoint is a short look at finished work in the middle of a milestone, so that you never have to check everything at once. You try it yourself on the test stack, in about 20 minutes.

| Checkpoint | After these stories | You check |
|---|---|---|
| 3.1 | MSG-3b, MSG-3c, CLI-1, CLI-2 | A customer added in HRFlow appears in Contracts; you find it, and add a site and a contact |
| 3.2 | CLI-3a, CLI-3b, CLI-3c, CLI-4 | You add a new client, see a similar one first, and Finance reviews it; you mark which products we support |
| **M3 demo** | CLI-5, MSG-3d | Distributors, repair of a damaged copy, and the full M3 demo |
| 5.1 | CON-1, CON-2, CON-10 | You record a deal with prices per product and site, and attach the signed file |
| 5.2 | CON-3, CON-4, CON-5, CON-11 | The system says correctly what is covered today, for your own real-life examples with made-up names |
| **M5 demo** | CON-6 to CON-9, CON-12 | Renewals, dashboard, import and moving a duplicate client |
| 6.1 | BIL-1, BIL-2 | A contract becomes a draft invoice, and the accountant completes or refuses it |
| **M6 demo** | BIL-3 to BIL-6 | A contract goes from deal to paid invoice, with instalments, a reissue and the daily check |
| 8.1 | SYS-1, SYS-2, SYS-3 | You see what is installed at a site, and its version history |
| **M8 demo** | SYS-4, SYS-5, SYS-6 | Connection details, import, the version report and follow-ups |
| 9.1 | TKT-1, TKT-2, TKT-3 | A support engineer opens a ticket in under a minute, sees whether it is covered, and finds it in the queue |
| 9.2 | TKT-4, TKT-5, TKT-6 | A ticket is worked from start to end, with messages and files |
| **M9 demo** | TKT-7, TKT-8 | Notices, tickets inside Contracts, and one full support day with made-up tickets |
| 10.1 | SLA-1, SLA-2, OPS-1 | Deadlines, pauses and session time are right for your own examples |
| **M10 demo** | OPS-2, OPS-3, PAY-1, PAY-2 | Paid work and incidents, then the whole path: client, contract, invoice, cover, ticket, close. Development is complete |

- **The coordinator prepares it:** the test stack running the current `main`, made-up data already in it, and a page of at most ten steps with what you should see at each.
- **You answer** "good", or a list of what is wrong. The answer is written in [implementation-status.md](implementation-status.md).
- **Building does not stop** while a checkpoint waits for you, except for stories that build on what it shows. At most one checkpoint waits at a time: if the next one is ready first, building stops until you have looked.
- **Problems are fixed** before the milestone's demo. A changed wish is written into its story first.
- **Each demo also repeats the main path of the earlier milestones,** so that something that worked before cannot break unseen.
- **The detailed plan of a milestone may move a story** to another checkpoint, but keeps at least one before the demo.

### Where the code lives

```text
support/be/            the Support service
  app/clients/         module: customers, products, sites, contacts
  app/contracts/       module: agreements, cover, billing requests
  app/desk/            module: tickets, systems, sessions
  app/service/         sign-in session, messages, audit
  migrations/  tests/
support/fe/            one Vue project, two entry pages: contracts, desk
libs/platform_kit/     shared Python code used by HRFlow and Support
be/, fe/               HRFlow, as today
deploy/                Compose files for test, laptop and cloud
```

`support/fe` reads the design tokens from `fe/src/styles/tokens.css`, so colours have one source. CI runs only the checks of the parts a pull request touches, plus the message contract tests for both.

## 3. Stories

"Accepted when" lists the points to test. Roles are those in the architecture plan, section 5.

### M0 Ready to start

**PREP-1 Update the agent rules (S).** As the owner, I want `AGENTS.md` to describe the new service, so that agents build the agreed design.
- Vue, Tailwind and TypeScript are allowed in `support/fe` only; the no-framework rule stays for `fe/`.
- The folders above and the module rules are described. Test commands are added with M1.

**PREP-2 Record the decisions (S).** As the owner, I want the platform decisions in the decision log, so that nobody reopens them by accident.
- One entry covers the two services, the merge of Contracts and Support, sign-in, hostnames, cover per product, and trusted clients.
- `02-architecture-and-domain-boundaries.md` and the roadmap point to these plans.

**PREP-3 Make production safe (S, owner).** As the owner, I want the open risks closed before anything new is deployed.

The owner moved this story from before M1 to the deployment phase (December 25, 2026), which now comes after M10 (D-081). Single points may be done earlier. Until it is done, new work does not touch the running system.

- GitHub requires approval for all external contributors, or the repository is private.
- The GitHub runner on the production PC is stopped, and started only for a release. The cloud move (M7) removes it.
- The keys that audit finding C-1 could have exposed were replaced, or it is confirmed that nobody could use it.
- One recent backup is kept where this PC cannot delete it.
- HRFlow listens on `127.0.0.1` only, or uses HTTPS.
- One backup was restored to a test container, and the time is written down.

### M1 Service skeleton

**BASE-1 Empty Support service (M).** As a developer, I want a service that starts, reports its health and has its own PostgreSQL database.
- One command starts a test HRFlow, the Support service and their databases beside production, with resource limits.
- Its database login cannot connect to the HRFlow database.
- Migrations run as a separate step, not at start.

**BASE-2 Module boundaries (S).** As the owner, I want the modules kept apart automatically, so that a later split stays possible.
- CI fails if a module imports another module's tables, or if contracts calls desk.
- Each module has its own database schema.

**BASE-3 Pipeline (M).** As a developer, I want checks for the new service on every pull request.
- Tests run on PostgreSQL. Dependencies, secrets and the image are scanned. A documentation-only change skips them.

**BASE-4 Audit and logs (S).** As the owner, I want every change recorded from day one.
- Every change stores who, what and when. What else is stored depends on the field:

| Data | Audit keeps |
|---|---|
| Prices, amounts, dates, statuses, permissions | Old and new value |
| Waivers, releases, starts before payment | Decision, person, reason |
| Ticket text, messages, notes | That it changed, not the old text, because it may hold patient data |
| Connection details | That they were viewed or changed, not the content |
| Files | Name of the record, action and person, not the content |
| Passwords and tokens | Never recorded |

- The service's login cannot edit or delete audit rows. A new field without a rule fails a test.
- Logs carry a correlation id, and a test proves they hold no tokens or personal details.

**BASE-5 File storage (M).** As a developer, I want one way to store files, so that contracts and tickets do not each invent their own.
- Upload, download, list and delete work through one interface, with a local folder now and cloud storage later.
- Size and real type are checked, files are scanned before anyone can open them, and every download checks permission.

**MSG-1 Reliable messages (L).** As the owner, I want nothing lost when a service is down.
- A message is stored with the change that caused it. Repeats and late messages change nothing.
- Failed messages are retried, then parked with an alert, and can be resent. The screen for this comes with MSG-3.

**MSG-2 Service identities (S).** As the owner, I want each service to call only what it needs.
- A call without a valid identity, or to an unlisted endpoint, is refused. The log shows the service and the person.

### M2 Sign-in and permissions

Split into small stories, with details and the owner's decisions (D-077), in [m2-story-plans.md](m2-story-plans.md).

**SIGN-1 Permissions for the new apps (M).** As an administrator, I want to give staff access to Contracts and Support Desk on the existing Access page.
- New keys exist for both apps, including: waive charges, release early, set trusted clients, view connection details, purge files.
- Suggested roles exist: Support agent, Support manager, Contracts officer, Viewer. Nobody receives a new permission automatically, except Super Admins (D-077).

**SIGN-2 HRFlow issues sign-in codes (L).** As a staff member, I want one sign-in for every app.
- The standard code flow with `state` and PKCE. Codes work once, expire within a minute, and go only to listed addresses.
- Tokens name one service, last 1 hour and are signed with a private key. Two keys can be valid at once.
- HRFlow and any other service refuse them.

**SIGN-3 Support session (M).** As a staff member, I want to stay signed in while I work.
- The browser holds only a random session id, never a token.
- Renewal is silent and sends the time of the last real action. Background refreshes do not count.
- When HRFlow is down, work continues until the token expires, then a clear message appears.

**SIGN-4 Access removal and sign-out (M).** As an administrator, I want removed access to end at once.
- An archived user is refused within a minute, and a changed role applies within a minute.
- "Sign out everywhere" ends both services' sessions.

**SIGN-5 Cross-site protection (S).** As the owner, I want a problem in one app to stay there.
- A browser test proves that a page on the Support hostname cannot change or read HRFlow data, and the reverse.
- Writes without the exact own `Origin` are refused.

**SIGN-6 Home page and app shell (M).** As a staff member, I want one home page with a card for each app I may use.
- Only permitted cards appear. With a single app, HRFlow opens as today.
- The cards are Contracts, Support Desk, and HRFlow's areas: Finance, Payroll, HR and System. Each says what waits for the person, or that it cannot be checked. Counts for Contracts and Support Desk arrive with the milestones that create the work.
- Both Vue apps share one shell: name, menu, app switcher, light and dark. The switcher is a strip on the left, and HRFlow's pages get it too.

### M3 Clients and sites

Split into small stories, with details and the owner's decisions (D-080), in [m3-story-plans.md](m3-story-plans.md).

**MSG-3 Staff, client, product and holiday copies (M).** As a contracts officer, I want clients from Finance to appear without typing them again.
- A change in HRFlow appears within a minute. "Send everything" fills an empty copy and repairs a damaged one.
- Only name, email and active state are copied for staff.

**CLI-1 Client page (M).** As a contracts officer, I want one page for a client with its sites and contacts.
- Search finds clients by name, including Arabic names. Finance details are shown read-only.

**CLI-2 Sites and contacts (M).** As a contracts officer, I want to add and edit a client's sites and contacts.
- A site has a time zone (Cairo by default). Two people editing the same site get a warning.
- Archiving keeps the history.

**CLI-3 New client (M).** As a contracts officer, I want to add a client without waiting for Finance.
- Similar names and tax numbers are shown first. Finance sees the client as "needs review" in HRFlow.
- No invoice can be sent for it before that review.

**CLI-4 Supported products (S).** As a contracts officer, I want to mark which products we support.
- Products come from HRFlow. I set "we support this" and "invoice its support as".

**CLI-5 Distributors (S).** As a contracts officer, I want to know who sold our product to each client, so that the right party is billed.
- A list of distributors with their contacts, clients and unpaid amount. A client records "bought through" (a distributor or direct) and an optional installation date.
- Contracts and charges are "billed to" the distributor unless I change it.

### M4 Laptop test (deployment, after M10)

**LAP-1 Laptop installation (M).** As the owner, I want the system on the old laptop with written steps.
- A fresh laptop reaches a working system using only the document. It holds made-up data and its own secrets.

**LAP-2 Remote access (M).** As a staff member, I want to use it from any network.
- Company accounts get in; a Gmail account and `/internal` are refused. No router port is open.
- Two users get separate rate limits (sign-in fix 1).

**LAP-3 Failure tests (M).** As the owner, I want proof that it recovers by itself.
- Every item in the deployment plan's stage 2 list passes, and the results are written down.

**LAP-4 Backups and alerts (S).** As the owner, I want to know when something breaks.
- Nightly encrypted backups are restored on another machine. Switching the laptop off sends an alert to a phone.

### M5 Contracts

**CON-1 Record a deal (M).** As a contracts officer, I want to record a proposed contract, so that nothing is agreed only by email.
- It holds client, sites, products, amounts, owner, follow-up date and signed file.
- Its status moves only along the allowed steps. "Lost" needs a reason.

**CON-2 Price lines (M).** As a contracts officer, I want a price per product and site, or one total for all.
- A total is split into lines that add up exactly.

**CON-3 Cover (L).** As a support agent, I want to know if a product at a site is covered today.
- Cover comes from entitlements, with start and end dates included.
- The database refuses overlapping annual cover for the same product and site.
- Every answer is stored with its reason.

**CON-4 Several contracts and mid-year additions (M).** As a contracts officer, I want separate contracts for different products at one site, and to add a site or product during the year.
- Each line has its own dates. Adding one leaves the others unchanged.
- An added line ends with the contract unless I change it, with a suggested price for the days left.

**CON-5 Early release and grace (S).** As a support manager, I want to start cover before payment, or keep it for up to 30 days after expiry.
- Both need a reason and appear in the monthly list. Nobody else can do it.

**CON-6 Renewals (M).** As a contracts officer, I want a reminder 60 days before cover ends, with the renewal prepared.
- Each product and site is renewed by its own end date. Items of one client that end close together can be grouped into one renewal, and staff can align their dates on purpose.
- The same cover is never renewed twice. The new cover starts the day after the old one ends, even if paid late.

**CON-7 SLA policies (S).** As a support manager, I want default response and resolution targets, and special ones for a contract.
- Targets are set per priority and marked "not confirmed" until I confirm them.

**CON-8 Contracts dashboard (M).** As a contracts officer, I want to see what needs attention.
- Expiring soon, follow-ups due, unpaid but released, not invoiced.

**CON-9 Import (M).** As a contracts officer, I want to load current contracts from a spreadsheet.
- One row per site and product. A preview lists every error, and nothing is saved until I confirm.
- Importing the same file twice creates nothing new.
- Every row says how it was billed. **Importing never creates an invoice, payment or ledger entry.**

| Situation | Row needs | Result |
|---|---|---|
| Invoice is in HRFlow | Its number | Linked; amounts and payment come from HRFlow, not from the sheet |
| Paid outside HRFlow | Reference and amount | Covered, marked "settled outside" |
| Invoiced, not fully paid | Reference, amount, amount paid | Covered only if a manager releases it; the balance shows as open |
| Expired, in grace | Grace end date | Temporary cover until then |
| Not invoiced yet | Nothing | Normal billing after import |

- Different end dates in one contract stay separate.

**CON-10 Contract documents (S).** As a contracts officer, I want the signed contract kept with the deal.
- Uses BASE-5. Only people with contract permission can open it. Replacing a file keeps the earlier version.

**CON-11 Free first year (M).** As a contracts officer, I want new clients covered for a year without a contract to bill, so that support sees them as covered.
- The cover check says "free first year until ..." and no billing request is made.
- It appears in Renewals 60 days before it ends, so a yearly contract can be offered.

**CON-12 Move a duplicate client (M).** As a support manager, I want to move everything from a duplicate client to the right one, so that its history stays in one place.
- Sites, contacts and contracts move together, after a preview. The move needs a reason and is audited.
- Nothing is deleted. The duplicate stays as archived, with a link to the right client. Finance archives it in HRFlow.
- Invoices already made stay with the customer they were sent to.
- It is ready before the real contracts are imported.

### M6 Billing through Finance

**BIL-1 Request an invoice (L).** As a contracts officer, I want an agreed contract to reach Finance as a draft invoice.
- One draft appears in HRFlow, even after a crash or a repeated request, and even if that invoice was voided.
- It has the right lines, currency, period and catalogue items.

**BIL-2 Finance completes the draft (M).** As an accountant, I want to check a draft from Contracts before sending it.
- It is marked with its source and contract number. It cannot be sent with a `DRAFT-` number or an unreviewed client.
- I can refuse it with a reason, which Contracts sees. Contracts can correct who is billed and send it again.
- I can add a Stripe payment link to the invoice (optional). Without one, the client pays by bank transfer.

**BIL-3 Payment status (M).** As a contracts officer, I want to see payment without asking Finance.
- Sent, part paid, paid, reversed and voided appear within a minute. Full payment starts cover.
- A reversed payment alerts a manager and does not stop cover.
- Finance marks payments by hand, as bank transfer or Stripe link; a Stripe fee is recorded separately. Automatic status from Stripe is later.

**BIL-4 Instalments (M).** As a contracts officer, I want to bill a contract in parts.
- Each part has its own date and request, and they add up to the contract. Overdue parts alert a manager.

**BIL-5 Reissue (S).** As an accountant, I want to replace a voided invoice.
- Only Finance can do it. The new invoice is linked to the same request, and Contracts shows the new one.

**BIL-6 Daily check (M).** As an accountant, I want to know when the two systems disagree.
- Differences appear in a list and stay until resolved. A test creates each kind of difference and finds it.

### M7 Cloud and Contracts go-live (deployment, after M4)

**CLD-1 Cloud base (L).** As the owner, I want staging and production built from code, separate from each other.
- An empty environment is created from the repository, with separate private storage for contracts and ticket files. The database and `/internal` cannot be reached from the internet.
- The private connection works in both directions.

**CLD-2 Release pipeline (M).** As the owner, I want one image tested, approved by me, then released.
- The same image goes from staging to production. A bad release is rolled back.

**CLD-3 Sign-in fixes 2 to 5 (L).** As the owner, I want the known sign-in gaps closed before real data moves.
- Each fix meets its own "done when" in [sign-in-security-fixes.md](sign-in-security-fixes.md). One pull request each.

**CLD-4 Backups and restore (M).** As the owner, I want proof that we can recover.
- One full and one single-service restore, both inside 4 hours. One copy cannot be deleted from production.

**CLD-5 Alerts (S).** As the owner, I want every alert in the deployment plan tested once.
- Each one is triggered on purpose and reaches a phone.

**CLD-6 Move HRFlow (L).** As the owner, I want HRFlow moved with nothing lost.
- A rehearsal comes first. Row counts, ledger totals and file counts match. The old PC stays read-only for 30 days.

**CLD-7 Contracts go-live (M).** As a contracts officer, I want the real contracts loaded.
- Tests 1 to 12 and the go-live checklist pass. The import matches the source spreadsheet, and you confirm a sample.

### M8 Installed systems

**SYS-1 Product versions (S).** As a support manager, I want a list of released versions for each product.
- Versions sort correctly (2.10 after 2.9).
- A release can be marked "known fault" or "no longer supported". Releases are managed inside Supported products.

**SYS-2 Systems at a site (M).** As a support agent, I want to see what is installed at a site.
- Product, environment, current version, cover and last check. A site can have several.

**SYS-3 Version history (M).** As a support agent, I want each install, upgrade, rollback or correction recorded.
- The current version is calculated, never typed. Past records can be added with their real date.
- The history sits in the site's details pane; there is no separate installed-versions tab.

**SYS-4 Connection details (S).** As a support manager, I want access details protected.
- Hidden until opened, need a permission, and each view is logged. The form warns against entering passwords.

**SYS-5 Import and version report (M).** As a support manager, I want to load current systems and see which sites run an old version.
- Same preview rules as CON-9. The report filters by product and version.

**SYS-6 Site follow-ups (M).** As a support agent, I want planned checks on a site, so that nobody has to remember them.
- About the whole site or one product, assigned to a person, once or repeating (monthly, 3 or 6 months, yearly).
- Marking it done records what was found and plans the next one. It can open a ticket. Overdue ones stand out.

### M9 Tickets

**TKT-1 Open a ticket (M).** As a support agent, I want to log a request in under a minute.
- Client, site, product, type, priority, how it arrived, and when the client first contacted us.
- Missing details are allowed and marked "to confirm".
- "Came by" is phone, email, chat or internal; type is problem, request or planned work; priority is critical, high or normal.

**TKT-2 Cover check (M).** As a support agent, I want to know at once whether I may start.
- The result and its reason are shown. Changing the product checks again and keeps both answers.

**TKT-3 Queue (M).** As a support agent, I want my work in order of urgency.
- Views: mine, unassigned, waiting, all open, done, with an overdue count. Search covers number, client and text.

**TKT-4 Work a ticket (M).** As a support agent, I want one page with everything about the ticket.
- Status, owner, priority, history, client and site details, installed systems, earlier tickets.
- Statuses, close reasons and duplicates follow "The life of a ticket" in the architecture plan. The ticket opens full screen.

**TKT-5 Messages (M).** As a support agent, I want internal notes kept apart from what the client was told.
- The two look clearly different. "Copy reply" adds the ticket number, and I record when it was sent.
- They are two tabs, newest first: client conversation and team discussion. "Log what they said" records calls and chats.

**TKT-6 Attachments (L).** As a support agent, I want to attach files safely.
- Uses BASE-5, plus: DICOM is refused, and I confirm that patient details were removed.
- A manager can purge a file for good, including older versions.

**TKT-7 Notices (M).** As a support agent, I want to know when something needs me.
- New, assigned, mentioned, deadline near, deadline missed, answer due. An open screen updates by itself.

**TKT-8 Tickets inside Contracts (S).** As a contracts officer, I want to see and open tickets from the client page.
- The list shows only with ticket permission. A new ticket starts with the client filled in.

### M10 Deadlines and paid work

**SLA-1 Clocks (L).** As a support manager, I want deadlines measured fairly.
- Every row of the SLA table in the architecture plan is a test, including holidays, weekends and reopening.

**SLA-2 Pauses (S).** As a support agent, I want the clock to stop while we wait for the client.
- A reason is required. The history shows every pause.

**OPS-1 Remote sessions and time (M).** As a support agent, I want to record a session with its time and result.
- A running timer or typed times. The ticket shows the total.

**OPS-2 Install and upgrade tickets (S).** As a support agent, I want an upgrade to update the site's version.
- The ticket cannot close without a version record.

**OPS-3 Incidents (M).** As a support manager, I want a report for each critical incident, and one record for a fault that affects many clients.
- A critical ticket cannot close without its report. No client's report names another client.
- On screen a major incident is a "shared fault", with its own menu item. It starts from a ticket and can copy one message per client.

**PAY-1 On-demand price (L).** As a support agent, I want to price uncovered work and start when it is allowed.
- Price, client answer, billing request, payment, start. Extra hours need a new acceptance and get their own invoice.

**PAY-2 Trusted clients, waivers and critical starts (M).** As a support manager, I want exceptions controlled and visible.
- Trusted limits are per currency and hold when two jobs start together. Waivers need a reason.
- Work started before payment appears in one list with an owner and a date.
- After a reversed payment on started work, a manager chooses to continue or to pause, with a reason.

### M11 Support Desk go-live (deployment, after M7)

**LIVE-1 Checks first (M).** As the owner, I want everything proven before real tickets enter.
- Tests 13 to 18 and the go-live checklist pass. The team has a one-page guide, and the paper procedure exists.

**LIVE-2 Import (S).** As a support manager, I want current systems and open requests loaded.
- The preview has no errors, and I confirm a sample against the source.

**LIVE-3 Two-week trial (M).** As the support team, we want to use it beside today's method.
- Written down first: which of the two counts for deadlines, client replies and charges. By default today's method does, and **the new system sends no billing requests during the trial**.
- Every problem found is fixed or accepted by you.

**LIVE-4 Switch (S).** As the owner, I want the switch to be deliberate.
- Open tickets match on both sides, charges from the trial are billed once, and the old method is closed.

## 4. Later, not planned in detail

Email from the platform, upgrade planning, checklists, PDF site report, time reports, client portal, live chat, HRFlow's move to Vue. Each gets its own stories and design round.

## 5. Main risks

| Risk | What we do |
|---|---|
| Sign-in is the hardest part, and a mistake affects payroll | Built early (M2), standard library, own tests, security review before real data |
| Staff do not log tickets because it is extra work | TKT-1 must take under a minute; tested in the design phase and the M11 trial |
| SLA and billing rules turn out different in practice | You walk through real examples in the design phase, before any code |
| Nobody uses the apps for real until the end, so a wrong idea is found late | Checkpoints with your own examples; a support engineer joins from 9.1; both apps go live one after the other, not together |
| Problems of the real environment appear late | GitHub starts the whole test stack from its containers and checks it when the Support service changes; M4 and M7 test the real environment before any real data |
| Development harms production on the same PC | PREP-3, separate stack, resource limits |
| You become the bottleneck, with designs and demos at once | At most one of each waits for you |

## 6. Decisions

| # | Decision | Answer | Needed by |
|---|---|---|---|
| 1 | Order: Contracts, then installed systems, then tickets | Approved December 25, 2026 | Done |
| 2 | M0 beside the design phase | Approved December 25, 2026 | Done |
| 3 | Start coding (M1) while design continues? | Yes. M1 was coded while design continued | Done |
| 4 | Who is Support manager, and which support engineer will test? | Open. Default: you, plus one engineer | Design round 1 |
| 5 | Real SLA targets | Open. First version in design round 4 | M10 |
| 6 | Cloud cost | An estimate is prepared | Before M4 |
| 7 | Cloud region, domain and budget | Open | M7 |
