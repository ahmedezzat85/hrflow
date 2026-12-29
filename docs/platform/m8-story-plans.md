# M8 story plans: installed systems

**Status:** Draft of December 29, 2026, **waiting for the owner**. No M8 code is written. The decisions in section 1 are proposals, and the new mock-ups in section 5 are not approved. Coding starts after the owner accepts the M5 demo, approves what this page needs for the story (section 5) and gives the go-ahead.
**Read first:** [architecture-plan.md](architecture-plan.md) ("Service records for every site" and section 6), [implementation-plan.md](implementation-plan.md) (M8), [round 3 screens](mocks/round-3/README.md) (approved December 27, 2026).

M8 is now **6 small stories**, one pull request each. The working rules are in `AGENTS.md`, "Delivery rules for milestones".

## What the owner changed (December 29, 2026)

| Change | Effect |
|---|---|
| **Connection details are not needed.** Every remote session uses TeamViewer | **SYS-4 is dropped.** No block, no table, no key. The permission "View connection details" stays unused |
| M8 is made smaller: versions, installed systems, history | **SYS-6 (follow-ups) and the spreadsheet import of SYS-5 are later** (section 6). The import is still needed before go-live, to load what is installed today |
| The products are one Windows application and one cloud service | Only installed software has systems |

## What a "system" is, and which products have one

A **system** is one installed copy of our software at a client's site: which version runs there. M8 answers two questions a support engineer has during a call: what runs there, and what changed before. It also lists the sites that still run an old or faulty version.

| Product | How support is sold | Where it appears | Has systems and versions (M8) |
|---|---|---|---|
| The Windows application, lifetime license | One year included, then yearly or per session | Contracts and cover (M5), tickets (M9), paid sessions (M10) | **Yes** |
| The cloud service | Always free | Tickets only; on the client's product line as free cover (CON-13). No contract | **No.** Nothing is installed at the client |

- **The rule:** a product marked "support is included in the subscription" (CLI-4) has no releases and cannot be added as a system. No new setting is needed.
- **The pictures show several made-up installed products.** With one Windows application the product choice and filter have one entry.

**How this meets tickets (M9):** opening a ticket needs no version typed. The ticket shows what is recorded for the site (TKT-4), and an install or upgrade ticket records the new version before it can close (OPS-2).

## 1. Decisions for the owner

None of these is decided. Each has a proposal that the plan is written with; answer "yes" or say what instead.

| # | Question | Proposal | Used in |
|---|---|---|---|
| 1 | Which release is "current"? Sites with a lower one are "behind" | The highest version number, also when it is marked "known fault" or was released before a lower one | SYS-1, 3, 5a |
| 2 | What may a version number look like? "Sorts correctly" needs a rule | Numbers and dots only, up to four parts (8, 8.1, 12.4.0.3). "SP1" or a build name goes into the note | SYS-1 |
| 3 | Do testing installations count as "behind"? | No. They are shown, and only installations in live use count in lists and totals | SYS-2b, 5a |
| 4 | A product line, site or client is removed while a system is recorded there | Refused: mark the system "no longer in use" first. Its history stays | SYS-1a |
| 5 | "Installed on" in "Add a system": does it also set the installation date of the client's product, from which the free first year starts? | Yes, if that date is empty and the system is in live use. A date already there is never changed | SYS-2a |
| 6 | Before tickets exist, how does a person in Support Desk reach the list of sites? Its menu has no Clients item | A menu item "Sites" in Support Desk. M9 decides whether it stays | SYS-2b |
| 7 | M6 and M8 at the same time: how many builders? | One for M6 and one for M8, so two in all, as today's rule says. One owner check at a time still holds | Section 2 |
| 8 | Is a TeamViewer ID worth keeping on each system, so nobody has to ask the client for it? | No, unless you say so. If yes: one optional number on the system, never a password | SYS-2a |

**This page changes the accepted plan** in two ways: building M6 and M8 together changes the order of D-081 (M3, M5, M6, M8, ...), and SYS-4 is dropped. Both need a line in the decision log when the owner accepts this page, with the next free number (D-090 is the latest today; the M6 plan may take one too).

