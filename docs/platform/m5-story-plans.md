# M5 story plans: contracts and cover

**Status:** Written December 28, 2026. The owner accepted the five decisions in section 1 the same day (D-084). All M5 stories are merged; progress is in [implementation-status.md](implementation-status.md).
**Read first:** [architecture-plan.md](architecture-plan.md) (section 4 and "Clients, products and payers"), [implementation-plan.md](implementation-plan.md) (M5), [M5 screens](mocks/round-1/m5-screens.md) (approved December 28, 2026, D-087).

This page splits the 13 M5 stories into 19 small ones, one pull request each. The working rules are in `AGENTS.md`, "Delivery rules for milestones". The approved rules are not repeated here.

**What M5 does not have yet:** invoices and payments arrive in M6. So in M5, cover from a contract starts only when a manager releases it early, or when the import says it was paid outside HRFlow. Payment starts cover from BIL-3 on, through the same function.

## 1. Decisions of the owner

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | Who pays by default? | The distributor the products were bought through; staff can change it to the client | CON-1d |
| 2 | Free first year: from when, and for what? | From the installation date. For each product that is newly bought, not once per client. Staff start it with one click. Cloud products do not get one, because support is already included | CON-11 |
| 3 | May grace be given before cover ends? | Yes, so there is no gap | CON-5a |
| 4 | The accepted screen says a contract is always one year. May it be shorter or longer? | Yes. One year is filled in, and staff can change the end date. Without this, contracts cannot be aligned to one end date | CON-1d, CON-6 |
| 5 | A client pays three weeks after the contract's start date. Do the dates move? | No. The end date stays, and cover runs from the day of payment. Staff can change the dates before payment. It is the same rule as a late renewal | CON-3a |

## 2. The small stories

| Story | Size | Depends on | Screens |
|---|---|---|---|
| CON-1a Base for M5 | M | M3 | No |
| CON-1b Deals and their rules | M | 1a | No |
| CON-2 Prices | S | 1a | No |
| CON-3a Cover rules | M | 1a | No |
| CON-1c Contract list and page | M | 1b, 3a | Approved |
| CON-1d New contract, step by step | M | 1b, 2 | Approved |
| CON-10 Contract documents | S | 1c | Approved |
| CON-3b Cover on the client's page | S | 3a | Approved |
| CON-13 Cover without a contract | M | 3b | Approved |
| CON-11 Free first year | S | 3b | Approved |
| CON-5a Early release and grace | M | 1c | Approved |
| CON-5b End cover before its date | S | 1c | Approved |
| CON-4 Add a site or product during the year | M | 1c, 2 | Approved |
| CON-6 Renewals | M | 1d, 3a | Approved |
| CON-7 SLA policies and support hours | M | 1c | Approved |
| CON-8 Contracts dashboard | M | 1c | Approved |
| CON-9a Read and check the spreadsheet | M | 1a | Approved |
| CON-9b Import | M | 9a, 1b, 3a | Approved |
| CON-12 Move a duplicate client | M | 1b, 3a | Approved |

**Order:** CON-1a goes first and alone. After it is merged, four stories need only `main` and no screens: CON-1b, CON-2, CON-3a and the reading part of CON-9a. The longest chain is four.

**Two builders:**

| Builder | Stories, in order |
|---|---|
| A: cover, import | CON-3a, CON-3b, CON-13, CON-11, CON-7, CON-9a, CON-9b, CON-12 |
| B: contracts | CON-1b, CON-2, CON-1c, CON-1d, CON-10, CON-5a, CON-5b, CON-4, CON-6, CON-8 |

All M5 screens are approved.

**Checkpoints for the owner** (rules in [implementation-plan.md](implementation-plan.md), section 2a):

| Checkpoint | Ready when these are on `main` |
|---|---|
| 5.1 A deal | CON-1a to CON-1d, CON-2, CON-10 |
| 5.2 Is it covered? | CON-3a, CON-3b, CON-4, CON-5a, CON-5b, CON-11, CON-13 |
| M5 demo (section 8) | All stories |

## 3. Rules for every story

