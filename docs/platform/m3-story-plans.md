# M3 story plans: clients and sites

**Status:** Written December 27, 2026. Changed December 28, 2026: clients and payers are separate, and cover belongs to each product (D-083). HRFlow's customers are no longer copied, Finance no longer reviews new clients (CLI-3b was removed), and CLI-6 is new. Later the same day, the search was split from its screens, so that building does not wait for design. The client search box (D-085) and the client, site, contact, product and distributor screens (D-086) are approved. No M3 code is written. The owner accepted M2 on December 28, 2026, so M3 can start.
**Read first:** [architecture-plan.md](architecture-plan.md) ("Messages between HRFlow and the Support service", "Clients, products and payers", section 6), [implementation-plan.md](implementation-plan.md) (M3), [round 1 screens](mocks/round-1/README.md).

This page splits the seven M3 client stories into small ones, one pull request each, and adds SIGN-6f, the Home page redesign (D-088). The working rules are in `AGENTS.md`, "Delivery rules for milestones". The approved rules are not repeated here.

## 1. Decisions of the owner

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | Which HRFlow customers appear in the client list? | None (D-083, December 28, 2026; replaces "all of them"). Clients are added in the new apps or imported (CON-9). Finance matches a payer to a customer at the first invoice (BIL-7) | CLI-1, CLI-3c |
| 2 | Is a distributor also a customer in HRFlow? | Only once it is billed (D-083). Until then it is a company in the client list, like a hospital. One company can be both a distributor and a client | CLI-5 |
| 3 | The accepted screens show cover, open balance and "they owe us". Cover arrives in M5 and payments in M6. What does M3 show? | Leave these columns and tabs out until their data exists. A zero or "not covered" would be wrong, and staff would believe it | CLI-1, CLI-5 |
| 4 | The architecture plan lets a manager move a duplicate client's sites and agreements to the right client. No story builds it. Where does it go? | A new story in M5, CON-12, before the real contracts are imported. In M3 a duplicate has little to move | CON-12 |

## 2. The small stories

| Story | Size | Depends on | Design round 1 |
|---|---|---|---|
| MSG-3a Base for M3 | M | M2 | No |
| MSG-3b HRFlow sends its changes | M | 3a | No |
| MSG-3c Support keeps copies | S | 3a | No |
| MSG-3d Send everything and repair | M | 3b, 3c | No |
| CLI-1a Search for clients | S | MSG-3a | No screen |
| CLI-1b Search box and client page | M | CLI-1a | Approved |
| CLI-2 Sites and contacts | M | CLI-1b | Approved |
| CLI-3a Similar clients | S | MSG-3a | No screen |
| CLI-3c Add a client | M | CLI-1b, 3a | Approved |
| CLI-4 Supported products | S | MSG-3a | Approved |
| LOOK-1 Same look as HRFlow | M | CLI-2 | Approved |
| CLI-6 Products a client uses | M | LOOK-1, CLI-4 | Approved |
| CLI-5 Distributors | S | CLI-6 | Approved |
| SIGN-6f Home page redesign | M | M2 | [Approved](mocks/round-0/home.md) (D-088) |

The number CLI-3b is not used again.

**Order:** MSG-3a goes first and alone. After it is merged, four stories need only `main` and no screens: MSG-3b, MSG-3c, CLI-1a and CLI-3a. CLI-4 needs only `main` too; its screen is approved. The longest chain is five: MSG-3a, CLI-1a, CLI-1b, CLI-6, CLI-5. That is one more than the delivery rule allows, on purpose: CLI-1a was split from CLI-1b so that it can be built while the screens are drawn. LOOK-1 was added at checkpoint 3.1 (December 28, 2026) and comes before CLI-6, which makes the chain six, because every later screen copies its styles.

SIGN-6f changes only HRFlow's Home page. It needs no other M3 story and can be built at any time.

**Two builders** (the working rules are in `AGENTS.md`, "Delivery rules for milestones"):

| Builder | Stories, in order |
|---|---|
| A: messages, products, Home | MSG-3b, MSG-3c, CLI-4, MSG-3d, SIGN-6f |
| B: clients | CLI-1a, CLI-3a, CLI-1b, CLI-3c, CLI-2, LOOK-1, CLI-6, CLI-5 |

