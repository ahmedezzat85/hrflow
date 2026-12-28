# Company platform: architecture plan

**Status:** Baseline approved by the owner, December 25, 2026. Updated December 27, 2026 with what the owner accepted in the design phase (D-078; [mock-ups](mocks/README.md)). The base (M1) is built and merged; nothing is deployed. Progress: [implementation-status.md](implementation-status.md).
**Last reviewed:** December 25, 2026. Corrected after a third external review; what was accepted, changed or refused is in [plan-review-response.md](plan-review-response.md).
**Where and how it runs** (same PC, old laptop, cloud, security, backups) is a separate document: [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md).
**What gets built, in which order:** [implementation-plan.md](implementation-plan.md). **Screens:** [ux-design-phase.md](ux-design-phase.md).

## 1. Decisions taken

| Topic | Decision |
|---|---|
| Shape | HRFlow becomes a platform with a home page of app cards |
| New apps | Support Contracts, and Support Desk (tickets, incidents, later live chat): two cards on the home page |
| Users | Staff only for now. Clients may sign in later |
| Services | Two: HRFlow, and one new service that runs both new apps. Each service has its own PostgreSQL database |
| Addresses | One hostname per service; pages and API share it (recommended, section 2) |
| Frontend | Vue 3 with TypeScript for new apps; HRFlow moves section by section |
| Contract billing | Annual support is prepaid and covers a **product at a site**. One payment can cover several sites and products. On-demand work is charged per request unless that product is covered there |
| Support work | Remote only: installs, upgrades and debugging in remote sessions. No on-site visits |
| Sign-in | Stays in HRFlow, company Google accounts only |
| Migrations | Run as a release step in every service, HRFlow included |
| Patient data | None in tickets, chats or attachments |
| Hosting | Built and tested on the current PC or an old laptop first; everything in the cloud later |

## 2. Architecture

One repository, two services that deploy independently, one PostgreSQL server holding one database per service. The new service is called **Support**. It runs two apps: Contracts, and Support Desk.

```mermaid
flowchart TB
  U[Staff browser] --> G[Gateway: one hostname per service]
  G --> H[HRFlow: home page, sign-in, HR, Finance]
  G --> D
  subgraph D[Support service: two apps]
    CL[clients module]
    C[contracts module] --> CL
    S[desk module] --> CL
    S -- cover and charges --> C
  end
  H --> HD[(hrflow db)]
  D --> DD[(support db)]
  H -- products, staff, access, invoice changes --> D
  D -- billing requests --> H
```

| Service | Module | Owns |
|---|---|---|
| hrflow (exists) | | Sign-in, users, roles, employees, customers, invoices, ledger, payroll |
| support (new) | clients | Clients and distributors, their sites and contacts, the products each client uses, and a copy of HRFlow's product list |
| support | contracts | The commercial side: agreements, entitlements, billing requests, SLA policies |
| support | desk | The technical side: tickets, incidents, SLA clocks, remote sessions, installed systems and versions, service history, later chat |

### Why one service for Contracts and Support

Draft 2 kept them apart. The owner agreed to merge them on December 23, 2026, because the split had a cost and no strong reason:

- They share the same clients, staff and daily work. Six of the eleven flows between apps were only between these two; they are now ordinary function calls.
- Opening a ticket, checking cover and creating a charge succeed or fail together. "Contracts is unreachable" no longer exists.
- No second copy of sites and contacts, and one less database, pipeline and deployment.

**The price:** they restart together, and a flaw in Support could reach contract data. Ticket text and files are therefore handled strictly (sections 4 and 7).

**HRFlow stays separate.** It holds payroll and bank data, runs as a single process and has a different frontend. Text and files from clients stay out of it.

**Staff see two apps.** Each has its own card, name, icon, menu and permissions, and a card shows only for people allowed to open it.

**Split them later only if** Support needs 24/7 uptime, another team takes one over, or one is sold separately. It would be a real project, but the module rules below keep it possible.

### Module rules inside the Support service

1. Each module has its own PostgreSQL schema and is the only one that reads or writes its tables. Others call its Python functions. An automated import check enforces this.
2. Calls go one way: the desk module calls contracts, and both call clients. When contracts must tell desk something ("work authorised"), it raises an in-process event in the same transaction. Where a Contracts screen shows tickets, the screen itself calls the Support Desk API.
3. Foreign keys between modules are allowed. Removing a few later is cheaper than living without them now.
4. One migration history for the service.

### Rules between services

1. **One owner per database.** Each service has its own database login that cannot connect to the other. No cross-database queries.
2. **Services talk only over versioned HTTP APIs** (`/internal/v1/...`) and events, even on the same machine. Addresses come from environment variables.
3. **References, not foreign keys, across services.** For example, the Support service stores a product's public id plus a local copy of its name.
4. **No shared state in process memory or on local disk.** Files go through a storage driver (local folder in development, object storage in the cloud); state goes to the database.
5. **Own migrations, image, tests and pipeline per service.** Each migration must work with the previous version of the code, so a release can be rolled back: add first, remove in a later release.
6. **Shared code is a small library** (`libs/platform_kit`; the plain name `platform` belongs to Python itself: sessions, token check, permission dependency, logging, outbox, storage). No business logic, no tables.
7. **Every record a service shares has a permanent public id** (UUID). HRFlow keeps its integer ids and gains a UUID beside them where a record is shared (staff, products). A client's UUID is made by the Support service.

