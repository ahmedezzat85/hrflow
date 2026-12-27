# M3 story plans: clients and sites

**Status:** Written December 27, 2026. The owner accepted the four decisions in section 1 the same day (D-080). Regrouped the same day from 14 stories to 11 with a shorter chain, so that more can be built at once; the content did not change. No M3 code is written. Coding starts after M2 is accepted and the owner gives the go-ahead.
**Read first:** [architecture-plan.md](architecture-plan.md) ("Messages between HRFlow and the Support service", "Customers", section 6), [implementation-plan.md](implementation-plan.md) (M3), [round 1 screens](mocks/round-1/README.md).

This page splits the six M3 stories into small ones, one pull request each. The working rules are in `AGENTS.md`, "Delivery rules for milestones". The approved rules are not repeated here.

## 1. Decisions of the owner

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | Which HRFlow customers appear in the client list? | All of them, except group companies and those marked "distributor only". Nobody has to add existing clients again | CLI-1 |
| 2 | Is a distributor also a customer in HRFlow? | Yes. A contract can be billed to the distributor, and HRFlow can only invoice a customer. One company can be both a distributor and a client | CLI-5 |
| 3 | The accepted screens show cover, open balance and "they owe us". Cover arrives in M5 and payments in M6. What does M3 show? | Leave these columns and tabs out until their data exists. A zero or "not covered" would be wrong, and staff would believe it | CLI-1, CLI-5 |
| 4 | The architecture plan lets a manager move a duplicate client's sites and agreements to the right client. No story builds it. Where does it go? | A new story in M5, CON-12, before the real contracts are imported. In M3 a duplicate has little to move | CON-12 |

## 2. The small stories

| Story | Size | Depends on | Design round 1 |
|---|---|---|---|
| MSG-3a Base for M3 | M | M2 | No |
| MSG-3b HRFlow sends its changes | M | 3a | No |
| MSG-3c Support keeps copies | M | 3a | No |
| MSG-3d Send everything and repair | M | 3b, 3c | No |
| CLI-1 Client list and page | M | MSG-3a | Drawn |
| CLI-2 Sites and contacts | M | CLI-1 | **Not drawn** |
| CLI-3a Similar clients | M | MSG-3a | **Not drawn** |
| CLI-3b Finance review in HRFlow | M | MSG-3a | **Not drawn** |
| CLI-3c New client | M | CLI-1, 3a, 3b | Drawn in part |
| CLI-4 Supported products | S | MSG-3a | Drawn, differs |
| CLI-5 Distributors | M | CLI-3c | Drawn in part |

**Order:** MSG-3a goes first and alone. After it is merged, six stories need only `main`: MSG-3b, MSG-3c, CLI-1, CLI-3a, CLI-3b and CLI-4. The longest chain is four: MSG-3a, CLI-1, CLI-3c, CLI-5. CLI-3b must be on `main` before CLI-3c, so that no unreviewed client can be invoiced.

**Two builders** (the working rules are in `AGENTS.md`, "Delivery rules for milestones"):

| Builder | Stories, in order |
|---|---|
| A: HRFlow and messages | MSG-3b, CLI-3b, MSG-3c, MSG-3d |
| B: Support pages | CLI-1, CLI-3a, CLI-4, CLI-2, CLI-3c, CLI-5 |

A story whose screens are not approved is skipped, and the next one in the list starts.

**Checkpoints for the owner** (rules in [implementation-plan.md](implementation-plan.md), section 2a):

| Checkpoint | Ready when these are on `main` |
|---|---|
| 3.1 Clients arrive, sites and contacts | MSG-3b, MSG-3c, CLI-1, CLI-2 |
| 3.2 A new client, and its review by Finance | CLI-3a, CLI-3b, CLI-3c, CLI-4 |
| M3 demo (section 8) | All stories |

## 3. Rules for every story

- **The rules of M2** apply: [m2-story-plans.md](m2-story-plans.md), section 3. HRFlow writes no message while the link is off, migrations only add, test data is made up.
- **HRFlow owns** the customer's name, legal name, tax number and billing address. **Support owns** the Arabic name, city, note for staff, sites, contacts, distributor and installation date. Support shows HRFlow's fields read-only and says where to change them.
- **Permissions:** reading needs `contracts.client.read`; every change needs `contracts.client.write`. Both exist from SIGN-1a. The review in HRFlow needs `finance.customer.write`.
- **Every change is audited** with the person, and every editable record has a version number.
- **Logs hold ids only,** never the name, phone, email or tax number of a client or contact.
- **The same pages serve both apps.** They open from the Directory group in either menu.
- **Nothing is deleted.** Clients, sites and contacts are archived.
- **No patient information.** Free-text fields say so under the field.

## 4. Stories

### MSG-3a Base for M3 (M)