A story whose screens are not approved is skipped, and the next one in the list starts.

**Checkpoints for the owner** (rules in [implementation-plan.md](implementation-plan.md), section 2a):

| Checkpoint | Ready when these are on `main` |
|---|---|
| 3.0 Home page | SIGN-6f |
| 3.1 Clients, sites and contacts | CLI-1a, CLI-1b, CLI-2, CLI-3a, CLI-3c. The owner looks again after LOOK-1 |
| 3.2 Products a client uses | MSG-3b, MSG-3c, CLI-4, CLI-6 |
| M3 demo (section 8) | All stories |

## 3. Rules for every story

- **The rules of M2** apply: [m2-story-plans.md](m2-story-plans.md), section 3. HRFlow writes no message while the link is off, migrations only add, test data is made up.
- **Support owns** everything about a client. It never shows, copies or changes HRFlow's customers. **HRFlow owns** products, staff and holidays; Support shows its copies read-only.
- **Permissions:** reading needs `contracts.client.read`; every change needs `contracts.client.write`. Both exist from SIGN-1a.
- **Every change is audited** with the person, and every editable record has a version number.
- **Logs hold ids only,** never the name, phone, email or tax number of a client or contact.
- **The same pages serve both apps.** Contracts opens them from its Directory group, Support Desk from its search box.
- **Nothing is deleted.** Clients, sites and contacts are archived.
- **No patient information.** Free-text fields say so under the field.
- **Readable from the start,** on every screen of Contracts and Support Desk, in light and dark, so that M12 does not have to repair them:
  - Normal text has a contrast of 4.5 or more against what is behind it. `--ink-faint` does not reach this (2.5 to 4.0), so it is never used for text; use `--ink-muted`.
  - Input outlines have a contrast of 3 or more. Today's `--fv-input-border` has about 1.3 in light and 1.6 in dark, so CLI-1b adds one new token, `--field-outline`, to `tokens.css`: `#7f8db6` in light, `#6a7db8` in dark. Only the new apps use it for now; HRFlow's own screens change in M12.
  - No text is smaller than 12px, except on the left strip.
  - A browser test measures all three on each new screen, in both themes.
- **The same look as HRFlow,** on every screen of Contracts and Support Desk. A person who moves between them should not notice a change. Colours alone are not enough: fonts, sizes, spacing and corners follow the table in LOOK-1. A new screen uses the shared styles and adds no sizes of its own. Where this rule and readability differ, readability wins.

## 4. Stories

### SIGN-6f Home page redesign (M)

**Story:** As a staff member who may use more than one app, I want Home to show my apps as large, clear cards with what waits for me, so that I see where work is and get there with one click.

- **Delivers:** the [approved Home design](mocks/round-0/home.md) in HRFlow (`fe/`), replacing the look built by SIGN-6c and 6e. Sizes, colours, icons and states are on that page and are not repeated here.
- **Changes:** `home-screen.html`, `home.js`, `home.css` and their tests. No backend change, no migration, no new token.

**Acceptance points**

1. Only the person's own apps show, in the order Contracts, Support Desk, Finance, Payroll, HR, System. Who gets Home, and which cards, stays as SIGN-6c decided.
2. Each card has one target, which covers the whole card. Waiting lines are no longer separate links.
3. 2 cards are large and in one row; 3 to 6 use the grid. Cards in a row have the same height. Six cards fit at 1440 x 860 without scrolling.
4. Finance, Payroll, HR and System show their waiting lines, "Nothing is waiting for you", "Checking what is waiting...", or "Cannot be checked" with Try again, from `GET /api/home/waiting` as today. After a failed count the card still opens the app, and focus stays on that card.
5. Contracts and Support Desk show no count and no empty-looking gap.
6. A person with no app sees "No apps yet" with "Check again", which asks the server again. Sign out stays in the account menu.
7. The account menu is today's, unchanged.
8. The greeting uses the first name. A long name is cut with an ellipsis in the top bar and wraps in the greeting; an Arabic name reads correctly; with no name the greeting has none.
9. Keyboard: Tab goes through the cards in order, then Try again where it shows. Focus is always visible. Reduced motion stops the movement.
10. At 375 wide the cards are in one column with nothing cut off, and the account button is 44px.
11. Light and dark: text contrast is 4.5 or more, and no text is smaller than 12px. A browser test measures both.