## 2. The small stories

| Story | Size | Depends on | Screens |
|---|---|---|---|
| SYS-1a Base for M8 | S | M5 accepted | No |
| SYS-1 Product versions | S | 1a | Approved; marking a release needs mock-up 4 |
| SYS-2a Systems at a site | M | 1a | Approved; mock-ups 1, 2, 8 |
| SYS-3 Version history | M | 2a | Approved; mock-up 3 |
| SYS-2b The list of sites | M | 2a | Approved |
| SYS-5a Version report | S | 2b, 3 | Approved |

**Order for one builder:** SYS-1a, SYS-1, SYS-2a, SYS-3, then checkpoint 8.1; after it SYS-2b and SYS-5a. The longest chain is four (1a, 2a, 3, 5a).

**Beside M6:**

| Rule | Why |
|---|---|
| **M6's base story and SYS-1a are never open at the same time.** Both add a Support migration. The one that is ready first is merged; the other then starts from `main` and takes the next number | `AGENTS.md`: two open pull requests never add a migration to the same service |
| Only SYS-1a adds a migration in M8. A later M8 or M6 migration in Support waits for the other to be merged | The same |
| SYS-1a goes early. It is small and adds tables only, so it does not hold M6 up for long | Every other M8 story waits for it |
| M8 changes nothing in HRFlow (`be/`, `fe/`) | M6's Finance screens cannot clash with M8 |
| Files both milestones touch: `support/fe/src/api/schema.d.ts` (on a conflict, generate it again), `i18n/en.json`, `shared/nav.ts`, `support/be/app/main.py` | Small and easy to merge; each adds its own block |

**Checkpoint for the owner** (rules in [implementation-plan.md](implementation-plan.md), section 2a):

| Checkpoint | Ready when these are on `main` |
|---|---|
| 8.1 What is installed, and its history | SYS-1a, SYS-1, SYS-2a, SYS-3 |
| M8 demo (section 7) | All six stories |

If an M6 checkpoint is already waiting, 8.1 waits its turn, and building goes on except for stories that build on what it shows.

## 3. Rules for every story

- **The rules of M3 and M5** apply ([m3-story-plans.md](m3-story-plans.md), section 3), including the warning when two people edit the same record.
- **HRFlow does not change.** No message and no permission is added.
- **Only SYS-1a adds a migration.** A story that needs a column that is missing says so before adding one.
- **The `desk` module owns these records.** It reads clients, sites and product lines through `clients`, and cover through `contracts`. Neither calls `desk`.
- **The current version is never typed or stored.** It is worked out from the history.
- **Version history is add-only.** The runtime login cannot change or delete it. A mistake is fixed by a correction.
- **Dates** are plain dates. "Today" is the date in the site's time zone, and a record cannot be dated after today.
- **Nothing depends on a nightly job.** "Behind" is worked out when someone looks.
- **No patient information:** every note box says so. Note texts never appear in logs or audit rows, only that they changed.
- **Cover** is shown as the cover answer says it, without amounts. A contract number is a link only for people who may open the contract.
- **Not shown until it exists:** no Support tab, ticket number or "New ticket" button before M9; no connection block, follow-up tab, "Next follow-up" tile or column in M8. The accepted screens show them. Nothing shows a zero in their place (as D-080 did for money).
- **Permissions** (all exist from SIGN-1a):

| Action | Permission |
|---|---|
| See releases, systems, history and the list of sites | `desk.ticket.read` |
| Add and change systems, record changes | `desk.ticket.write` |
| Adding a system for a product the client does not have yet | also `contracts.client.write` |
| Add and change releases | `desk.release.manage` |

With the suggested roles: a Contracts officer and a Viewer see everything and change nothing; a Support agent does the technical work; releases are kept by a Support manager.

## 4. Stories

### SYS-1a Base for M8 (S)

- **Delivers:** the tables and shared pieces, so that the other stories can start from `main`. No screen.
- **Migration, in the `desk` schema:**