- **Delivers:** what the other stories share, so that they can start from `main` at the same time. No screen and no behaviour that a user can see.
- **HRFlow migration:** `public_id` (random UUID, filled for existing rows) and `record_version` on customers and products; `record_version` on users (`public_id` comes from SIGN-2b); a one-row counter for the holiday list; `needs_review` (existing customers: no), reviewed by and reviewed at on customers.
- **Support migration:**

| Table | Holds |
|---|---|
| `clients.customer_ref`, `clients.product_ref` | Copies from HRFlow, with the version received |
| `service.staff_ref`, `service.holiday_ref` | Copies from HRFlow, with the version received |
| `clients.client_detail` | One row per client: Arabic name, city, note for staff, "distributor" and "distributor only" marks, bought through, installation date, cleaned name for search, version |
| `clients.client_site` | Client, name, city, address, time zone, note, archived, version |
| `clients.client_contact` | Client, optional site, name, job title, phone, email, main contact, archived, version |
| `clients.product_setting` | "We support this" and "invoice its support as" |

- **Search extension:** the Support migration turns on PostgreSQL's `pg_trgm`, used by CLI-3a.
- **Message contracts** in `platform_kit`: the four of MSG-3b, and `customer.create_requested` v1 of CLI-3b, each with an example that both services test against.
- **Cleaning of names** for search and comparison, for English and Arabic: vowel marks and the long dash are removed, and the forms of alef, ya and ta marbuta count as the same letter. HRFlow does not import `platform_kit` while the link is off, so it has its own copy. Both are tested against one shared list of examples.
- **Settings:** none are expected. If one is needed, it is added here to all templates.
- **Tests:** both migrations on a throwaway PostgreSQL copy; every column has its audit rule; the runtime login can write the Support tables; HRFlow behaves as before.

### MSG-3b HRFlow sends its changes (M)

- **Delivers:** a message for every change to a customer, product, staff member or public holiday.
- **Messages:** the contracts are in MSG-3a.

| Message | Content | Never sent |
|---|---|---|
| `customer.changed` v1 | Name, legal name, tax number, billing address, country, contact email and phone, active, group company, review state | Notes, salesperson, commission, withholding, payment terms, balances |
| `product.changed` v1 | Name, code, type, active | Price, bank account |
| `staff.changed` v1 | Name, company email, active | Role, employee link, any HR data |
| `holidays.changed` v1 | The whole list: name, first day, last day | Who created it |

- **One place writes the messages:** a database session listener that sees these four tables, not a call in each screen's code. Customers and products are saved by repositories that commit by themselves, and users change in several places, so separate calls would be forgotten. The message is written in the same transaction as the change.
- **Versions rise on every change to a sent field, also while the link is off.** Otherwise the first "send everything" could carry an old number. A change to a field that is not sent (a note, a commission) sends nothing.
- **Holidays are sent as one list,** because HRFlow deletes a holiday for good and a deleted row can carry no version.
- **Tests:** create, edit, archive and restore each send one message; a rollback sends none; a deleted holiday disappears from the list; an email changed on the employee page reaches `staff.changed`; the fields in "Never sent" are absent; link off writes nothing.
- **Risk:** code that changes these tables with direct SQL skips the listener. `be/db.py` has one such old line, which only fills empty values. A test fails if new code in `be/` adds another.

### MSG-3c Support keeps copies (M)

- **Delivers:** Support's own copies, usable while HRFlow is down.
- **Changes:** handlers for the four messages. They are built against the contract examples, so this story does not wait for MSG-3b.
- **Rules:** each module registers its own handlers, so the `service` module does not import `clients` (BASE-2). A copy keeps HRFlow's version number. An archived customer stays visible as archived, with its sites and history. Copies are changed only by messages, never by a screen.
- **Tests:** a repeated message changes nothing; an older message arriving late changes nothing; an unknown customer is added.

### MSG-3d Send everything and repair (M)

- **Delivers:** a first fill for an empty copy, and a repair for a damaged one.
- **Problem to solve:** the receiver built in M1 ignores a message whose version it already holds. That is right for repeats, but a damaged copy has the right version and the wrong content, so sending the same messages again would repair nothing.
- **Approach:** Support asks, HRFlow answers in pages: `GET /internal/v1/snapshot/{kind}` for customers, products, staff and holidays, added to the list of allowed service calls. Support runs it with a command and applies a row when its version is **equal or newer**. The rule for normal messages does not change.
- **After HRFlow is restored from a backup,** its version numbers are lower than Support's, and every new change would be ignored without any error. A separate option, `--after-restore`, first forgets the versions held for that kind. The steps go into the runbook.
- **Records Support has and HRFlow does not** are listed for a person to check. They are never deleted. A client created in Support is sent again.
- **Tests:** a change in HRFlow appears in Support within a minute on the test stack; an empty copy is filled; a copy damaged by hand is repaired; a change made during the run is not lost; an interrupted run can be started again; after a simulated HRFlow restore, new changes arrive again; only Support may call it.