### Sign-in across services

Today every HRFlow request looks up the session, user and roles in the HRFlow database, and session tokens use one shared secret (HS256). The Support service must do neither.

**Flow.** It follows the standard OAuth 2 authorization-code flow, using a maintained library, not our own invention.

1. The Support service, without a session, sends the browser to HRFlow with a random `state` and a PKCE challenge.
2. HRFlow signs the user in with Google if needed, then returns a one-time code. It returns codes only to addresses on a fixed list.
3. The Support service's backend exchanges the code for a token and a renewal credential. **Neither is sent to the browser.**
4. The Support service creates its own session row and gives the browser a random session id in a cookie.

**Rules**

| Topic | Rule |
|---|---|
| Cookie | Named `__Host-...`, `HttpOnly`, `Secure`, `SameSite=Lax`, never shared between hostnames |
| Token | Signed with a private key, checked with a public key that HRFlow publishes. Names one service; carries user id, name and that user's permissions in Contracts and Support Desk. HRFlow and Google do not accept it |
| Key change | Two public keys can be valid at once, so keys are replaced without signing people out |
| Lifetime | 1 hour (owner's choice). The backend renews it silently, and only while the HRFlow session is still valid |
| Idle limit | Work in Support must count as activity in HRFlow, and an open but unused screen must not. The Support service records the time of the last real user action; background refreshes are marked and do not count. Each renewal sends that time, and HRFlow uses the latest one for its idle limit |
| Fast removal | When a user is archived, loses a role or has a session ended, HRFlow saves `access.changed` in the outbox and **sends it at once**, right after the change is stored; the worker only retries. The Support service then ends or refreshes that session. If every attempt fails, 1 hour is the limit |
| Sign out | From Contracts or Support Desk: ends the session for both. "Sign out everywhere": ends the HRFlow session too |
| Service to service | Each service has its own identity, valid for named endpoints only. When a person caused the call, the log records both the service and the person |
| `/internal` | Never reachable through the gateway. A deployment test proves it |
| Permissions | Stay in HRFlow's code catalog, assigned on its Access page. Adding one needs an HRFlow release |

### Addresses, frontend and backend

**Recommended: one hostname per service. The pages and the API share it, and the path decides.**

| Address | Serves |
|---|---|
| `hrflow.domain.ai` | Home page, HR and Finance pages |
| `hrflow.domain.ai/api/...` | HRFlow API |
| `support.domain.ai/contracts` | Contracts pages |
| `support.domain.ai/desk` | Support Desk pages |
| `support.domain.ai/api/...` | API for both apps (`/api/contracts/...`, `/api/desk/...`) |
| `contracts.domain.ai` | Optional short address that redirects to `support.domain.ai/contracts` |
| `help.domain.ai` | **Reserved for the client portal** (phase 5), a separate small app with its own sign-in |

**Clients may still try `support.domain.ai`.** They reach the company sign-in page and can go no further. That page, or the refusal after it, should point them to `help.domain.ai` once the portal exists.

**How a page works:** the browser loads the pages from `support.domain.ai/desk`. The screen calls `/api/desk/tickets` on the same hostname, and the gateway sends that path to the backend. The browser sees one site. The frontend and backend stay separate code; only the address is shared. HRFlow production already works this way.

**Compared with a separate API hostname** (`support.` with `support-api.`, as in VPAX):

| | Same hostname (chosen) | Separate API hostname |
|---|---|---|
| Browser permission rules (CORS) | None needed | Must allow credentials between two hosts; a common source of mistakes |
| Session cookie | One host, strictest settings | Works, but the API must trust a second address |
| Company sign-in check at the front door | One sign-in covers pages and API | API calls can fail, because a background call cannot show a sign-in page |
| "Exactly my own origin" check | Simple | Needs an exception list |
| Frontend and backend versions | Released together | Can drift apart |
| Hostnames for two services | 2 | 4 |
| Deploying or scaling the frontend alone | Still possible by path | Possible |

A separate API hostname is a sound choice when many different clients use one API: mobile apps, partners, or several frontends over microservices. That may be why VPAX has it. Here each API has one frontend. If partners or a mobile app need access later, add `api.domain.ai` then, with tokens instead of cookies; nothing here has to change.

**Separate hostnames are not a full barrier.** Browsers treat `hrflow.`, `support.` and any other `domain.ai` subdomain, VPAX included, as the same site and still send cookies between them. So every service also must:

- Refuse any unsafe request (POST, PUT, PATCH, DELETE) whose `Origin` is not exactly its own. HRFlow has this check, but lets a request with no `Origin` through; the Support service refuses it.
- Never change data in a GET request, and never allow another hostname to read responses with credentials (no credentialed CORS).
- Refuse browser requests from another hostname to sensitive reads, using the `Sec-Fetch-Site` header.
- Set its own Content Security Policy.
- Have automated tests proving that a page on the Support service hostname cannot read or change HRFlow.

HRFlow has one GET that writes: a report in `be/finance/routers/reports.py` saves numbers for overseas transfers and translations. The effect is small; move it when that file is next changed.

**If HRFlow is down,** signed-in staff keep working for up to 1 hour; new sign-ins fail. Move sign-in to its own service only if that starts to interrupt support work, if support becomes 24/7, or if HRFlow is replaced.

HRFlow's own sign-in has five deferred gaps: [sign-in-security-fixes.md](sign-in-security-fixes.md).

### Messages between HRFlow and the Support service

There are two kinds, and both survive the other service being down:

| Kind | Example | If the other service is down |
|---|---|---|
| Command | "Create this draft invoice" | Saved, then retried until it is accepted or refused |
| Event | "Invoice 12 is now paid" | Saved, then delivered later |

No screen in the Support service waits for an answer from HRFlow, except at sign-in and the hourly token renewal.

**Commands and events are written to an outbox table in the same transaction as the change that caused them.** Without this, a crash between accepting an agreement and calling Finance would lose the invoice silently. A worker delivers them.

- **Envelope:** id, type, schema version, producer, time, record id, **record version**, correlation id.
- **Receiving:** the receiver stores the message id in the same transaction as its change, so a repeat does nothing. It ignores a record version older than the one it holds, so late messages cannot overwrite newer data.
- **Failure:** retries wait longer each time. After 24 hours, or when refused as invalid, the message is parked, an alert is raised, and staff can resend it from a screen.
- **Repair:** each owner has a "send me everything" endpoint. It fills a new service's local copies the first time and repairs them after a restore.
- **Cleanup:** delivered messages are deleted after 90 days.

| Flow | Kind | Until it arrives |
|---|---|---|
| Staff member or product added, renamed or archived: hrflow to support | Event | Local copy is used |
| Public holidays changed: hrflow to support, for SLA clocks | Event | Last known holidays are used |
| Access changed: hrflow to support | Event | Token expires within 1 hour |
| Billing request: support to hrflow, creates a draft invoice once Finance has matched the payer to a customer (only the first time for each payer) | Command, one invoice per billing request | Shown as "waiting for Finance" |
| Billing request refused by Finance, with a reason | Event | Same |
| Invoice sent, paid, reversed or voided: hrflow to support | Event with the current state | Last known state is shown |

**Daily check.** It compares billing requests and invoices between the two databases. Each mismatch appears in a list, owned by Finance, and stays there until resolved.

Each command and event has a contract test that runs in both pipelines.

### What HRFlow must change

- An outbox and worker (it has neither today).
- An internal "create draft invoice" endpoint. The current `Idempotency-Key` registry lives in memory for 24 hours, so it cannot be used. HRFlow keeps a permanent record of every billing request it received, unique by source and request id, with a link to its invoice. **A repeated request always returns the same answer, even if that invoice was voided since.** Only a person in Finance can replace a voided invoice, with a "reissue" action that links the new one to the same request.
- **Draft numbers.** HRFlow requires a unique invoice number even on a draft and never generates one. A draft from the Support service gets `DRAFT-<n>`, and sending is refused until Finance sets the official number.
- **Payer matching.** A billing request names who pays: the Support service's id, name, tax number and address. The first time, Finance picks the matching HRFlow customer or creates one, and HRFlow remembers it. Later requests for that payer go straight to a draft. Until it is matched the request waits, and no invoice exists.
- Service tokens and identities, new permissions, and UUIDs for products.
- The "send me everything" endpoint for staff, products, holidays and invoice states.
- The home page with app cards.
- Migrations moved out of container start into a release step.

### What this costs

- No single transaction between the Support service and HRFlow; hence the outbox, parked messages and daily check.
- Reports that mix support work with Finance data need an API or a reporting copy. Not built until a real report needs it. Contract and support data can be reported together directly.
- Two pipelines, two migration histories, more monitoring.

## 3. Data stores

| Data | Store | Why |
|---|---|---|
| Business records, messages, audit | PostgreSQL, one database per service | Transactions and foreign keys inside each service |
| Ticket search | PostgreSQL full-text and `pg_trgm` | Enough at this scale |
| Flexible fields | PostgreSQL `JSONB` | No document database needed |
| Background jobs, outbox | PostgreSQL tables | Avoids a queue server |
| Attachments | Storage driver: local folder, then object storage | The database keeps references only |
| Presence, live fan-out | Redis, only with live chat | Short-lived |

- **Why not MongoDB:** the records are closely linked and need rules and reports across them. PostgreSQL can itself refuse two active annual entitlements for the same product and site on overlapping dates, and HRFlow's models, migrations, backups and tests can be reused.
- **Restoring one service** leaves it behind the other. Steps: stop its worker, restore its database, ask the other service to resend everything, run the daily check, fix mismatches, restart the worker.
- **Testing:** the Support service is tested against PostgreSQL, not SQLite.

## 4. How agreements, tickets and payment link

**Principle:** Support decides *what is wrong and who fixes it*. Contracts decides *whether it is covered and who pays*. HRFlow Finance holds *the invoice and the money*.

Contracts and Support are modules of one service, so they share one client and site record. See "Clients, products and payers" below for what each app shows. Tickets belong to Support; Contracts has an "Open ticket" button and shows a client's tickets and service history.

### Three records instead of one

The first draft put the deal, the cover and the invoice in one agreement record. That fails when a site joins mid-year, a client pays in instalments, or on-demand work needs more hours. They are now separate:

| Record | Answers | How many per agreement |
|---|---|---|
| Agreement | What was agreed, with whom, for how much | 1 |
| Entitlement | Which product is covered at which site, why, for what work, from when to when | One per site, product and period. Some have no agreement: see "Why a product is covered" |
| Billing request | What Finance should invoice now | One or more: each instalment, added site or product, or extra hours |

| | Annual | On-demand |
|---|---|---|
| Covers | One or more products, at one or more sites, for a year | One ticket |
| Priced by | Amount per product and site, or one bulk amount | Hours or fixed price |
| Usual billing | One request, with a line per product and site | One request, plus one per approved extension |
| Ends | On the end date | When the ticket closes |

**Agreement status** says where the deal stands: `proposed -> agreed -> active -> ended`, or `lost` / `cancelled`.

**Entitlement status** says whether one product at one site is covered: `waiting -> active -> ended`, or `cancelled`. Lines in one agreement can start and end on different dates, so cover is always read from the entitlement, never from the agreement. An agreement ends when its last entitlement ends, and renewal reminders follow each entitlement's end date.

**Billing is shown as two facts,** copied from Finance: the invoice (`none`, `draft`, `sent`, `void`) and its settlement (`unpaid`, `part paid`, `paid`). Tax withheld by the client counts as settled in Finance.

Rules:

- An agreement and the entitlements it was sold with become `active` when the agreed amount is fully paid, or when a manager releases it early with a reason. Instalment contracts always start by early release. After that, instalments do not switch cover on or off; an overdue one alerts a manager.
- **A product is covered at a site when there is an active entitlement for that product and site, and today is inside its dates.** The database refuses two overlapping entitlements for the same product and site when neither is cancelled and both are standing cover (annual, free first year, cloud subscription or free by our decision). Grace and on-demand work are not standing cover.
- **One site can have several contracts,** each with its own products, dates, price, included work and SLA. They renew separately.
- **A contract for "everything at this site"** is entered by ticking all its products. Each becomes its own entitlement. A product installed later is not covered until someone adds it; the system reminds them when the installation is recorded.
- **One product list, owned by HRFlow.** Its catalogue already classifies invoice lines, so the Support service receives a copy and adds two settings to each product: "we support this", and "invoice its support as" (another catalogue item if needed, otherwise the same one).
- **Cover is for the product, not each installation.** Test and production copies of one product at a site share the same cover.
- **A site or product added later** gets its own billing request and entitlement. It is covered once that request is paid or a manager releases it; the rest of the agreement is not affected.
- **Paid after the start date:** the agreed dates do not move. Cover runs from the day of payment, or of early release, to the agreed end date (D-084).
- **A contract is one year unless staff change its end date,** for example to align several contracts (D-084).
- **Renewal** starts the day after the old entitlement ends, even if it is paid late, so the anniversary never moves.
- **Grace** is a temporary entitlement of up to 30 days, created by a manager. It may be given before cover ends. The renewal replaces it, and the grace days are inside the renewed year, not extra.
- If a payment is reversed, cover continues and a manager is alerted. The system never cuts off a client by itself.
- **Bulk price:** if one amount covers several sites or products, the split per line is stored when the deal is agreed, so removing one or reporting on it needs no guessing. Rounding differences go to the last line.
- Cancelling after payment ends cover on a chosen date. Finance records any refund. There is no credit note document for now (owner's decision); refunds are recorded in HRFlow as today.
- The Support service sends Finance the payer, lines, currency and period. Finance sets the invoice number, tax and dates.
- Money is stored as exact decimals with its currency, never as floating point.

### Why a product is covered

A client can have a cloud product, a second product under annual support and a third with nothing. So cover belongs to **each product at a site, never to the client as a whole** (D-083).

| Reason | Agreement | Billing request | Set by |
|---|---|---|---|
| Annual support | Yes | Yes | The contract and its payment |
| On-demand work | Yes, for one ticket | Yes | The accepted price and its payment |
| Free first year | No | No | Contracts staff |
| Cloud subscription: support is included | No | No | A manager |
| Free, by our decision | No | No | A manager, with a reason |
| Grace | The one that ended | No | A manager |

- The client's page shows one line per product and site: bought through, covered by, until. The cover on it is **read from the entitlements, never typed**, so it cannot disagree with the contracts.
- Cloud and free cover can have no end date. If a date is given, it appears in Renewals 60 days before. The system does not know when a cloud subscription ends, so a manager enters it.
- **A cloud product at a new client:** a product can be marked "support is included in the subscription" in Supported products. Its cover then starts as "to confirm": work starts at once, and a manager confirms the subscription by the next working day.

### Distributors and the free first year

Most clients buy through a distributor; direct sales are rare. Newly bought products get one year of free support.

- The hospital or clinic is the **client**. **Each product it uses** records who it was **bought through** (a distributor, "direct from us" or "not set") and, optionally, when it was installed. One client can buy one product through a distributor and another directly.
- A contract or charge records who it is **billed to**. It is filled with the distributor of its products and can be changed to the client. If the products came through different distributors, staff choose. A distributor becomes a customer in HRFlow only when it is first billed.
- **Free first year:** cover without a billing request. The client's page and the cover answer say "free first year until ...". It appears in Renewals 60 days before it ends, so a yearly contract can be offered.
- The distributor pays by default. The free year starts on the installation date and is given for each newly bought product, not once per client. A cloud product gets none, because its support is included (D-084).

### Payments

Contracts are paid by direct bank transfer or through a Stripe payment link. Finance may add the link to the invoice. Paid status is set by hand when the money arrives; a Stripe fee is recorded separately, so the client does not look short. Automatic status from Stripe comes later.

### When a ticket is opened

Four separate facts sit on the ticket. Mixing them is what makes "started but not yet paid" confusing.

| Fact | Values |
|---|---|
| Coverage | covered, not covered, to confirm |
| Work authorisation | waiting, authorised, refused |
| Authorised because | covered (with the reason, such as "cloud subscription"), paid, early release, trusted client, critical, waived, coverage to confirm |
| Billing | not needed, to be priced, requested, settled |

1. Staff pick the client and product. The site is asked only when the client has several. Staff also record **who contacted us**: a person at the client or at its distributor. The ticket belongs to the client in both cases. The system checks: is this product covered at this site today, for this kind of work? The SLA comes from the contract that covers it.
2. **Covered:** authorised at once.
3. **Not covered:** staff offer paid hours for this ticket, or annual support. The client accepts one, Contracts creates the agreement and billing request, and payment authorises the work. If the client declines, the ticket closes as "declined".
4. **To confirm** (the client, site or product is not known yet): work can start, so a covered client is not delayed by missing details. The default SLA applies until it is confirmed.

**Paying before one hour of work can take days.** So a manager can mark a client as **trusted**, with a money limit (accepted by the owner). On-demand work for that client starts on acceptance and is invoiced afterwards, as long as the unpaid total, including the new job, stays within the limit. The limit is set per currency, and amounts are never converted. Accepting a job **reserves** its amount while the client's credit row is locked, so two jobs accepted at the same moment cannot both use the last of the limit. The reservation is released when the job is paid, cancelled or waived. Above it, the client pays first or a manager releases that job early. New clients still pay first.

**Critical incident on an uncovered product:** the agent on duty starts at once and it is charged afterwards.

**Work started before payment or confirmation is always tracked.** Each case has a reason, an owner and a settle-by date (next working day for "to confirm", 7 days for the rest). Overdue ones go to the Support Manager, and one screen lists all released work still unpaid.

- Coverage is judged for the day the client first contacted us. Every answer is stored as a **coverage decision**: the question, the result, the entitlement used, when, and by whom or by which rule. The ticket points to the latest one. Buying a contract later does not make an old ticket free unless a manager waives it. **One exception:** annual support that was offered on a ticket and accepted authorises that ticket once it is paid or released early.
- **If the fault turns out to be in another product,** staff change the product on the ticket and cover is checked again for the same day. The old and new decisions stay in the history.
- **One product per ticket.** Work on a second product gets its own linked ticket, because its cover may differ.
- Waivers and early releases are logged with a reason.
- If a payment for on-demand work is reversed after the work started, a manager decides: continue and follow the money, or pause until paid. A reason is required.

### The life of a ticket

| Status | Meaning |
|---|---|
| New | Nobody owns it |
| Open | It is our move. Taking a ticket accepts it |
| Waiting | For the client's reply, a price or payment, or remote access |
| Resolved | Fixed; the client can still object. Closes by itself after 3 working days; a client reply reopens it |
| Closed | Finished. It is not reopened; new trouble gets a linked ticket |

- There is no status menu: **Take it**, **Wait**, **Resolve** and **Close** set the status.
- Waiting on a software or scanner vendor stays Open, and the deadline keeps running.
- **Close reasons:** solved, duplicate, client declined, not our work, no answer, cancelled. Any engineer may close as "not our work"; the manager sees the reason. A duplicate links to the first ticket of the same client; the same fault at different clients is a shared fault.
- **Set when logging:** came by (phone, email, chat including WhatsApp, internal), type (problem, request, planned work), priority (critical: the hospital cannot work; high: work is slowed; normal: the rest).
- The thread has two parts: the **client conversation** (messages in and out, and system lines) and the **team discussion**, never seen by the client, where "@name" notifies a colleague. Entries are not edited after saving.
- Left out on purpose: custom workflows, sprints, story points, tags, many custom fields, and separate "in progress" or "on hold" statuses.

### SLA clocks

| Situation | First response | Resolution |
|---|---|---|
| Client contacts us | Starts at that time, even if the ticket is typed in later | Not started |
| Work is authorised | No effect | Starts |
| Outside support hours | Paused | Paused |
| Waiting for the client, or for remote access | Runs | Paused; the reason is recorded |
| Priority or product changed | New target, counted from the first contact | New target, counted from the authorisation, minus paused time. Old targets stay in the history |
| Ticket reopened | Not restarted | Continues from the time already used |

- A ticket stores three times: first contact (typed by staff, never in the future), ticket created, and work authorised.
- Hours are counted on a named calendar with a time zone. Each site has a time zone; the default is Cairo.
- A later change to holidays or policy does not change closed tickets. A ticket keeps a copy of the targets it was opened under.
- Holidays come from HRFlow.
- Critical incidents follow the same support hours until the owner decides on 24/7 cover.

### How requests arrive and replies leave

Staff-only access means clients cannot open tickets themselves, and email from the platform is on hold. So for phase 3:

- Clients keep calling, emailing or messaging as today. Staff open the ticket and record how it arrived.
- Replies and prices are sent from the normal support mailbox. Staff record on the ticket what was sent and when, because this proves the first response time and the client's acceptance of a price.
- The ticket has a "copy reply" button with the ticket number in the subject.

This is extra typing. Sending from the platform is the first improvement after phase 3, if the feasibility check in the separate email plan (on hold) passes. Turning incoming email into tickets comes later.

**Notices to staff are in-app only until then:** new ticket, assignment, a deadline getting close or missed, renewals due, work to settle. The weak point is that nobody sees them with the browser closed, so someone must be watching the Support Desk screen during support hours.

### Service records for every site

Installed systems and history belong to Support, because the engineer doing the work updates them.

| Record | Holds |
|---|---|
| Site system | One per installation: product, environment (production, test), server details, how to connect, last checked date. A site can have several |
| Version record | Install, upgrade, rollback, version found on inspection, imported starting point, or correction; from and to version; when it happened, when it was recorded, who; result and notes |
| Configuration change | What changed and why |
| Remote session | Engineer, client contact, tool, start and end time, summary |
| Incident report | Impact, timeline, cause, fix, dates, follow-up actions |
| Follow-up | A planned check on a site or one of its products: who, when, how often, and what was found |

Rules:

- **Every piece of work has a ticket**, including planned installs and upgrades.
- **The current version is never typed in.** It is calculated from version records. "Found on inspection" and "correction" exist because clients sometimes change things without us; both need a note.
- An install or upgrade ticket cannot close without a version record. A critical incident cannot close without an incident report.
- **Major incident** (called **shared fault** on screen): one fault can affect many clients. A major incident links many tickets, and each client's ticket keeps its own SLA. It is the only record without a single `client_id`, and one client's report never names another.
- Time spent is the total of the session times, plus manual entries.
- Versions are picked from a product release list, so "which sites are still on version X?" is a simple report.
- A release can be marked "known fault" or "no longer supported". The newest release is the current one, and sites are compared with it.
- A follow-up can repeat monthly, every 3 or 6 months or yearly; the next one is planned when it is marked done. It can open a ticket.
- Each site has one timeline, exportable to PDF for the client.
- Past work can be entered with its real date and is marked as imported. Imports show a preview with errors before anything is saved.
- Records are kept for former clients. Closed records are corrected by an added note. A client is never deleted, only archived with its history.
- A site sold to another client keeps its history; the change of owner is dated, and the new owner's reports start from that date.

**Connection details are sensitive.** Server addresses and access notes are a map into client hospitals. They need their own permission, are hidden until clicked, and each view is logged. No passwords or access codes are stored; the system records where the credential is kept.

### Attachments

- Limits on size and type, checked from the file's content. DICOM files are refused.
- The uploader confirms that patient details were removed. Remote screens can show them, so screenshots must be cropped or blanked first.
- Files are scanned for malware before anyone else can open them, and are always downloaded through the app after a permission check.
- **Real deletion:** if patient data gets in, a manager's "purge" removes the file, every stored version and its previews, and logs who did it and why, but not the content. Copies in backups disappear when those backups expire; the backup period is the honest answer to "is it gone?".

### Sales negotiation

The system records the deal, not the conversation. A `proposed` agreement holds only client, sites, products, expected amount, owner, next follow-up date and the signed file.

Rule: **no active entitlement in the system, no coverage,** and annual support needs an active agreement. This makes staff enter every deal without turning the app into a CRM. Sixty days before an entitlement ends, a renewal is prepared for that product and site. Items of one client that end close together can be grouped into one `proposed` agreement. An entitlement is renewed at most once.

### Clients, products and payers

"Customer" means two things, and they are kept apart (D-083):

| | Client | Customer (payer) |
|---|---|---|
| Meaning | Who we serve, or who sold our product to them | Who we send an invoice to |
| Owned by | The Support service | HRFlow Finance |
| Holds | Name, sites, contacts, products used, bought through | Legal name, tax details, billing address, invoices |

- **One client list in the Support service** for hospitals, clinics and distributors. Nobody chooses a type: a company is a distributor when a product was bought through it, or when staff added it as one.
- **No copying between the two lists.** A customer added in Finance for an invoice does not appear in Contracts or Support Desk. A client who is never billed does not appear in Finance.
- **They meet at the first invoice.** Finance matches the payer to a customer once (section 3, "Payer matching"). Several clients may share one payer, such as their distributor.

**Each app opens on its own work:**

| App | Shows by default | Others are found by |
|---|---|---|
| Contracts | Clients with a contract or a proposed deal | Search, for example when starting a contract |
| Support Desk | Tickets. There is no client list to go through | One search box: name, Arabic name or phone, recent clients first |
| Finance | Its own customers | Search in the invoice form, recent customers first |

**Adding a client needs only a name.** It is added from the search box and can be used at once, with no form to fill in and no wait for Finance. Its first site is created by itself, and the site is shown only when there is a second one.

**Duplicates** are the price of fast adding. Similar names appear while typing, as a hint that never blocks. If a duplicate slips through, a manager moves its records to the right client (CON-12). HRFlow cannot merge duplicate customers today, and this plan does not add it.

**The owner's three examples.** They are one kind of ticket with a different answer to "is this product covered?", and every milestone is checked against them:

| | 1. Annual support | 2. Not covered | 3. Cloud |
|---|---|---|---|
| Who has the problem | The client | The client | The client |
| Who contacted us | The client | The client | The client or its distributor |
| Covered? | Yes, annual support | No | Yes, cloud subscription |
| Next | Work starts | Offer paid hours or annual support; work starts after payment | Work starts; nothing to pay |

## 5. Who can do what

First version, for staff. The backend enforces every line.

| Role | Can | Cannot |
|---|---|---|
| Support agent | Open and work tickets, record sessions and versions, start critical work, price extra work on a ticket and ask for its invoice. Everything the contracts officer can do | Waive charges, release early, edit invoices |
| Support manager | All of the above; waive, release early, set trusted clients and grace, view the unpaid list, purge files | Edit invoices |
| Contracts officer (for someone who does not work on tickets) | Sites, contacts, product support settings, agreements, billing requests | Waive charges, edit invoices |
| Finance | Complete and send invoices, record payments (in HRFlow) | Edit tickets |
| Viewer | Read tickets and agreements | See connection details |

- **Support staff work in both apps,** Contracts and Support Desk. The two apps keep the menus clean and organized; they do not hide one side from the other. What a person may do still depends on their permissions (D-079).
- Any manager action that costs money (waiver, early release, trusted limit) is logged and appears in a monthly list.
- The Support service receives only a staff member's id, name, company email and active state. Never salary, bank or HR data.
- Audit rows can only be added: the service's database login has no right to change or delete them. They keep old values for money, dates and statuses, but never the text of tickets, messages or connection details, because a mistake there would be kept forever.

## 6. Core data model (first pass)

- **clients:** `client` (hospitals, clinics and distributors), `client_site` (with time zone), `client_contact`, `client_product` (client, site, product, bought through, installation date), `product_ref` (copy from HRFlow) and `product_setting` (the support settings).
- **contracts:** `agreement`, `agreement_line` (site, product and amount), `entitlement` (site, product, reason, optional agreement, work included, dates, status), `coverage_decision`, `client_credit` (limit per currency), `credit_reservation`, `billing_request`, `billing_request_line`, `invoice_ref` (state copied from Finance), `sla_policy`, `sla_target`, `business_calendar`.
- **desk:** `ticket` (client, site, product, and who contacted us), `ticket_message` (public or internal), `attachment`, `ticket_event`, `sla_clock` and its pauses, `product_release`, `site_system`, `version_record`, `configuration_change`, `remote_session`, `site_follow_up`, `time_entry`, `incident_report`, `major_incident`, `checklist_template`, later `conversation`.
- **shared by the service:** `staff_ref`, `app_session`, `outbox`, `inbox`, `audit_log`.

Choices that are cheap now and costly later:

- Every client-related row carries `client_id`, except `major_incident`. A ticket may stay without a client or product only while it is "to confirm", and cannot close like that. A ticket under a cloud subscription also needs "bought through" answered (a distributor or direct) before it closes.
- Every message is marked public or internal, even while only staff use it.
- Times are stored in UTC. Contract dates are plain dates; the end date is included.
- Editable records carry a version number, so two people editing the same record get a warning, not a silent overwrite.
- Each app has its own readable numbers (`AGR-2027-0001`, `SUP-2027-0001`).
- Background jobs take a lease, so two workers never run the same job.
- Ticket text and file contents are never written to logs.

## 7. Frontend

- **A client's page and the Distributors page are shared by both apps,** over the same records. Contracts has a "Directory" group in its menu. Support Desk opens a client from a ticket or from its search box, so its menu stays short. Money and contract actions show only to people with that permission.
- **Apps are switched from a strip on the left,** which HRFlow's pages get too. The home page is used only to choose an app.
- **Settings for both apps are one place:** products and versions, SLA and support hours, trusted clients. Users and roles stay on HRFlow's Access page.
- A ticket opens full screen, with a way back to the list it came from and to the next and previous ticket.
- The home page is served by HRFlow. Contracts and Support are one Vue project with two entry pages, so each loads only its own screens and both share components. Shared tokens, components and shell move to `fe/shared/`.
- **Framework:** Vue 3, TypeScript, Vite, Vue Router, Pinia, and an API client generated from the FastAPI OpenAPI schema. `AGENTS.md` allows this in `support/fe` only (PREP-1, done).
- **Styling:** Tailwind in the new apps, with its theme mapped to `tokens.css` and its default palette turned off. Repeated UI is a Vue component, not a copied class list.
- Ticket text is untrusted. Vue escapes it by default; `v-html` is banned by lint.
- English first; all text in translation files and layout direction-neutral, so Arabic can be added.

### Moving HRFlow to Vue (later, optional)

Measured December 22, 2026: 35,138 lines of screen JavaScript, 10,986 of API client and mock code, 10,771 of HTML partials, 16,203 of CSS, 30 page sections, 948 inline event handlers, 825 Playwright tests with about 5,300 ID selectors.

- Move one section at a time, never a full rewrite. Order: employee portal, HR, Finance, payroll last.
- Keep the API client, mock mode and element IDs, so the backend and the existing tests keep working.
- New HRFlow sections are built in Vue once phase 1 is done.

## 8. Phases

Phases say **what** is built. Where it runs (PC, laptop, cloud) is in the [deployment plan](deployment-and-cloud-plan.md): all phases are built and tested on local machines with made-up data first, and real client data waits for its go-live checklist.

| # | Phase | Milestones | Done when |
|---|---|---|---|
| 1 | Platform base: the Support service, sign-in with permissions, messages, home page, clients and sites | M1 to M3 | Staff sign in once and open both apps from the home page on the test stack; stopping either service loses no message |
| 2 | Contracts: agreements, cover, renewals, SLA policies, import, billing through Finance | M5, M6 | A renewal, a mid-year site, an instalment plan and a site with two contracts each go from deal to paid invoice |
| 3a | Site systems and version records | M8 | Every supported site shows its products, their current versions, and whether each is covered |
| 3b | Tickets, cover checks, SLA clocks, sessions, incidents, on-demand charging | M9, M10 | One covered, one on-demand and one critical request are completed end to end |
| | **Deployment, after all development (D-081)**: laptop test, cloud move, Contracts go-live, then Support Desk go-live | M4, M7, M11 | HRFlow, Contracts and Support Desk run in the cloud with real data, and the team works from them every day |
| | **UI enhancements** in HRFlow and both apps | M12 | Every screen passes the contrast test in light and in all three dark themes |
| 4 | Email from the platform, upgrade planning, checklists, PDF site report, time reports | Later | One product release is rolled out to all its sites from the system |
| 5 | Client portal | Later | Separate security review passed |
| 6 | Live chat, if clients use the portal and ask for it | Later | Someone is on duty to answer |

The milestones and their user stories are in [implementation-plan.md](implementation-plan.md). Feature work starts only after its screens are agreed ([ux-design-phase.md](ux-design-phase.md)).

- **Phases 1 to 3b are built and checked on the test stack first; deployment comes after them (D-081).** Real contracts and versions are imported only then. Later phases are built locally and then released.
- **3a comes before tickets** because knowing what is installed where is useful on its own and needs little else. It can start alongside phase 2 if you want results sooner.
- **Client portal:** client contacts get their own identity and session, never a row in `users` or a staff role, and every query is limited to their `client_id`.
- **Internal staff chat:** use Google Chat instead of building one.

### Tests that must pass before real use

Each go-live needs only the tests for what it switches on, plus all earlier ones.

**Contracts go-live (M7)**

1. The Support service crashes right after an agreement is accepted: one draft invoice still appears, never two.
2. The same message arrives twice, and an old one arrives late: nothing changes. This holds even if the invoice was voided in between.
3. HRFlow is down: signed-in staff can still work on agreements and request an invoice, which arrives once HRFlow is back.
4. A site or product joins mid-year and a client pays in instalments: each has its own invoice.
5. A renewal is paid late after grace: the anniversary does not move and no days are counted twice.
6. A payment is reversed: a manager is alerted and cover continues.
7. A user is archived: the Support service refuses them within a minute, or within 1 hour if every message fails.
8. A page on the Support service hostname cannot read or change HRFlow.
9. A token for the Support service is refused by HRFlow, and a user without Contracts permissions is refused by the Contracts API.
10. `/internal` cannot be reached from outside.
11. A user working only in Support is not signed out for being idle in HRFlow; an unused open screen is.
12. One service's database is restored from yesterday: after the repair steps, the daily check is clean.

**Support Desk go-live (M11)**

13. A site has a contract for product A only: a ticket for A is covered, one for B is chargeable, and changing the ticket from A to B checks cover again.
14. Two jobs for a trusted client are accepted at the same moment and only one fits the limit: only one starts.
15. Extra hours are sold on an on-demand job: they get their own invoice.
16. A ticket is typed in three hours after the client called: the first-response time counts from the call.
17. A user without the permission cannot see connection details, prices or another role's actions through the API.
18. A DICOM file and a renamed program are refused; a purged file cannot be opened.
19. The owner's example 1: a client with annual support opens a ticket for that product, and work may start at once.
20. Example 2: a new client without cover is added by name only and gets a ticket. Work is refused until the accepted offer is paid, once with paid hours and once with annual support.
21. Example 3: a distributor reports a problem for its cloud client. The ticket belongs to the client, shows "cloud subscription", and creates no billing request.
22. One client has a cloud product, a product under annual support and one without cover: each ticket gets the right answer.

## 9. Rules and defaults

**Accepted by the owner (December 23, 2026):**

- One default SLA policy; a contract can override it.
- Instalments are allowed; a manager releases the contract early.
- Between expiry and renewal: 30 days' grace, only if a manager turns it on.
- Critical incident on an uncovered product: work first, charge afterwards.
- One site can have separate contracts for different products.
- No formal complaint or safety-reporting procedure is needed, so tickets have no special flag for it.
- No credit note document for now.
- On-demand job over the hours sold: stop and ask the client before charging more.
- A trusted client may start on-demand work before paying, up to a money limit that a Support Manager sets for that client.
- Only Support Managers waive charges or release early, except the critical incident and trusted client rules.

**Working defaults, used until the owner decides:**

| Topic | Default |
|---|---|
| Support hours | Sunday to Thursday, 09:00 to 17:00 Cairo time, HRFlow holidays excluded |
| SLA targets | Placeholders per priority, marked "not confirmed". Internal guidance only |
| Work included in annual support | Upgrades and issue debugging. New installs are chargeable unless the agreement includes them |
| A cloud product at a new client | Work starts as "to confirm"; a manager confirms the subscription by the next working day |
| Existing contracts and versions | Imported from a spreadsheet template, one row per site and product |
| Volume | Up to a few hundred sites |

**Open questions from the design phase.** Each has a default, used until the owner decides. Budget and region are in the [deployment plan](deployment-and-cloud-plan.md).

| Question | Default | Needed by |
|---|---|---|
| Instalments: one request per part (as above), or part payments on one invoice (simpler, proposed)? | One request per part | M6 |
| After Finance refuses a request, "send again" needs a new request, because a repeated one returns the same answer | A new request linked to the refused one (proposed) | M6 |
| Who fills in a new payer's billing details? | The accountant, when matching the payer to a customer | M6 |
| How does the home page, served by HRFlow, learn what waits in Contracts and Support Desk? | HRFlow's backend asks Support, with a short timeout; if that fails the card says it cannot check (proposed) | The first story that creates Contracts or Support work |
