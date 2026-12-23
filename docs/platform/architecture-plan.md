# Company platform: architecture plan

**Status:** Draft for owner review. Nothing here is built yet.
**Last reviewed:** December 23, 2026

## 1. Decisions taken

| Topic | Decision |
|---|---|
| Shape | HRFlow becomes a platform with a home page of app cards |
| New apps | Support Contracts, and Support Desk (tickets, incidents, live chat) |
| Users | Staff only for now. Clients may sign in later |
| Hosting | Everything moves to the cloud, HRFlow included |
| Independence | Each new app has its own service and its own database from the start, so it can move to Cloud Run or its own server without refactoring |
| Frontend | Vue 3 with TypeScript for new apps; HRFlow moves section by section |
| Databases | PostgreSQL. Contracts and Support each have their own database |
| Contract billing | Annual support is prepaid, for one site or several in one payment. On-demand work is charged per request unless the site is covered |
| Support work | Remote only: installs, upgrades and debugging in remote sessions. No on-site visits |
| Sign-in | Stays in HRFlow, the main app |
| Migrations | Schema migrations run as a release step in every app, HRFlow included |
| Patient data | None in tickets, chats or attachments. The UI says so and staff can delete attachments |

## 2. Architecture

One repository, three independently deployable apps, one PostgreSQL server holding one database per app.

```mermaid
flowchart TB
  U[Staff browser] --> G[Gateway: one subdomain per app]
  G --> H[hrflow: sign-in, HR, Finance]
  G --> C[contracts]
  G --> S[support]
  H --> HD[(hrflow db)]
  C --> CD[(contracts db)]
  S --> SD[(support db)]
  C -- draft invoices --> H
  H -- customers, staff, payment changes --> C
  H -- customers, staff --> S
  S -- coverage check, chargeable request --> C
  C -- sites, contacts, work released --> S
  S -- service history --> C
```

| App | Database | Owns |
|---|---|---|
| hrflow (exists) | `hrflow` | Sign-in, users, roles, employees, customers, invoices, ledger, payroll |
| contracts (new) | `contracts` | The commercial side: contacts, sites, agreements, coverage, SLA policies |
| support (new) | `support` | The technical side: tickets, incidents, SLA clocks, remote sessions, each site's installed systems and versions, service history, later chat |

HR and Finance stay together. Payroll is built on employee records (Finance has 4 foreign keys to `employees`), and splitting them brings no benefit today.

### Rules that keep an app movable

1. **One owner per database.** Each app has its own database login that cannot connect to the others. No cross-database queries.
2. **Apps talk only over versioned HTTP APIs** (`/internal/v1/...`) and events, even on the same machine. Addresses come from environment variables.
3. **References, not foreign keys, across apps.** Contracts stores `customer_id` plus a local copy of the name, refreshed by events.
4. **No shared state in process memory or on local disk.** Files go to object storage, state to the database.
5. **Own migrations, image, tests and pipeline per app.** Migrations run as a release step (back up, migrate, deploy), not at container start. Each migration must work with the previous version of the code, so a release can be rolled back. HRFlow moves to this too.
6. **Shared code is a small library** (`libs/platform`: token check, permission dependency, logging, outbox, storage). It holds no business logic and no tables of other apps.

### Sign-in across apps

Today every HRFlow request looks up the session, user and roles in the HRFlow database, and session tokens use one shared secret (HS256). New apps must do neither.