### CLI-1 Client list and page (M)

- **Delivers:** the client list with search, and one page per client with HRFlow's details (read-only), Support's details, sites and contacts.
- **Search:** name, legal name, Arabic name and city, on the cleaned text of MSG-3a, so the list stays fast. Search by site is added in CLI-2, by distributor in CLI-5.
- **Left out until M5 and M6 (decision 3):** the cover tabs, "Cover today" and "Open balance". The "Bought through" filter arrives with CLI-5.
- **Client page:** shows "Waiting for Finance" while the client is not reviewed. The city, Arabic name and note can be edited here. Tickets, contracts and cover are added by their own milestones; no empty boxes are shown for them.
- **Two people editing,** used by every form after this: the second save is refused, and the screen shows what the other person changed. Their own text is kept, so they can save again.
- **States:** no clients yet, nothing found, loading, HRFlow unavailable (the list still works).
- **Tests:** Arabic spelling variants find the same client; an archived client is hidden unless asked for; group companies are absent; a person without the permission is refused by the API; both apps open the same page; the editing conflict; keyboard, light and dark, phone width.

### CLI-2 Sites and contacts (M)

- **Delivers:** add, edit and archive a site or a contact on the client page.
- **Sites:** the time zone is chosen from a list; Cairo is the default. The name is unique among a client's active sites. An archived client accepts no new site.
- **Contacts:** one main contact per client, and choosing another moves the mark. A name and a phone are required, as in the accepted form. The email is optional. These contacts are not sent to HRFlow.
- **Archiving** asks for confirmation and keeps the history. M5 and M9 add their own checks: no archiving with active cover or open tickets.
- **Tests:** the editing conflict; an invalid time zone refused; an archived site stays on old records; always at most one main contact, also when two people change it at once; phone numbers from other countries; the audit holds old and new values.

### CLI-3a Similar clients (M)