- **The rules of M3** apply: [m3-story-plans.md](m3-story-plans.md), section 3, including the warning when two people edit the same record.
- **HRFlow does not change in M5.** No message is added.
- **Only CON-1a adds a migration.** A story that needs a column that is missing says so before adding one.
- **Cover rules live in one place,** the `contracts` module. Screens, the import and later tickets call its functions. No other code decides whether something is covered.
- **Money** is an exact decimal with its currency, never floating point. One contract has one currency; amounts in different currencies are never added together. Prices are before tax, and the screens say so; Finance adds tax.
- **Dates** are plain dates and the end date is included. "Today" is the date in the site's time zone.
- **Nothing depends on a nightly job.** "Ended", "ends in 26 days" and reminders are worked out from the dates when someone looks. A missed job can therefore never leave cover wrong.
- **Permissions** (all exist from SIGN-1a):

| Action | Permission |
|---|---|
| See contracts, prices, cover and signed files | `contracts.agreement.read` |
| Record and change deals, add lines, renew, mark "Not renewing", import, start a free first year | `contracts.agreement.write` |
| Release early, give grace, end cover early, cloud and free cover, move a duplicate client | `contracts.cover.release` |
| SLA policies and support hours, and the choice of a policy on a contract | `contracts.sla.manage` |

- **Every manager action** in that table needs a written reason, kept with the person's name (audit rule DECISION).
- **No screen shows invoice or payment columns** before M6, and no zeros in their place (D-080).

## 4. Stories

### CON-1a Base for M5 (M)

- **Delivers:** the tables and shared pieces, so that the other stories can start from `main` at the same time. No screen.
- **Migration, in the `contracts` schema** except where noted:

| Table | Holds |
|---|---|
| `agreement` | Number, client, billed to (a client record), currency, how it is priced (one total or per line), total, start and end date, status, owner, follow-up date, lost or cancelled reason, SLA policy, version |
| `agreement_line` | Agreement, the client's product line (`clients.client_product`), amount, start and end date, first sale or added later, the line it renews |
| `entitlement` | The client's product line, reason, optional agreement line, start and end date (the end may be empty for cloud and free cover), status `to confirm`, `waiting`, `active` or `cancelled`, covered from, released early or not, version |
| `coverage_decision` | The question (product line, day, kind of work), the result and its reason, the entitlement used, when, by whom or by which rule |
| `manager_request`, `manager_request_target` | What waits for a manager (early release, or an imported grace, free or cloud row), with the exact cover it is about |
| `event` | What a person did, with the manager's reason and the facts as they were then |
| `sla_policy`, `sla_target` | Named policies, with the first reply and solution time per priority, "not confirmed" mark |
| `business_calendar` | Working days, hours, time zone |
| `import_batch`, `import_row` | The file's fingerprint, who imported it, each row's own key and result |
| `clients.client`: one new column | "Moved to", used by CON-12 |

- **Overlap is refused by the database:** an exclusion rule on product line and dates, for standing cover (annual, free first year, cloud, free by our decision) that is to confirm, waiting or active. It uses PostgreSQL's `btree_gist` extension. **Cover that has not started counts too:** otherwise two contracts for the same product could both be agreed, and the clash would appear only when the second one is paid.
- **"Ended" is not stored.** It is an active entitlement whose end date has passed.
- **Numbers:** `AGR-2027-0001`, by year; gaps are allowed. Two people saving at once get different numbers. The accepted screens show `C-0311`; the architecture plan's form is used.
- **Starting data:** the Standard policy, and support hours Sunday to Thursday, 09:00 to 17:00 Cairo time, both marked "not confirmed".
- **Tests:** the migration on a throwaway PostgreSQL copy; every column has its audit rule; the overlap rule for each pair of reasons, on the last day and the day after; two numbers at the same moment; an open end date overlaps everything later.

**Decided while building CON-1a (December 28, 2026)**

Changes to the plan above:

- **`contracts.event`** is kept beside the audit log, for the contract's history and the list of manager decisions.
- **No `agreement.renews`:** one renewal can take lines of several contracts, so only the line says what it renews (`renews_entitlement_id`, set once).
- **Moving a duplicate (CON-12):** no line, cover or import receipt is ever re-pointed. A merged site points to its successor (`client_site.merged_into_id`, `merged_from`), and cover counts there for the overlap rule from that day (`entitlement.guard_site_id`, `guard_from`). `client.moved_to_id` points to the right client.