- **One subdomain per app** (for example `hrflow.`, `contracts.`, `support.`), not paths on one domain. Pages on one domain can call each other's APIs with the user's cookie, so a script injected through a ticket could reach payroll. Separate subdomains let the browser and HRFlow's existing cross-site check block that.
- **Staff sign-in:** an app without a session sends the browser to HRFlow. HRFlow signs the user in with Google if needed, then returns a one-time code. The app's backend exchanges it for a token and keeps it in its own `HttpOnly` cookie, valid for that subdomain only.
- **Token:** signed with a private key; apps check it with the public key. It names one app and carries the user id, name and that user's permissions in that app. No other app, HRFlow or Google accepts it.
- **Lifetime: 1 hour**, renewed silently by the app's backend while the HRFlow session is valid. Users notice nothing.
- **Fast removal:** when a user is archived, loses a role or has a session ended, HRFlow sends an `access.changed` event and apps refuse that user's older tokens. If the event is delayed, the 1-hour expiry is the backstop.
- **Writes** also check the `Origin` header, because cookies are sent automatically.
- **App to app:** each app has its own service identity and signs its calls. An app may call only the endpoints it needs. `/internal` is never reachable through the gateway.
- **Permissions** for all apps stay in HRFlow's code catalog and are assigned on its existing Access page. Adding a permission therefore needs an HRFlow release.
- **Known trade-offs:** access changes normally reach other apps in seconds, and within 1 hour at worst. If HRFlow is down, signed-in staff keep working until their token expires, up to 1 hour; new sign-ins fail.
- **Sign-in stays in HRFlow.** Move it to its own service only if HRFlow downtime starts to interrupt support work, if support becomes 24/7, or if HRFlow is sold or replaced. The client portal is not a reason, because clients get a separate identity. To keep the move cheap, other apps know only the token format, the public key and a sign-in URL.

### Events

An app writes an event to an outbox table in the same transaction as the change. A worker delivers it over HTTP and retries until accepted. Receivers ignore events they have already processed. Pub/Sub can replace the delivery step later.

| Flow | How | If the other app is down |
|---|---|---|
| Customer or staff member added, renamed or archived: hrflow to contracts, support | Event | Delivered later; the local copy is used |
| User archived, role changed or session ended: hrflow to contracts, support | Event | Old token expires within 1 hour |
| Site or contact added or changed: contracts to support | Event | Delivered later; the local copy is used |
| Ticket opened: support asks contracts for coverage and SLA | API call; the result is copied onto the ticket | Ticket still opens, marked "to confirm", and work can start |
| Chargeable request: support to contracts, creates an on-demand agreement | API call, ticket id as idempotency key | Retried; one agreement per ticket |
| Agreement accepted: contracts to hrflow, creates a draft invoice | API call, agreement id stored on the invoice with a unique rule | Retried; one invoice only |
| Payment recorded or reversed, invoice voided: hrflow to contracts | Event with the invoice's current state | Delivered later |
| Work released or cancelled: contracts to support | Event | Delivered later |
| Ticket closed, with time spent: support to contracts | Event | Delivered later; information only for annual agreements |
| Customer page in contracts shows the service history from support | API call, nothing stored | That panel says it is unavailable; the rest works |

Every call and event carries a correlation id that appears in all logs. An alert fires when an event has not been delivered for 15 minutes. Each API and event has a contract test that runs in both apps' pipelines.

### What HRFlow must change

- An outbox and worker (it has neither today).
- An internal "create draft invoice" endpoint. It cannot use the current `Idempotency-Key` registry, which lives in memory for 24 hours and is lost on restart. The agreement id is stored on the invoice with a unique rule instead.
- A customer request path: staff in Contracts often lack `finance.customer.write`, so a new client is created as "needs Finance review", and Finance completes its tax and billing details before the first invoice is sent.
- App tokens, service identities and the new permissions.

### Sign-in improvements in HRFlow

Reviewed December 23, 2026: the base is sound, with five gaps to close. They are deferred and described in [sign-in-security-fixes.md](sign-in-security-fixes.md). Fixes 1 to 3 must be done before the cloud move (phase 0), and 4 and 5 before the first new app goes live.

### What this costs

- No database-enforced links between apps, and no single transaction across them. A daily check compares references, agreements and invoices and reports mismatches.
- Reports across apps need an API or a reporting copy, not a join.
- More to run: three pipelines, three migration histories, more monitoring.

## 3. Data stores

| Data | Store | Why |
|---|---|---|
| Business records, chat messages, audit | PostgreSQL, one database per app | Transactions and foreign keys inside each app |
| Ticket search | PostgreSQL full-text and `pg_trgm` | Enough at this scale |
| Flexible fields | PostgreSQL `JSONB` | No document database needed |
| Background jobs | PostgreSQL table | Avoids a queue server at first |
| Attachments and documents | Object storage | New `StorageClient` driver; the database keeps references |
| Presence, typing, live fan-out | Redis, added with live chat | Short-lived only |