| Table | Holds |
|---|---|
| `product_release` | Product, version number as typed and as parts for sorting, release date, note, state (normal, known fault, no longer supported), what is wrong, fixed in |
| `site_system` | The client's product line, live or testing, name to tell two apart, no longer in use since |
| `version_record` | System, kind (first installation, upgrade, downgrade, found on inspection, imported, settings change, correction), release (empty only for a settings change), the date it happened, when and by whom it was recorded, note, the record it corrects |

- **A system stores no client id.** It names the client's product line, and the client is read from there. The architecture plan puts a client id on every client row, but moving a duplicate client (CON-12) lives in `contracts`, which may not write `desk` tables.
- **Joined sites (CON-12):** a system on a line of a site that was joined into another one is shown at the site it was joined into. Nothing is rewritten. The `clients` module offers the lines of a site with their earlier ones.
- **The line guard** gains a second check: the product or site of a line with a system cannot be changed, and the line cannot be removed (decision 4). `app/main.py` connects both checks.
- **Tests:** the migration on a throwaway PostgreSQL copy; every column has its audit rule; the runtime login cannot change or delete history; version parts sort 2.10 after 2.9; a system follows its line through each kind of move of CON-12; the module boundary check.

### SYS-1 Product versions (S)

- **Delivers:** versions inside Supported products, on the product's side panel: add, change, mark. In both apps' Settings. Not for a subscription product.
- **Rules:** one product cannot have the same number twice (8.1 and 8.1.0 are the same). "Current" by decision 1. "Known fault" needs a sentence on what is wrong; "fixed in" is optional. A release that any history names cannot be removed. An archived or no longer supported product keeps its releases.
- **Screen:** "7 sites would then show as behind" and the site counts are worked out, and appear once SYS-3 records versions.
- **Changes to the shell:** Settings opens for a person with `desk.release.manage` also in Contracts.
- **Tests:** sorting with two and four parts; a lower number added later does not become current; a duplicate number in two spellings; two people adding at once; the permission through the API; a long product name on a phone.

### SYS-2a Systems at a site (M)

- **Delivers:** the site's side pane with the "Systems" tab, "Add a system", "Edit" and "No longer in use". It opens from the site's name on the client's page, in both apps, also when the client has one site.
- **Each card:** product, live or testing, current version with current, behind or not recorded, cover with its end date and contract, last change, last check. **Last check** is worked out, never typed: the date of the newest "found on inspection" record.
- **Add:** product, live or testing, version or "I do not know yet", installed on, name. Version and date make the first history record: with a date "First installation", without one "Found on inspection" today.
- **A product new to the client** is added to the client's products in the same transaction, through the function of CLI-6. It gets no cover. A subscription product cannot be chosen here.
- **Differs from the accepted screens:** live or testing is chosen and shown (SYS-2 asks for it, the screens miss it).
- **Tests:** two systems of one product; a testing and a live one; an unsupported or subscription product cannot be chosen; a second press adds once; adding a product fails for a person without `contracts.client.write` and saves nothing; decision 5 with an empty and a filled date; no `desk.ticket.read`; a client with 12 lines makes a fixed number of queries; keyboard, light and dark, phone.

### SYS-3 Version history (M)

- **Delivers:** the history inside the pane and "Record a change".
- **The current version** is the release of the newest record by date, and by the time recorded when two have the same date. Settings changes and corrected records do not count. A correction takes the date of the record it replaces. "From" in "Upgrade 8.0 → 8.1" is worked out from the record before, so a past record added later puts both right.
- **Rules:** the version is chosen from the product's releases. "Found on inspection", "settings change" and "correction" need a note. An upgrade must go to a higher number and a downgrade to a lower one than the version before it, on that date. Past records can be added with their real date. A correction can itself be corrected.
- **Differs from the accepted screens:** "First installation" and "Found on inspection" can be chosen; a correction asks which record was wrong (mock-up 3).
- **Tests:** an upgrade, a downgrade, then a past record between them; a correction of the newest and of an older record; a future date; a release marked "known fault" shows its sentence; two people recording at once; a second press records once; a record cannot be changed through the API or the database login.

### SYS-2b The list of sites (M)