**Tests:** cards for each suggested role; 2, 3, 4, 5 and 6 cards; each waiting state; both themes; keyboard; phone width; the existing Home tests updated to the new page.

**Not in this story:** counts for Contracts and Support Desk, and "Cannot be reached" on their cards. HRFlow has no way to ask Support yet ([architecture-plan.md](architecture-plan.md), open questions). Also not: grey card outlines while apps load, and any change to the left strip or to where an app opens.

**Note:** 4 and 5 cards are not drawn. The layout rule is on the design page; check them at checkpoint 3.0.

### MSG-3a Base for M3 (M)

- **Delivers:** what the other stories share, so that they can start from `main` at the same time. No screen and no behaviour that a user can see.
- **HRFlow migration:** `public_id` (random UUID, filled for existing rows) and `record_version` on products; `record_version` on users (`public_id` comes from SIGN-2b); a one-row counter for the holiday list. The customers table does not change.
- **Support migration:**

| Table | Holds |
|---|---|
| `clients.client` | One row per hospital, clinic or distributor: public id, name, Arabic name, legal name, tax number, address, city, phone, note for staff, "added as a distributor", cleaned name for search, archived, version. Only the name is required |
| `clients.client_site` | Client, name, city, address, time zone, note, archived, version |
| `clients.client_contact` | Client, optional site, name, job title, phone, email, main contact, archived, version |
| `clients.client_product` | Client, site, product, how it was bought (through a distributor, direct, not set), that distributor, optional installation date, archived, version. One active row per site and product |
| `clients.recent_client` | Person, client, last opened. For the search box; it is not audited |
| `clients.product_ref` | Copy from HRFlow, with the version received |
| `clients.product_setting` | "We support this", "support is included in the subscription" and "invoice its support as" |
| `service.staff_ref`, `service.holiday_ref` | Copies from HRFlow, with the version received |

- **Search extension:** the Support migration turns on PostgreSQL's `pg_trgm`, used by CLI-3a.
- **Message contracts** in `platform_kit`: the three of MSG-3b, each with an example that both services test against.
- **Cleaning of names** for search and comparison, for English and Arabic: vowel marks and the long dash are removed, and the forms of alef, ya and ta marbuta count as the same letter. HRFlow's own duplicate check gets the same cleaning in BIL-7.
- **Settings:** none are expected. If one is needed, it is added here to all templates.
- **Tests:** both migrations on a throwaway PostgreSQL copy; every column has its audit rule; the runtime login can write the Support tables; HRFlow behaves as before.

### MSG-3b HRFlow sends its changes (M)

- **Delivers:** a message for every change to a product, staff member or public holiday.
- **Messages:** the contracts are in MSG-3a.

| Message | Content | Never sent |
|---|---|---|
| `product.changed` v1 | Name, code, type, active | Price, bank account |
| `staff.changed` v1 | Name, company email, active | Role, employee link, any HR data |
| `holidays.changed` v1 | The whole list: name, first day, last day | Who created it |

- **One place writes the messages:** a database session listener that sees these three tables, not a call in each screen's code. Products are saved by a repository that commits by itself, and users change in several places, so separate calls would be forgotten. The message is written in the same transaction as the change.
- **Versions rise on every change to a sent field, also while the link is off.** Otherwise the first "send everything" could carry an old number. A change to a field that is not sent (a price) sends nothing. Customers send nothing at all.
- **Holidays are sent as one list,** because HRFlow deletes a holiday for good and a deleted row can carry no version.
- **Tests:** create, edit, archive and restore each send one message; a rollback sends none; a deleted holiday disappears from the list; an email changed on the employee page reaches `staff.changed`; the fields in "Never sent" are absent; link off writes nothing.
- **Risk:** code that changes these tables with direct SQL skips the listener. `be/db.py` has one such old line, which only fills empty values. A test fails if new code in `be/` adds another.

### MSG-3c Support keeps copies (S)