**One server, several databases:** isolation comes from separate databases and logins. Moving one to its own server later is a dump, a restore and a new connection string.

**Why PostgreSQL and not MongoDB:** both would work. PostgreSQL can itself refuse two active annual agreements for one site on overlapping dates; the records are closely linked and need reports across them; and HRFlow's models, migrations, backups and test tooling can be reused.

**Backups:** point-in-time recovery restores the whole server, not one database. To restore one app, recover to a temporary server, copy that database back, then run the daily check to find differences with the other apps.

**Testing:** new apps are tested against PostgreSQL, not SQLite.

## 4. How agreements, tickets and payment link

**Principle:** Support decides *what is wrong and who fixes it*. Contracts decides *whether it is covered and who pays*. HRFlow Finance holds *the invoice and the money*. Each fact has one owner.

### One ticket, wherever it is opened

Every request, incident or ticket lives in Support. Contracts has an "Open ticket" button and shows a client's tickets, but calls Support to do it and stores no ticket of its own.

### One agreement record for both kinds of sale

| | Annual | On-demand |
|---|---|---|
| Covers | One or more sites for a year | One ticket |
| Priced by | Amount per site, or one bulk amount | Hours or fixed price |
| Invoice | One, with a line per site | One |
| Ends | On the end date | When the ticket closes |

An agreement has two separate states, because an early-released agreement is active and unpaid at the same time:

- **Status:** `proposed -> agreed -> active -> ended`, or `lost` / `cancelled`.
- **Payment** (copied from Finance): `not invoiced`, `draft`, `sent`, `partly paid`, `paid`, `void`.

Rules:

- It becomes `active` when Finance shows the invoice fully paid, or when a manager releases it early with a reason. Tax withheld by the customer already counts as settled in Finance.
- **A site is covered when its agreement is active and today is inside that site's dates.** Sites in one agreement can have different dates, so one can join mid-year.
- If a payment is reversed, coverage continues and a manager is alerted to decide. The system never cuts off a client by itself.
- Cancelling after payment ends coverage on a chosen date. Finance handles any refund: a paid invoice cannot be voided in HRFlow today.
- Contracts sends Finance the customer, lines, currency and period. Finance sets the invoice number, tax and dates. HRFlow requires a unique number even on a draft and does not generate one, so the draft starts with the agreement number and Finance replaces it before sending.

### When a ticket is opened

1. Support asks Contracts: is this site covered today, for this kind of work?
2. The answer sets the ticket's coverage:

| Coverage | Meaning | Work can start |
|---|---|---|
| Covered | Active annual agreement | Yes |
| Chargeable | No cover, or outside its scope | After payment, or early release |
| Waived | Manager chose not to charge; reason recorded | Yes |
| To confirm | Site unknown, or Contracts unreachable | Yes; settled by the next working day |

3. For a chargeable ticket, staff send a price. Contracts creates an on-demand agreement linked to the ticket, then a draft invoice. Payment releases the ticket.
4. If the client declines, the ticket closes as "declined".

- Our own outage must not delay a covered client, so "to confirm" does not block work.
- **Critical incident on an uncovered site (proposed):** the agent on duty can release it at once, and it is charged afterwards.
- The first-response clock starts when the ticket opens. The resolution clock starts when work is released.
- Coverage is judged on the day the ticket was opened and kept on the ticket. Buying a contract later does not make an old ticket free unless a manager waives it.
- Waivers and early releases are logged, and a monthly list shows released work that is still unpaid.

### Service records for every site

Installed systems and service history belong to Support, because the engineer doing the work updates them. Contracts shows them on the customer page.

| Record | Holds |
|---|---|
| Site system | Product, environment (production, test), current version, server and configuration details, how to connect, last checked date |
| Change record | Install, upgrade, configuration change or fix; from and to version; who, when; result (done, failed, rolled back); notes |
| Remote session | Engineer, client contact, tool, start and end time, summary |
| Incident report | Impact, timeline, cause, fix, dates, follow-up actions |