Answers of the owner:

- **A line with cover is locked:** its product and site cannot change, and it cannot be removed while cover runs or is booked.
- **Currencies:** EGP (filled in) and USD. The list is in `app/contracts/money.py`; the database checks only the form, so another currency needs no migration.
- **Virus scanner:** the choice stays open and does not block M5 (December 29, 2026). CON-10 is built; a file cannot be opened until it is checked.

Defaults until the owner says otherwise:

- Every manager's action has a box for a written reason, also where the screen shows none.
- The installations field is kept, without a screen. The SLA starting values are those of the screen, "not confirmed".
- A contract number carries the year in which it was entered.
- A contract ended early can be renewed for its shortened cover; "Not renewing" takes it off the list.
- A yearly contract on a product with cloud cover (to confirm or active) is refused until that cover is refused or ended.
- Import: rows from an officer wait with no cover; the template has a reason column; a row paid outside needs the paid date; a row with the same key but other values is flagged in the preview; conflicting distributor or installation date, or a client as its own distributor, is shown in the preview for the manager to choose. The receipts keep the amounts of the spreadsheet; the rule against money is about screens.
- Joined duplicate lines keep both past histories under the old identities; only future cover is joined.

**Decided while building CON-9a**

- **Installation date in the import** (the "conflicting installation date" default above): a free first year row is compared only with the installation date of the product line in use at that site, which is also where a manager settles it after joining sites. A different date is an error: correct the file or the client's page. Dates on removed or joined lines are not compared, though their cover still counts as history. With no date saved there, the row's start date is taken as the installation date (CON-9b saves it).
- **Cancelled cover in the import:** it counts as earlier cover only if it had started before it was cancelled. Whoever cancels cover as "ended early" or "replaced" stores the time (`ended_early_at`). Without it, a row asking for a free first year is stopped until the record is corrected.
- **Upload size:** the web server in front of Support limits `/api/contracts/import/preview` and `/api/contracts/import` to 8 MiB. Today only the test stack does (`deploy/test/frontdoor/nginx.conf`); **production must carry the same limit** when Support is added to it.

**Decided while building CON-9b** (defaults until the owner says otherwise)

- A saved product line whose way of buying is "not set" takes the distributor the file names. Anything already set is never changed.
- A row paid after its period ended keeps its contract line and receipt, and gets no cover.
- An officer's "expired, in grace" row waits for a manager as a whole: the old period and the grace.
- A row cannot join a contract that is a proposed deal again or is being ended early.
- Without every amount, or with an invoice in HRFlow, an imported contract has no total yet.
- An import that adds a client, site or product, or fills in a saved product line, also needs `contracts.client.write`, as the screens do. Without it nothing is saved (403).
- "Covered" on the result means covered that day at the site; cover that begins later or has ended is not counted.

For the tests of CON-12: a joined subscription product that is missing on the destination is a transfer, not a new sale, so no cloud cover is created for it. When both lines cover today and one ends today, the move can be tried again only from the next day in the destination's time zone; test this with a chain of two moves.

**Decided while building CON-13** (the owner, December 29, 2026)

- A subscription product added by saving a deal gets no cloud cover. The same holds for imported lines and lines carried over by a move: a waiting cloud cover is asked for only when a person adds the product to a client, or changes a line to one.

### CON-1b Deals and their rules (M)

- **Delivers:** the API to save a deal, change it and move it along. No screen.
- **Steps:**

| From | To | Rule |
|---|---|---|
| (new) | Proposed | A client is enough. Owner and follow-up date are asked for, products and price may be missing |
| Proposed | Agreed | Needs at least one line, prices, dates and "billed to". Creates one waiting entitlement per line |
| Proposed | Lost | Needs a reason |
| Agreed | Proposed | For corrections, only while nothing was released, invoiced or paid. Its waiting entitlements are removed |
| Agreed | Active | Not a button: release early (CON-5a), or payment (BIL-3) |
| Agreed, Active | Cancelled | CON-5b |