- **Delivers:** while typing a new client, the existing ones that look the same.
- **Search:** Support's copies, including archived and unreviewed ones, so it works while HRFlow is down. It compares the cleaned name (MSG-3a), close spellings (PostgreSQL `pg_trgm`), the legal name, the tax number and the phone.
- **Limit:** the same hospital written once in Arabic and once in English is not found by name. The tax number or phone finds it, so the form suggests filling one of them.
- **Rules:** a similar name is a warning with "Open this client" and "It is a different client". An identical tax number needs a reason to continue, and the reason is audited.
- **Tests:** spelling variants in both languages; `pg_trgm` finds Arabic on the PostgreSQL image we use (it depends on the database's language setting); different clients with a common word such as "Hospital" do not flood the list.

### CLI-3b Finance review in HRFlow (M)

- **Delivers:** HRFlow accepts a client created in Support, marks it "needs review", and refuses to send its invoices until Finance has checked it.
- **Changes:** a handler for `customer.create_requested` v1 with name, legal name, tax number, address and contact. Support chooses the UUID.
- **Rules:**
  - The same request twice creates one customer, by message id and by UUID.
  - A name that already exists is **not** refused. The customer is created and marked as a possible duplicate, because Support already uses it. Finance decides.
  - `send_invoice` in `invoices_service.py` is the only place that sends an invoice today. It refuses while the customer needs review, and says why. Drafts are allowed.
  - Finance completes the details and presses "Mark as reviewed". That sends `customer.changed`, and Support stops showing "Waiting for Finance".
  - If it is a duplicate, Finance archives it. Its sites are moved with CON-12 in M5.
- **Arabic names in HRFlow's own duplicate check:** `find_duplicate_candidates` in `customers_repository.py` removes every character except English letters and digits, so an Arabic name becomes empty and two identical Arabic names never match. It uses the cleaning of MSG-3a instead.
- **HRFlow screens:** a "Needs review" mark and filter on the Customers page, and the button. Mock mode supports them.
- **Tests:** a repeated request; a clash of names; sending refused before the review and allowed after; existing customers and their invoices behave as before; a person without `finance.customer.write` cannot review; Arabic variants match, and an empty name never matches another empty one; with the link off, only the duplicate check changes.

### CLI-3c New client (M)

- **Delivers:** the "New client" form. The client can be used at once.
- **Rules:** the client, its main contact and the message to HRFlow are saved in one transaction. The client's first copy has version 0, so HRFlow's answer replaces it. Pressing "Save" twice creates one client.
- **If HRFlow does not answer:** the client works in Support and shows "Waiting for Finance". The message is retried for 24 hours, then parked with an alert, as built in M1.
- **Tax number and address** are optional and added to the form. The accepted "New distributor" form already has them.
- **"Bought through"** appears with CLI-5.
- **Tests:** HRFlow stopped while saving, then started; the double press; the similar-client warning; a refused message shows on the client's page.

### CLI-4 Supported products (S)

- **Delivers:** the products from HRFlow with two settings: "we support this" and "invoice its support as" (another HRFlow product).
- **Changes:** the two settings live in `clients.product_setting`, apart from the copied fields, so a message never overwrites them.
- **Rules:** nothing is supported until someone says so. "Invoice its support as" offers active products only. If the chosen product is archived later, the page shows a warning. Products are added in HRFlow, and the page says so.
- **Differs from the accepted screen, and this plan wins:** no "Add product", and HRFlow's product type instead of "Family". Versions come with SYS-1.
- **Tests:** a renamed product keeps its settings; an archived product cannot be chosen; the change is audited.

### CLI-5 Distributors (M)

- **Delivers:** the list of distributors, one distributor's page, "New distributor", and on each client "Bought through" and an optional installation date.
- **Distributors:** a distributor is a customer (decision 2), so "New distributor" uses the same similar-name check, message and Finance review as a new client. An existing customer can be marked as a distributor.
- **Bought through:** a distributor, or direct from us. It is on the client's page, in the "New client" form and in the list's filter and search. A client cannot be bought through itself. Existing clients start as "Not set", which is not the same as "direct".
- **Installation date:** it starts nothing in M3; the free first year is CON-11.
- **Left out until M6 (decision 3):** "They owe us".
- **Tests:** marking an existing customer; one company as both; the number of clients is right after a change; a distributor with clients cannot lose its mark; "Not set" and "direct" stay different; an archived distributor stays on its old clients.

## 5. Screens still to draw

The [round 1 screens](mocks/round-1/README.md) cover the lists, the client page and the "New" forms. These are missing, and a story marked "Not drawn" waits for the owner's approval of its screens:

| Screen | Story |
|---|---|
| Add and edit a site; archive a site | CLI-2 |
| "Someone else changed this" warning, used by every form | CLI-2 |
| Add and edit a contact; choose the main contact | CLI-2 |
| Similar clients warning, and the stronger one for the same tax number | CLI-3a |
| HRFlow Customers page: "Needs review" mark, filter and "Mark as reviewed" | CLI-3b |
| Client page: "Waiting for Finance"; edit city, Arabic name and note | CLI-1 |
| Client form: tax number and address | CLI-3c |
| Edit "Bought through" and installation date | CLI-5 |
| Supported products with the two settings | CLI-4 |
| Client and distributor lists without cover and money columns | CLI-1, CLI-5 |

## 6. Do the stories cover what was approved?

| Approved line | Story |
|---|---|
| MSG-3: a change appears within a minute | MSG-3b, 3c, 3d |
| MSG-3: "Send everything" fills an empty copy and repairs a damaged one | MSG-3d |
| MSG-3: only name, email and active state for staff | MSG-3b |
| CLI-1: search by name, including Arabic; Finance details read-only | CLI-1 |
| CLI-2: time zone, warning for two editors, archiving keeps history | CLI-1, CLI-2 |
| CLI-3: similar names and tax numbers first | CLI-3a, 3b |
| CLI-3: Finance sees "needs review"; no invoice sent before that | CLI-3b, 3c |
| CLI-4: "we support this" and "invoice its support as" | CLI-4 |
| CLI-5: distributors with contacts and clients; "bought through"; installation date | CLI-5 |
| CLI-5: the distributor's unpaid amount | Later: BIL-3 in M6 |
| CLI-5: contracts and charges "billed to" the distributor | Later: CON-1 in M5 and PAY-1 in M10 |

## 7. Not in M3

- **Cover, contracts, tickets and money** on the client pages: M5, M6 and M9.
- **The list of all sites** with versions: M8.
- **Moving a duplicate client's records** to the right client: CON-12 in M5.
- **Loading clients from a spreadsheet:** CON-9. Existing clients arrive from HRFlow.
- **Real client data and turning the link on in production:** no part of M3 does either.

## 8. Demo at the end of M3

On the test stack, with made-up clients:

1. A customer added in HRFlow appears in Contracts within a minute, and can be found by its Arabic name in two spellings.
2. A support agent adds a site and a contact. Two people edit the same site, and the second gets a warning.
3. HRFlow is stopped. The agent adds a new client, sees a similar one first, and continues. The client can be used at once.
4. HRFlow starts. Finance sees the client as "Needs review". Sending its invoice is refused, then works after the review.
5. A client is marked as bought through a distributor, and appears on the distributor's page.
6. A copy is damaged on purpose, and "send everything" repairs it.