Rules:

- **Every piece of work has a ticket**, including planned installs and upgrades. Sessions, changes and incident reports hang from it.
- **The current version is never typed in.** It changes only when an install or upgrade is recorded as done, so the version always has a date, an engineer and a ticket behind it.
- An install or upgrade ticket cannot close without a change record. A critical incident cannot close without an incident report.
- Time spent is the total of the session times, plus manual entries for work outside a session.
- Versions are picked from a product release list, so "which sites are still on version X?" is a simple report.
- Each site has one timeline of all of the above, exportable to PDF for the client.
- Past work can be entered with its real date and is marked as imported.
- Records are kept for uncovered and former customers too. Closed records are corrected by an added note, not edited.
- **No passwords or remote-access codes are stored.** The system records where the credential is kept.
- Remote screens can show patient data, so screenshots must be cropped or blanked before upload.

### Sales negotiation

The system records the deal, not the conversation. Emails, calls and discounts under discussion stay where they are today. A `proposed` agreement holds only client, sites, expected amount, owner, next follow-up date and the signed file.

Rule: **no active agreement in the system, no coverage.** This makes staff enter every deal without turning the app into a CRM. Renewals create a `proposed` agreement 60 days before the end date.

### Customers

HRFlow Finance owns the customer: legal name, tax details, billing address, invoices. Contracts owns the customer's sites and contacts. Support owns what is installed at each site and keeps copies of customer, site and contact details.

## 5. Core data model (first pass)

- **contracts:** `client_contact`, `client_site`, `agreement` (annual or on-demand), `agreement_site` (site, dates, amount), `agreement_scope` (included kinds of work), `coverage_decision`, `sla_policy`, `sla_target` (per priority), `business_calendar`, `customer_ref` and `staff_ref` (local copies).
- **support:** `ticket` (type: request, problem, incident, install, upgrade; coverage; agreement id), `ticket_message` (public or internal), `attachment`, `ticket_event` (history), `sla_clock` (with pauses), `product`, `product_release`, `site_system`, `change_record`, `remote_session`, `time_entry`, `incident_report`, `checklist_template` (install and upgrade steps), `customer_ref`, `site_ref`, `contact_ref` and `staff_ref` (local copies), later `conversation`.

Choices that are cheap now and costly to add later:

- Every client-related row carries `customer_id` (the HRFlow customer id).
- Every message is marked public or internal, even while only staff use it.
- A ticket keeps a copy of the SLA targets it was opened under, so editing a contract does not rewrite history.
- Times are stored in UTC; SLA clocks count against a business calendar.
- Billing goes one way: an accepted agreement creates a **draft** sales invoice through the Finance API, once only. Finance reviews and sends it.
- `agreement_site` has a database rule against overlapping dates for the same site, applied to active annual agreements only, so a renewal can be proposed early.
- Each app keeps its own audit log and its own human-readable numbers (`AGR-2027-0001`, `SUP-2027-0001`).
- Notifications are in-app only at first. Email is on hold in `../notifications-and-email-plan.md` until its feasibility check passes. That plan's open question about a scheduler is answered here: a separate worker.

## 6. Frontend

- The home page is served by HRFlow; each app has its own subdomain and its own build. HRFlow's single file is already about 2.9 MB.
- Shared tokens, components and shell move to `fe/shared/`.
- **Framework (decided):** Vue 3, TypeScript, Vite, Vue Router, Pinia, and an API client generated from the FastAPI OpenAPI schema. `AGENTS.md` still says no framework and one HTML file; update it in phase 1.
- **Styling (recommended):** Tailwind in the new apps, with its theme mapped to `tokens.css` and its default palette turned off. `tokens.css` stays the only source of colours, radii and spacing. Repeated UI is a Vue component, not a copied class list.
- Ticket and chat text is untrusted. Vue escapes it by default; `v-html` is banned by lint.

### Moving HRFlow to Vue (later, optional)

Measured December 22, 2026: 35,138 lines of screen JavaScript, 10,986 of API client and mock code, 10,771 of HTML partials, 16,203 of CSS, 30 page sections, 948 inline event handlers, 825 Playwright tests with about 5,300 ID selectors.