- **After "agreed", lines and prices are fixed.** Additions go through CON-4.
- **A product that the client did not have yet** is added to the client's products in the same transaction. A function of the `clients` module (CLI-6) does it; `contracts` never writes the `clients` tables.
- **Owner:** any active staff member. HRFlow sends no roles, so the list cannot be limited to contracts staff.
- **Tests:** every step in the table and every step not in it; an overlap is refused at "agreed", and the answer names the other contract and its dates; a saving that fails halfway leaves nothing; the editing conflict; each permission through the API.

### CON-2 Prices (S)

- **Delivers:** the calculations used by the form, CON-4 and the import. No screen.
- **One total:** split equally over the lines, two decimals, and the rounding difference goes to the last line. Staff can change the split; it must add up to the total. The page shows "in the total" for each line, and the split on request.
- **Suggested price for a line added during the year:** the price of the same product at another site of the contract, or else the average line, times the days left, divided by the days of the contract, rounded to the nearest 100. The accepted screen shows this: EGP 23,600 for 185 days.
- **Tests:** totals that do not divide exactly; one line; a leap year; a contract that is not one year; a currency without a match; no floating point anywhere.

### CON-3a Cover rules (M)

- **Delivers:** the functions everything else asks. No screen.

| Function | Does |
|---|---|
| Check cover | Answers for a product line, a day and a kind of work: covered, not covered or to confirm, with the reason and end date. Changes nothing |
| Decide cover | The same, and stores the answer. Used by tickets from M9; page views store nothing |
| Start cover | Turns an agreement's waiting entitlements into active ones. Called by early release, the import, and payment from BIL-3 |
| Ending soon | The cover that ends within a number of days, for Renewals and the dashboard |

- **Covered on a day** means: an active entitlement, the day inside its dates, and not before "covered from". Covered from is the start date, or the day of payment or release when that is later (decision 5).
- **Kinds of work:** annual cover includes problems, requests and upgrades. New installations are chargeable unless the contract includes them.
- **Always with an explanation:** "Not covered: contract AGR-2026-0112 ended on 30 November 2025", never only "Not covered".
- **Order when several apply:** standing cover first, then grace.
- **Tests:** the owner's three examples and the client with three different products (architecture plan, tests 19 to 22, as far as cover goes); first and last day; a site in another time zone around midnight; payment before and after the start date; grace followed by a renewal; two requests starting the same cover at once.

### CON-1c Contract list and page (M)

- **Delivers:** the Contracts page, one contract's page, its quick view panel, and the new start of the Clients page.
- **Contract list:** tabs and search by number and client; columns client, products, cover, ends, total. Invoice and payment columns arrive with BIL-3.
- **Contract page:** cover, lines with site and dates, billed to, owner and follow-up, history from the audit. Buttons appear with their own stories.
- **Clients page:** now opens on clients with a contract or a proposed deal. Others are found by search (CLI-1).
- **Tests:** a cloud-only client is absent from both lists and found by search; a proposed, agreed, active, ended, lost and cancelled contract; a contract with 30 lines; Arabic names; no permission; keyboard, light and dark, phone width.

### CON-1d New contract, step by step (M)

- **Delivers:** the accepted form: client, sites and products, prices, dates, check.
- **Differs from the accepted screens:**
  - The client is chosen with the search box of CLI-1, and can be added there.
  - Currency can be chosen; EGP is filled in. The screens show only EGP.
  - The end date is filled in as one year and can be changed (decision 4).
  - Prices say "before tax".
  - The last step has two buttons: "Save as a deal" and "Save as agreed". The screens have one.
  - Owner and follow-up date are asked for when it is saved as a deal.
- **Grid of sites and products:** the products the client already uses come first. A product that is covered for these dates is shown as covered and cannot be ticked.
- **Billed to:** the distributor of the ticked products (decision 1). If they came through different distributors, nothing is filled in and staff choose.
- **Tests:** the whole form with the keyboard; Back keeps everything typed; a double press saves once; a product with cover until March, and a contract from April; different distributors.