- **Delivers:** the "Sites" tab of the Clients page: all sites with a recorded system, with search by client, site or city, versions and cover today.
- **In Support Desk** (decision 6).
- **Cover today:** covered, partly (n of m products), not covered yet, each with its reason, from the cover functions of `contracts` in one call.
- **Tests:** a site without a system is absent; an archived one too; Arabic names; 300 sites answer in under 2 seconds with a fixed number of queries; no `desk.ticket.read`.

### SYS-5a Version report (S)

- **Delivers:** the filters "Behind", product, version and cover, which answer "which sites run Worklist 8.0?".
- **Rules:** by decisions 1 and 3. With a product and version chosen, the columns show that system, with the known fault and its fix.
- **Tests:** the numbers on the tabs equal the lists; a system with no recorded version is neither current nor behind; a new release moves sites to "behind" at once.

## 5. Screens

**Approved** (December 27, 2026): the [round 3 screens](mocks/round-3/README.md), in both apps and on a phone. Their connection block and follow-ups are not built in M8.

**Not drawn, now mocked up for the owner's approval** ([source](mocks/round-3/m8-new-screens.html), made-up data). The numbers 5 to 7 are not used now:

| # | Mock-up | For | Needed before |
|---|---|---|---|
| 1 | [Add a system, with live or testing](mocks/round-3/screens-m8/add-system.webp) | SYS-2 | SYS-2a |
| 2 | [System card and "Edit system"](mocks/round-3/screens-m8/system-card.webp) | SYS-2 | SYS-2a |
| 3 | [Found on inspection, and correction](mocks/round-3/screens-m8/record-inspection.webp) | SYS-3 | SYS-3 |
| 4 | [Change or mark a release](mocks/round-3/screens-m8/release-state.webp) | SYS-1 | SYS-1 |
| 8 | [Empty states](mocks/round-3/screens-m8/empty-states.webp) | SYS-1, SYS-2 | SYS-1 |

Mock-ups [6, follow-up](mocks/round-3/screens-m8/followup-edit.webp), and [7, import preview](mocks/round-3/screens-m8/systems-import.webp), are kept for the later stories.

**Not drawn and not mocked up,** built from the patterns that exist unless the owner wants to see them: phone versions of the windows above; the Sites item in Support Desk's menu; loading, error and "no access" states.

## 6. Do the stories cover what was approved?

| Approved line | Story |
|---|---|
| SYS-1: releases per product, sorting, known fault, no longer supported, inside Supported products | SYS-1 |
| SYS-2: product, environment, version, cover, last check; several per site; a new product is added to the client | SYS-2a |
| SYS-3: each kind recorded, current version calculated, past records, history in the pane | SYS-3 |
| SYS-4: connection details | **Dropped** by the owner |
| SYS-5: report by product and version | SYS-2b, 5a |
| SYS-5: import with preview | **Later,** before go-live |
| SYS-6: site follow-ups | **Later** |
| Architecture plan: configuration change | SYS-3, as "settings change" in the same history |
| Architecture plan: one timeline per site, PDF for the client | Later (phase 4) |
| Architecture plan: a site sold to another client keeps its history, with the change dated | Not in M8. No story builds it yet |

**The later stories,** so that they are not planned twice. Each adds its own tables, in its own migration.

- **Import (M):** one row per system (client, site, product, live or testing, name, version, installed on, note), with the preview and the safe reader of CON-9a, all or nothing, and the same file twice creates nothing. Who may import is decided then. It must be done before LIVE-2.
- **Follow-ups (M):** a planned check on a site or product, assigned, once or every 1, 3, 6 or 12 months; "done" records the result and plans the next; overdue ones stand out. "Open a ticket" from it comes with M9.

## 7. Demo at the end of M8

On the test stack, with made-up clients:

1. A manager adds versions 2.9 and 2.10 to a product; 2.10 is current.
2. At a site with a contract, a system is added, and one for a product the client did not have. The first shows covered, the second not.
3. An upgrade, a past record from last year, and a correction are recorded. The current version is right after each.
4. A release is marked "known fault"; the site shows it, and the list of sites finds everyone who runs it.
5. A duplicate client with systems is moved; nothing is lost.
6. The main paths of M3, M5 and, if accepted by then, M6 are repeated.