- Move one section at a time, never a full rewrite. Order: employee portal, HR, Finance, payroll last.
- Keep the API client and mock mode, so the backend does not change.
- Keep element IDs, so the existing Playwright tests check each moved section.
- New HRFlow sections are built in Vue once phase 1 is done.

## 7. Cloud

Recommended (Google Cloud, since sign-in and Drive already use Google):

| Piece | Choice |
|---|---|
| HRFlow | One VM with the existing Docker Compose stack; it cannot scale out until payroll previews and idempotency state leave process memory |
| New apps | Containers on the same VM first, built to Cloud Run rules so they can move by configuration |
| Database | One Cloud SQL for PostgreSQL server, one database per app, point-in-time recovery |
| Files | New apps: Cloud Storage, private bucket, versioning on. HRFlow keeps its files on the VM disk at first |
| Secrets | Secret Manager |
| Edge | HTTPS with a domain; access limited to signed-in staff |
| Environments | Staging and production, kept separate |

Moving an app to Cloud Run then means: deploy the same image, point its subdomain at it, and size its connection pool, since every instance opens its own connections. Background workers and chat need separate handling there (scheduled jobs or an always-on instance; chat clients must reconnect). Cost and region still need to be checked before committing.

## 8. Phases

| # | Phase | Done when |
|---|---|---|
| 0 | Move HRFlow to the cloud, no new features | Sign-in fixes 1 to 3 are live; data and files restored and reconciled; a restore has been rehearsed; old machine read-only |
| 1 | Foundation, built through a first thin slice of Contracts: app tokens, service identities, outbox and worker, customer and staff events, Vue shell, home page, pipeline | Staff sign in once and open Contracts from the home page; the same image also runs on Cloud Run |
| 2 | Contracts: sites, contacts, annual agreements, SLAs, renewals, draft invoices to Finance | Every current contract is entered; one renewal is invoiced and paid through it |
| 3 | Support Desk: tickets, site systems, change records, remote sessions, incident reports, coverage check, SLA clocks, on-demand charging, in-app alerts | Every supported site shows its current version; all new work is logged there; one on-demand request is paid and closed |
| 4 | Upgrade planning (which sites are behind, planned dates), install and upgrade checklists, PDF site report, time reports | One product release is rolled out to all its sites from the system |
| 5 | Client portal and live chat | Separate security review passed |

Contracts comes before tickets because a ticket's deadlines come from its contract.

**Live chat is in phase 5** because it needs someone on the other end: with staff-only access, clients cannot use it. If you meant internal staff chat, use Google Chat instead of building one.

**Client portal (later):** client contacts get their own identity and session, never a row in `users` or a staff role, and every query is limited to their `customer_id`.

## 9. Accepted rules and working defaults

**Accepted by the owner (December 23, 2026):**

- One default SLA policy; a contract can override it.
- Instalments are allowed; a manager releases the contract early.
- Between expiry and renewal: 30 days' grace, only if a manager turns it on.
- Critical incident on an uncovered site: work first, charge afterwards.
- On-demand job over the hours sold: stop and ask the client before charging more.
- Only Support Managers waive charges or release early, except the critical incident rule above.

**Working defaults, used until the owner decides.** The first three are settings that can be changed without code.

| Topic | Default |
|---|---|
| Support hours | Sunday to Thursday, 09:00 to 17:00 Cairo time, HRFlow holidays excluded |
| SLA targets | Placeholders per priority, marked "not confirmed". Internal guidance only, not a promise to clients |
| Work included in annual support | Upgrades and issue debugging. New installs are chargeable unless the agreement includes them |
| Existing contracts and versions | Imported from a spreadsheet template |
| Volume | Up to a few hundred sites; no special scaling |
| Language | English first. All text in translation files and layout direction-neutral, so Arabic can be added later |
| Cloud | Development starts locally. Budget, region and domain are needed only before phase 0 |

Phase 0 no longer has to come first: phase 1 can be built and tested locally, but new apps do not go live before the cloud move.