### CON-10 Contract documents (S)

**Built.** The virus scanner choice stays open and does not block (owner, December 29, 2026). A file cannot be opened until it is checked.

- **Delivers:** the signed file on the contract page, and in the form of CON-1d.
- **Rules:** uses the file storage of BASE-5. PDF only, up to 20 MB; the accepted screen says 4 MB, which is too small for a scanned contract. Replacing a file keeps the earlier one, shown under "Earlier versions" with date and person. The form asks to check that no patient information is in the file.
- **Tests:** another file type renamed to PDF; no permission; a file still being scanned; replaced twice; every opening is recorded.

### CON-3b Cover on the client's page (S)

- **Delivers:** on each product line of the client's page: covered by, until, and why not. Both apps show it.
- **Rules:** read from CON-3a, never typed. A link opens the contract, for people who may see it. In Support Desk the line shows no amounts.
- **Layout (D-087):** grouped by site.
- **Tests:** each reason and "to confirm"; cover that starts later ("from 1 January"); a client with 12 lines makes one query, not twelve.

### CON-13 Cover without a contract (M)

- **Delivers:** "cloud subscription" and "free, by our decision" on a product line.
- **Rules:**
  - A manager sets, changes or ends either. Free cover needs a reason. The end date is optional.
  - When a product marked "support is included in the subscription" is added to a client, a cover "to confirm" is created with it. **The answer is then "to confirm", so work can start.** A manager confirms with the subscription's start date, or refuses, and then it is not covered.
  - A short list "Waiting for confirmation" shows them to managers, oldest first. Past the next working day they stand out.
  - "Where did you check it?" on confirming is optional (D-087).
  - No contract and no billing request is made, and the client stays out of the contract list.
- **Tests:** a new cloud client from "to confirm" to covered and to refused; cloud cover beside an annual contract for another product; the same product cannot have both; an officer without the permission; ending it keeps the history.

### CON-11 Free first year (S)

- **Delivers:** "Start the free year" on a product line that has no cover and never had any.
- **Rules (decision 2):** it starts on the installation date and lasts one year; the date is asked for if it is missing. No contract, no billing request. A product line gets it once. A yearly contract bought early starts, by default, the day after the free year ends.
- **Differs from the accepted screens:** they show the free year for the whole client; it is shown on the product line.
- **Tests:** installed on 29 February; installed two years ago (already over, so it is refused with a reason); a second product bought later; asked for twice.

### CON-5a Early release and grace (M)

- **Delivers:** start cover before payment, ask a manager for it, and keep cover for up to 30 days after it ends.
- **Release:** for the whole contract, or only for the lines added later. Cover starts today, or on the start date if that is later. An officer who may not release sees "Ask for early release" with a reason; managers see the request on the dashboard.
- **Grace:** from the day after the old cover ends, at most 30 days, also before it ends (decision 3). Once for each cover that ended. The renewal replaces it, and the grace days are inside the renewed year.
- **Monthly list:** releases, grace and free cover, by month, with person and reason. Trusted clients and waivers join it in M10.
- **Also (D-087):** only managers see the monthly list. Grace given after cover has ended still runs from the day after it ended, so those days count as covered.
- **Tests:** the 30th and 31st day; grace twice; a renewal that becomes active during grace; a request answered twice; the permission through the API, not only the button.

### CON-5b End cover before its date (S)

- **Why it is new:** the architecture plan lets a contract be cancelled with cover ending on a chosen date. No story built it.
- **Delivers:** "End early" for a whole contract or for single lines, with a date and a reason. Managers only.
- **Rules:** the date cannot be before today. Earlier days stay covered in the history. Refunds are recorded in Finance, as today; the page says so. A contract that was never active becomes "cancelled" at once.
- **Tests:** one line of three; today; a future date; the product can get new cover from the day after; the total of the contract does not change.

### CON-4 Add a site or product during the year (M)

- **Delivers:** the accepted "Add a site or product" window on an active contract.
- **Rules:** the new lines end with the contract unless staff change it. The price is suggested by CON-2. They wait for their own payment or release; the old lines do not change. A new site can be added in the window.
- **Several contracts at one site** need nothing special: each product line has its own cover.
- **Tests:** an addition paid later than the first sale; an addition on the last day; a product that is already covered elsewhere; two people adding at once; the old lines are identical before and after.