- **Delivers:** Support's own copies, usable while HRFlow is down.
- **Changes:** handlers for the three messages. They are built against the contract examples, so this story does not wait for MSG-3b.
- **Rules:** each module registers its own handlers, so the `service` module does not import `clients` (BASE-2). A copy keeps HRFlow's version number. An archived product stays visible as archived on the clients that use it. Copies are changed only by messages, never by a screen.
- **Tests:** a repeated message changes nothing; an older message arriving late changes nothing; an unknown product is added.

### MSG-3d Send everything and repair (M)

- **Delivers:** a first fill for an empty copy, and a repair for a damaged one.
- **Problem to solve:** the receiver built in M1 ignores a message whose version it already holds. That is right for repeats, but a damaged copy has the right version and the wrong content, so sending the same messages again would repair nothing.
- **Approach:** Support asks, HRFlow answers in pages: `GET /internal/v1/snapshot/{kind}` for products, staff and holidays, added to the list of allowed service calls. Support runs it with a command and applies a row when its version is **equal or newer**. The rule for normal messages does not change.
- **After HRFlow is restored from a backup,** its version numbers are lower than Support's, and every new change would be ignored without any error. A separate option, `--after-restore`, first forgets the versions held for that kind. The steps go into the runbook.
- **Records Support has and HRFlow does not** are listed for a person to check. They are never deleted.
- **Tests:** a change in HRFlow appears in Support within a minute on the test stack; an empty copy is filled; a copy damaged by hand is repaired; a change made during the run is not lost; an interrupted run can be started again; after a simulated HRFlow restore, new changes arrive again; only Support may call it.

### CLI-1a Search for clients (S)

- **Delivers:** the API behind the search box. No screen.
- **Finds** by name, Arabic name, legal name and phone (the client's or a contact's), on the cleaned text of MSG-3a. With no text it returns the clients this person opened last.
- **Tests:** Arabic spelling variants find the same client; a phone number finds its client, with and without the country code; an archived client is hidden unless asked for; an answer within half a second with 5,000 made-up clients; one person never sees another's last-opened list; a person without the permission is refused.

### CLI-1b Search box and client page (M)