### CON-6 Renewals (M)

- **Delivers:** the Renewals page and the prepared renewal.
- **List:** cover that ends within 60 days or ended without a renewal, in the tabs yearly contracts, free first year, and cloud or free cover with an end date.
- **Renew** opens the form of CON-1d filled from the old contract, starting the day after it ends. It makes a new contract and never changes the old one. Lines of one client that end close together can be put into one renewal, and an end date can be aligned (decision 4).
- **Prices:** the form offers the old price of each line. If that was not for about a year (350 to 380 days), as for a line added during the year, it suggests a full-year price from the days, rounded to the nearest 100, and says what the old price was for (owner, December 29, 2026). Staff can change it.
- **Never twice:** the database allows one renewal of a line, not counting lost and cancelled ones.
- **"Not renewing"** with a reason takes a line off the list. Officers may do it (D-087). It is new: without it, clients that left two years ago stay on the list for ever, as the accepted screen shows.
- **Tests:** renewed late, the anniversary does not move; two people renewing at once; lines with different end dates in one renewal; a lost renewal can be made again; days 60 and 61.

### CON-7 SLA policies and support hours (M)

- **Delivers:** the settings page, and the choice of a policy on a contract.
- **Rules:** a policy has a first reply and a solution time for critical, high and normal. **A special SLA for one contract is another named policy,** such as "Priority", chosen on the contract page. Standard is used otherwise. Both policies and support hours show "not confirmed" until a manager confirms them. A policy in use can be archived but not deleted.
- **Not here:** the clocks themselves (SLA-1). Public holidays come from HRFlow (MSG-3).
- **Tests:** a first reply longer than the solution is refused; changing a policy does not change what M9 has stored on a ticket; permission.

### CON-8 Contracts dashboard (M)

- **Delivers:** the start page of Contracts.
- **Numbers in M5:** covered contracts, not covered yet, ending within 30 days. "Unpaid on sent invoices" arrives with BIL-3.
- **Needs attention:** early release asked, cloud cover to confirm, follow-up due, ending soon without a renewal, released but not paid. "No invoice asked" and "Refused by Finance" arrive with M6.
- **Officers also see "Released, not paid"** (D-087), so they know before a client calls.
- **Each line** opens the right page with one click, and only lines the person can act on are shown.
- **The count on HRFlow's home page** for Contracts is not part of this story: the way HRFlow asks Support is still an open question in the architecture plan. It needs its own story before M6.
- **Tests:** every kind of line appears and disappears; the numbers equal the lists they open; an empty day; a person who can only read.

### CON-9a Read and check the spreadsheet (M)

- **Delivers:** a template to download, and the preview that lists every problem. Nothing is saved.
- **One row per site and product.** Columns: client, site, product, bought through, billed to, contract reference, dates, currency, amount, situation, and the fields its situation needs.
- **Situations:** those in the implementation plan, plus "cloud subscription", "free first year" and "free, by our decision", which need no price. This loads the clients that have no contract, too.
- **"Invoice is in HRFlow"** is accepted, and its number is kept. Reading the amounts from HRFlow needs the link of M6, so the row is not covered until BIL-3 matches it or a manager releases it. The preview says so.
- **Safe reading:** `openpyxl` is new in the Support service. Read-only, values only, no formulas, at most 2,000 rows and 5 MB, and limits on the unpacked size.
- **Similar clients** are shown with a choice for each: the existing client, or a new one. An unknown product is an error, because products come from HRFlow.
- **Tests:** every error in the list; Arabic names; dates typed as text; a huge unpacked file; a formula; the accepted sample.

### CON-9b Import (M)

- **Delivers:** the confirm button and the result page.
- **Rules:** all or nothing, in one transaction. The missing clients, sites, products used, contracts and cover are created together, through the same functions as the screens. Importing never creates an invoice, payment or ledger entry.
- **Twice:** each row has a key (contract reference, site, product, start). The same file, or a corrected one, creates only what is missing; the preview says "already here".
- **Manager rows:** early release, grace, cloud and free cover need `contracts.cover.release`. Imported by someone else, they wait for a manager.
- **Real client data** is loaded only at go-live (CLD-7).
- **Tests:** the same file twice; a corrected file; two people importing at once; a failure on the last row leaves nothing; 2,000 rows in under a minute; different end dates in one contract.

### CON-12 Move a duplicate client (M)

- **Delivers:** a manager moves everything from a duplicate to the right client, after a preview.
- **Layout (D-087):** a step-by-step window: right client, sites, check.
- **What moves:** sites, contacts, products, contracts, cover, and every "billed to" and "bought through" that names the duplicate. Tickets join in M9.
- **Two sites that are the same place:** both clients usually have a "Main site". For each site the manager chooses "keep as a separate site" or "it is the same as ...".
- **The same product at the same site on both:** if their cover does not overlap, the lines are joined. If it does, the preview stops and names both; the manager ends one first (CON-5b).
- **Nothing is deleted.** The duplicate is archived with "moved to", and a search for its name leads to the right client. A link to its old page opens the right one.
- **Tests:** each kind of record; the overlap; a contract changed by someone else after the preview is refused; the duplicate is a distributor; numbers of records before and after are equal; it is one transaction.

## 5. Screens

All are drawn and approved: [M5 screens](mocks/round-1/m5-screens.md). Phone versions exist only for the contract list, contract page, client cover lines, answering an early release, "Waiting for confirmation" and the dashboard.

## 6. Do the stories cover what was approved?

| Approved line | Story |
|---|---|
| CON-1: a deal with client, products, amounts, owner, follow-up, file; allowed steps; "Lost" with a reason | CON-1b, 1c, 1d, 10 |
| CON-1: Clients page opens on clients with a contract or deal; missing products are added; "billed to" filled in | CON-1b, 1c, 1d |
| CON-2: per line or one total that adds up exactly | CON-2 |
| CON-3: covered today, per product, no overlap, every answer stored with its reason | CON-1a, 3a, 3b |
| CON-4: separate contracts, additions, suggested price | CON-2, 4 |
| CON-5: release, grace, reason, monthly list, managers only | CON-5a |
| Architecture plan: cancel, with cover ending on a chosen date | CON-5b |
| CON-6: 60 days, grouped, aligned, never twice, day after the old one | CON-6 |
| CON-7: targets per priority, special ones for a contract, "not confirmed" | CON-7 |
| CON-8: expiring, follow-ups, released but unpaid | CON-8 |
| CON-8: not invoiced | Later: BIL-1 and BIL-3 in M6 |
| CON-9: preview, errors, nothing twice, how it was billed | CON-9a, 9b |
| CON-9: amounts and payment read from HRFlow | Later: BIL-3 in M6 |
| CON-10 to CON-13 | CON-10, 11, 12, 13 |

## 7. Not in M5

- **Asking Finance for an invoice, and payment:** M6.
- **On-demand work, trusted clients and waivers:** M10. The tables allow on-demand cover, but nothing creates it yet.
- **SLA clocks:** M10.
- **Tickets on the client's page:** M9.
- **Real contracts:** loaded only at go-live, after M10.

## 8. Demo at the end of M5

On the test stack, with made-up clients:

1. A deal is recorded with only a client, an owner and a follow-up date. Later it gets products and a price, and is marked as agreed. It is not covered yet.
2. An officer asks for early release. A manager releases it with a reason, and the client's page shows it as covered.
3. One client has a cloud product through a distributor, a product under contract and one without cover. Each line shows the right answer and why.
4. A new cloud client waits for confirmation. A manager confirms the subscription.
5. A second contract for a product that is already covered is refused, and the message names the first one.
6. A site is added in the middle of the year with a suggested price. The old lines do not change.
7. A contract that ended is given grace, then renewed. The anniversary does not move.
8. A spreadsheet with mistakes shows every problem. The corrected one is imported twice, and the second time creates nothing.
9. A duplicate client is moved to the right one, and nothing is lost.
10. The main path of M3 is repeated.