- **Delivers:** one search box used everywhere a client is chosen, and one page per client with its details, sites and contacts.
- **Search box:** uses CLI-1a and works from the keyboard alone.
- **Approved design (D-085):** one list under the field, on the [round 1 page](mocks/round-1/README.md#client-search-box). It is one shared component, with these rules:
  - **One row per client:** initials, name, Arabic name, then city, phone and main contact. The list is headed "Opened last" before typing, then the number of clients found.
  - **Keyboard:** the first client found is highlighted, or "Add as new" when there is none. Up and down move, Enter chooses, Escape clears the text. The keys are shown under the list, except on a phone.
  - **Site:** asked after the client is chosen, and only when the client has several.
  - **A phone number that finds nobody:** the box asks for the name, and fills the number into the new client's optional phone.
  - **Phone width:** the window fills the screen and the list is the same. Long rows are cut with an ellipsis.
  - **Accessibility:** the field is a combobox and the list a listbox, so a screen reader hears the highlighted row. The mock-up is a picture of each state and does not show this.
- **Readability base:** the token `--field-outline` and the browser test of section 3, which later stories reuse. HRFlow looks the same as before.
- **Clients page in Contracts:** search, and the clients added last. **From CON-1c it opens on clients with a contract or a proposed deal**; all others are found by search. A **New client** button opens the name-only window (D-086). Support Desk has no Clients page in its menu; it has "Find a client" in the top bar.
- **Left out until M5 and M6 (decision 3):** cover, contracts and "Open balance".
- **Client page:** every field can be edited here. Tickets, contracts and cover are added by their own milestones; no empty boxes are shown for them. The site is shown only when the client has more than one.
- **Two people editing,** used by every form after this: the second save is refused, and the screen shows what the other person changed. Their own text is kept, so they can save again.
- **States:** no clients yet, nothing found, loading.
- **Tests:** a slow answer never replaces a newer one; a person without the permission is refused by the API; both apps open the same page; it works while HRFlow is stopped; the editing conflict; keyboard, light and dark, phone width.

### CLI-2 Sites and contacts (M)

- **Delivers:** add, edit and archive a site or a contact on the client page.
- **Sites:** a client's first site is created by itself (CLI-3c). When a second is added, both are shown and named. The time zone is chosen from a list; Cairo is the default. The name is unique among a client's active sites. An archived client accepts no new site.
- **Contacts:** one main contact per client, and choosing another moves the mark. A name and a phone are required, as in the accepted form. The email is optional. These contacts are not sent to HRFlow. A distributor's people are contacts of the distributor.
- **Archiving** asks for confirmation and keeps the history. M5 and M9 add their own checks: no archiving with active cover or open tickets.
- **Tests:** the editing conflict; an invalid time zone refused; an archived site stays on old records; always at most one main contact, also when two people change it at once; phone numbers from other countries; the audit holds old and new values.

### CLI-3a Similar clients (S)

- **Delivers:** the API that finds existing clients that look like a new one. CLI-3c shows them.
- **Search:** all clients, including archived ones. It compares the cleaned name (MSG-3a), close spellings (PostgreSQL `pg_trgm`), the legal name, the tax number and the phone.
- **Limit:** the same hospital written once in Arabic and once in English is not found by name. The tax number or phone finds it, when it was entered.
- **Design (D-085):** a marked row above "Add as new", reading "Similar: name, city" with "Open this client". "Add as new" stays highlighted, so Enter still adds; the hint is reached with the up arrow.
- **Rules:** it is a hint with "Open this client" beside "Add as new", and it never blocks adding. The same phone or tax number is shown first. Duplicates that slip through are corrected with CON-12.
- **Tests:** spelling variants in both languages; `pg_trgm` finds Arabic on the PostgreSQL image we use (it depends on the database's language setting); different clients with a common word such as "Hospital" do not flood the list.

### CLI-3c Add a client (M)

- **Delivers:** "Add Al Noor Clinic" as the last line of the search box. The client can be used at once.
- **Design (D-085):** "Add as new" is offered when at least two letters are typed and no client has exactly that name, also below partial matches. It is not offered for a phone number. After adding, the client shows as chosen with "Added", and the optional Phone and Contact name sit under it. A person who cannot add sees a short note instead. In a new ticket everyone can open it without a client: "Open without a client" sits at the bottom left of the window, outside the search box (for a person who cannot add, it is a line in the list).
- **Rules:** only the name is needed; phone and contact can be typed in the same place, and the rest is filled in later on the client's page. The client and its first site ("Main site", Cairo time) are saved in one transaction. Pressing "Add" twice creates one client.
- **Nothing is sent to HRFlow.** Finance first sees the company when it is billed (BIL-7).
- **Used by:** a new contract, a new ticket, and "bought through" (CLI-6).
- **Tests:** only the keyboard, name to saved client; the double press; the similar-client hint, and adding anyway; HRFlow stopped; no message is written; a person without `contracts.client.write` sees no "Add".

### CLI-4 Supported products (S)

- **Delivers:** the products from HRFlow with three settings: "we support this", "support is included in the subscription" (cloud products) and "invoice its support as" (another HRFlow product).
- **Changes:** the settings live in `clients.product_setting`, apart from the copied fields, so a message never overwrites them.
- **Rules:** nothing is supported until someone says so. "Included in the subscription" gives no cover by itself; it is used by CON-13. "Invoice its support as" offers active products only. If the chosen product is archived later, the page shows a warning. Products are added in HRFlow, and the page says so.
- **Screen (D-086):** `Products` and `ProductSettings`. No "Add product", no family or type column, no lines of cover. Versions come with SYS-1.
- **Tests:** a renamed product keeps its settings; an archived product cannot be chosen; the change is audited.

### LOOK-1 Same look as HRFlow (M)

- **Why:** at checkpoint 3.1 the owner found that the new apps do not feel like HRFlow. They took only its colours. No font is loaded, so they use the computer's own, and text, spacing and corners are larger. The approved design uses HRFlow's fonts; the build differs from it.
- **Delivers:** the same look in Contracts and Support Desk, as one change to the shared styles. What the screens do does not change.
- **Values,** measured on HRFlow's User accounts and Bills pages at 1440 px:

| Part | HRFlow, and the target | New apps on December 28 |
|---|---|---|
| Text | Inter | The computer's font |
| Page and section titles, menu title | Sora, 700 | The computer's font |
| Table text; table heads | 13.5px; 12px | 16px; 14px |
| Menu row | 13.5px, 36px high | 16px, 44px high |
| Buttons | 13px, 32px high, corners 8px | 16px, about 40px high, corners 18px |
| Fields | Corners 8px. The main client search may stay larger, as drawn | Corners 18px |
| Cards | Corners 14px | Corners 22px |
| Icon tiles and initials | Squares with rounded corners | Circles |
| Page title in the top bar; bar height | 16px; 52px | 18px; 65px |
| Left strip; strip and menu together | 68px; 300px | 80px; 320px |
| Page background | `--fv-canvas` | `--bg` |
| Logo | HRFlow's heart | "HF" |

- **One cause to know:** `--radius-lg` in `tokens.css` is 18px, and Tailwind's `rounded-lg` reads the same name. So every button became almost a pill.
- **Fonts are files in the app,** with their licences. The page policy allows only its own fonts, and it stays that way. HRFlow keeps loading its fonts as today.
- **Sizes come from one place,** the shared styles, not from each screen. Colours keep coming only from `tokens.css`.
- **Home page** (HRFlow): only the background and the title colour change, to those of HRFlow's other pages. Its layout stays as designed, without the strip on the left (owner, December 28, 2026). SIGN-6f redesigns the layout afterwards (D-088), still without the strip.
- **Kept:** the readability rule, `--field-outline`, visible keyboard focus, and the behaviour of every screen.
- **Left out:** Analytics in the left strip (section 5, open points).
- **Tests:** a browser test measures the table above on the Clients page, a client page, Supported products and a dialog, in light and dark, and fails when a value differs or a font did not load; the lint refuses font sizes and corners outside the shared set; Arabic names; phone width; the readability and existing tests still pass.
- **For the review:** pictures of each screen before and after, beside an HRFlow page.

### CLI-6 Products a client uses (M)

- **Delivers:** on the client's page, one line per product and site: product, bought through, installation date. In M5 the same line shows the cover.
- **Bought through:** a distributor, direct from us, or "not set", which is not the same as direct. The distributor is chosen with the search box of CLI-1b, and can be added there once CLI-3c is on `main`. A client cannot buy through itself.
- **Why per product:** one client can buy a cloud product through a distributor and another product directly from us (D-083).
- **Choices:** only products marked "we support this". The site is asked only when the client has several.
- **Installation date:** it starts nothing in M3; the free first year is CON-11.
- **Tests:** two products of one client with different distributors; the same product twice at one site is refused, and allowed at another site; "not set" and "direct" stay different; a product archived in HRFlow stays on old lines and cannot be added; the editing conflict.

### CLI-5 Distributors (S)

- **Delivers:** the list of distributors in Contracts, and on a distributor's page the clients that bought through it.
- **Who is on the list:** every company a product was bought through, and those added with "New distributor". A distributor is a client record like any other, so one company can be both.
- **Left out until M6 (decision 3):** "They owe us".
- **Tests:** a company appears after the first product bought through it; one company as both; the number of clients counts each client once; an archived distributor stays on its old lines.

## 5. Screens

All M3 screens were approved on December 28, 2026 (D-085, D-086). The ids are those of the [prototype](mocks/prototype.html); the pictures are on the [round 1 page](mocks/round-1/README.md).

| Screen | Ids | Story |
|---|---|---|
| The search box | `NewCall`, `Search...` | CLI-1b, CLI-3c |
| Clients page in Contracts; later with a contract or deal | `Clients`, `ClientsSearch`, `ClientsEmpty`, `ClientsDeals` | CLI-1b, CON-1c |
| New client from the button | `ClientAdd`, `ClientAddTyped` | CLI-3c |
| Find a client from Support Desk | `FindClient`, `FindClientAdd` | CLI-1b |
| Client page, edit details, archive | `ClientOne`, `ClientSites`, `EditDetails`, `ClientArchive`, `ClientArchived`, `ClientNewEmpty`, `DClientOne`, `PhoneClient` | CLI-1b |
| Products a client uses | `ProductAdd`, `ProductChange`, `ProductArchive`, `ProductAddPick` | CLI-6 |
| Client page with cover | `Client`, `ClientToConfirm`, `DClient` | CON-3b |
| Sites | `SiteNew`, `SiteSecond`, `SiteChange`, `SiteArchive` | CLI-2 |
| Contacts | `ContactNew`, `ContactChange`, `ContactArchive`, `ContactMain` | CLI-2 |
| "Someone else changed this" | `SiteConflict`, `DetailsConflict`, `ProductConflict`, `ContactConflict`, `SiteSaved` | CLI-1b |
| Supported products | `Products`, `ProductSettings` | CLI-4 |
| Distributors | `Distributors`, `Distributor`, `DistNew`, `DistNewChosen`, `DistNewAdded`, `PhoneDistributors` | CLI-5 |

**Where the screens and the rules differ, the rules win:**

- **Readability (section 3):** the mock-ups still use the older field outline and some text under 12px. The built screens follow the readability rule.
- **Free first year:** `Client`, `ClientToConfirm` and `DClient` show "Free first year" once, above the products. D-084 gives it to each product, so CON-3b shows it on the product line.

**Open points on the screens.** None of them blocks M3.

| Point | Decide before |
|---|---|
| HRFlow's left strip shows Analytics, the new apps' strip does not. Adding it changes the areas named in the sign-in token | M5 demo |
| Ticket screens show "Bought through" for the whole client; it belongs to the product on the ticket | M6 |
| The old Sites list (versions behind) and the product version pages have no way in | SYS-1 |
| Refusals not drawn: the same product twice at one site, and a client buying through itself | Built with the form's usual field message (CLI-6) |
| Archiving a site is drawn as archiving its product lines too | CLI-2 |
| No screen imports a list of clients; the spreadsheet import is for running contracts | CON-9a |

## 6. Do the stories cover what was approved?

| Approved line | Story |
|---|---|
| MSG-3: a change appears within a minute | MSG-3b, 3c, 3d |
| MSG-3: "Send everything" fills an empty copy and repairs a damaged one | MSG-3d |
| MSG-3: only name, email and active state for staff | MSG-3b |
| CLI-1: search by name, including Arabic | CLI-1a, CLI-1b |
| CLI-2: time zone, warning for two editors, archiving keeps history | CLI-1b, CLI-2 |
| CLI-3: similar names are hinted while typing; only a name is needed | CLI-3a, CLI-3c |
| Changed by D-083: Finance matches the payer before the first invoice | Later: BIL-7 in M6 |
| CLI-4: "we support this", "included in the subscription" and "invoice its support as" | CLI-4 |
| CLI-5: distributors with contacts and clients | CLI-5 |
| CLI-6: products of a client; "bought through"; installation date | CLI-6 |
| CLI-5: the distributor's unpaid amount | Later: BIL-3 in M6 |
| CLI-5: contracts and charges "billed to" the distributor | Later: CON-1 in M5 and PAY-1 in M10 |

## 7. Not in M3

- **Cover, contracts, tickets and money** on the client pages: M5, M6 and M9.
- **The list of all sites** with versions: M8.
- **Moving a duplicate client's records** to the right client: CON-12 in M5.
- **Loading clients from a spreadsheet:** CON-9, which also creates the clients. Nothing arrives from HRFlow's customers.
- **Matching a payer to an HRFlow customer:** BIL-7 in M6.
- **Real client data and turning the link on in production:** no part of M3 does either.

## 8. Demo at the end of M3

On the test stack, with made-up clients:

1. A support agent types a new name, sees a similar client first, and adds the new one with only its name. It can be found by its Arabic name in two spellings, and by phone.
2. A site and a contact are added. Two people edit the same site, and the second gets a warning.
3. The client gets two products: a cloud product bought through a distributor, and another bought directly. The client appears on the distributor's page.
4. A customer added in HRFlow's Finance does **not** appear in Contracts or Support Desk, and the new client does not appear in Finance.
5. A product renamed in HRFlow changes in Support within a minute. HRFlow is stopped, and steps 1 to 3 still work.
6. A copy is damaged on purpose, and "send everything" repairs it.
