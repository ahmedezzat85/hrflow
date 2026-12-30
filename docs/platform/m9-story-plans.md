# M9 story plans: tickets

**Status:** Written December 30, 2026. **Approved by the owner on December 30, 2026,** with the screens in section 6 and the proposals in section 2 (D-093). Coding starts only on the owner's go-ahead. Progress is in [implementation-status.md](implementation-status.md).
**Read first:** [architecture-plan.md](architecture-plan.md) (sections 4 and 6, "Attachments", "How requests arrive"), [implementation-plan.md](implementation-plan.md) (M9), [round 4 screens](mocks/round-4/README.md) (approved December 27, 2026).

M9 is **9 pull requests**: one for each thing you can try, and separate ones for permissions and files. The working rules are in `AGENTS.md`, "Delivery rules for milestones".

## 1. What M9 does, and what waits for M10

A ticket is logged while the client is on the phone, the system says whether the product is covered and whether work may start, and the ticket is worked until it is closed, with replies, team notes and files.

M10 adds deadlines and money. **Not shown until it exists** (as in M8; nothing shows a zero or an empty box in its place):

| Accepted screens show | Arrives with |
|---|---|
| Deadline column, "Sort by deadline", overdue count, the two deadline bars, "deadline near" and "deadline missed" notices | SLA-1 (M10) |
| Start session, hours, time spent | OPS-1 |
| Recording a version from a ticket | OPS-2 (until then "Record a change" at the site, M8) |
| Shared faults menu, "Add to shared fault", incident report | OPS-3 |
| "Paid?" column and box, set a price, accept, pay, "answer due" notice | PAY-1 |
| Ask a manager to release, waive, trusted client, the Decisions items | PAY-2 |

## 2. Decisions

### Answered by the owner, December 30, 2026 (D-093)

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | M9 comes before the deadline clocks. How is the queue ordered? | **No deadlines in M9.** Priority first (critical, high, normal), then the one open or waiting longest | TKT-3, TKT-7 |
| 2 | No virus scanner is connected, so no uploaded file can be opened. What now? | **Stay without one.** A file is stored and shows "Waiting to be checked". The choice of scanner stays open | TKT-6 |
| 3 | Are attachments still built in M9? | **Yes, built now,** with DICOM refused and purge by a manager | TKT-6 |
| 4 | Who is told of a new ticket that nobody owns? | **Everyone who works tickets,** except the person who logged it | TKT-7 |
| 5 | Who can be assigned or mentioned? | **Only people who may work tickets** (`desk.ticket.write`) | TKT-0b |
| 6 | A ticket waits for a client a long time | **One reminder to its owner after 3 working days** with nothing logged | TKT-7 |
| 7 | A count on the Home page card | **Later.** M9 does not change Home | - |
| 8 | Does "Sites" stay in Support Desk's menu (left open by D-092)? | **It stays** | TKT-1 |

### Proposed by this plan, approved with it

| # | Rule | Why |
|---|---|---|
| A | "May work start?" is **information, not a lock.** Covered or to confirm: yes. Not covered and critical: yes, charged later. Otherwise: "Not yet, a price comes first". Until M10 the price is agreed outside the system | M9 has no sessions or prices to block |
| B | "Planned work" asks **new installation or upgrade** | Cover includes upgrades, but charges new installations unless the contract includes them |
| C | A caller who is not in the list is typed by name and **saved as a contact** of the client | The next call finds them |
| D | **One checkpoint** (9.1) and the demo, instead of 9.1, 9.2 and the demo | Less of your time. 9.2 is inside the demo |
| E | Tickets move with a duplicate client (CON-12) from the first day | No moment where a moved client leaves tickets behind |

## 3. The stories

| Story | Size | Depends on | High-Risk | Screens |
|---|---|---|---|---|
| TKT-0 Base for M9 | M | M8 | Yes: migration, moving a client | No |
| TKT-0b Who works tickets | S | 0 | Yes: permissions | No |
| TKT-1 Log a ticket, with the cover check (old TKT-1 and TKT-2) | L | 0 | No | New 2, 3, 5 |
| TKT-3 The queue | M | 1 | No | New 1 |
| TKT-4 Work a ticket | M | 1, 0b | No | New 4, 5 |
| TKT-5 Replies and team discussion | M | 1 | No | Approved |
| TKT-8 Tickets in Contracts and at the site | S | 1 | No | Approved |
| TKT-6 Attachments | M | 5 | Yes: files | New 6, 7, 8 |
| TKT-7 Notices | M | 4, 5 | No | New 9 |

**TKT-1 is larger than the usual 300 to 800 lines** (about 1,500 is expected): the form, the cover answer and the saved ticket cannot be tried apart. The longest chain is four (0, 1, 4, 7 or 0, 1, 5, 6).

### Order and what may run side by side (two builders)

| Step | Builder A | Builder B | Why safe together |
|---|---|---|---|
| 1 | TKT-0 | - | Everything needs it |
| 2 | TKT-1 | TKT-0b | B changes HRFlow and the staff copy; A the desk screens |
| 3 | TKT-3 | TKT-4 | Queue page and ticket page are different files |
| 4 | TKT-5 | TKT-8 | The thread; the client and site pages |
| 5 | TKT-6 | TKT-7 | Files in the thread; the notices page |

**Migrations.** Only TKT-0 adds one (Support, the next number after `0011_desk_systems`, so `0012` unless another is merged first). No HRFlow migration is expected. A story that finds a column missing says so before adding one, and no two open pull requests add a migration to the same service.

**Shared files:** `support/fe/src/api/schema.d.ts` (on a conflict, generate it again), `i18n/en.json`, `shared/nav.ts` (it has a copy in `be/routers/auth.py`, checked by a test), `support/be/app/main.py`.

**Checkpoint 9.1** (after TKT-1 and TKT-3): you log your three examples and find them in the queue. TKT-4 and TKT-5 build on the ticket page, not on what you check, so they go on meanwhile.

## 4. Rules for every story

- **The rules of M3, M5 and M8** apply, including the warning when two people edit the same record, and the list and page layout rules of `AGENTS.md`.
- **Lists look like HRFlow's Employees page** (owner, December 30, 2026): round filter pills with counts on the left, never underlined tabs; on the same line a small search box (about 230px), then other filters and the buttons; one table card with sortable headers and "Showing 1–5 of 5" below. A story with a list puts its screenshot beside the Employees page in the pull request, light and dark.
- **The `desk` module owns tickets.** It reads clients, sites, lines and contacts through `clients`, and cover, work hours and holidays through `contracts`. Neither calls `desk`; what they must tell it is connected in `app/main.py`, as `set_guard` is.
- **Ticket text, messages, file names and reasons never appear in logs or audit rows,** only that they changed. Every note box says: no patient information. Text is shown as text, never as HTML.
- **Numbers** are `SUP-2027-0001`, from a counter of the desk module, never reused. (The mock-ups show the year 2026.)
- **Times** are stored in UTC and shown in the reader's time; the day used for cover is the day at the site when the client first contacted us.
- **Permissions** (all exist since SIGN-1a):

| Action | Permission |
|---|---|
| See tickets, messages, files, notices | `desk.ticket.read` |
| Open and work tickets, write, attach | `desk.ticket.write` |
| Delete a file for good | `desk.file.purge` |
| Adding a client or contact from a ticket | also `contracts.client.write` |
| A contract number is a link | `contracts.agreement.read` |

## 5. Stories

### TKT-0 Base for M9 (M)

- **Delivers:** the tables and shared pieces, so the other stories start from `main`. No screen.
- **Migration, `desk` schema:** `ticket` (number, client, product line, site, title, description, came by, type, priority, status, wait reason, close reason, duplicate of, owner, first contact, contact, latest cover decision, version), `ticket_message` (client or team, direction, text, sent at), `ticket_event` (history, add-only), `ticket_file` (message or ticket, stored file, confirmed no patient details), `mention`, `notice` (person, ticket, kind, read), the number counter. **Also** one column on the staff copy: may work tickets.
- A ticket may have no client or product only while "to confirm".
- **Moving a duplicate client (CON-12):** its tickets move to the right client in the same transaction, and the preview counts them.
- **Tests:** the migration on a throwaway PostgreSQL copy; an audit rule for every column; the runtime login cannot change or delete history; numbers do not collide when two are made at once; move of a client with tickets, and a move that fails changes nothing; module boundary check.

### TKT-0b Who works tickets (S)

- **Delivers:** Support knows who may be assigned or mentioned (decision 5). HRFlow adds one optional yes or no to the staff message and to "send everything", and sends it again when a role or a user's roles change.
- **Rules:** no other permission or HR data is sent. Until HRFlow has said, a person is not offered.
- **Tests:** granting and removing the key, a role change that affects several people, an archived user, an old message without the field, the message contract on both sides, the link switched off.

### TKT-1 Log a ticket, with the cover check (L)

- **Delivers:** "New ticket" (menu button and `N`), the saved ticket, and a plain ticket page with what was logged and the cover answer. Old stories TKT-1 and TKT-2.
- **Form:** search by name, Arabic name or phone, or add a client with only its name; product (a single product and site are filled in; the site is asked only with several); "I do not know yet"; title; what happened; came by; first contact (now, or an earlier day and time, never later than now); who contacted us; kind of work (proposal B); priority. `Ctrl+Enter` opens it.
- **Cover:** the answer of `contracts` for the day of first contact and the kind of work, shown with its reason before saving, and kept as a decision on save. Changing product, kind of work or first contact checks again and keeps both answers. "May work start?" by proposal A.
- **Missing details** are marked "to confirm"; work may start.
- **Tests:** the owner's three examples (annual support; not covered; cloud through a distributor); product A covered and B not at the same site; first contact before the contract ended; installation and upgrade; to confirm; critical and not covered; a second press makes one ticket; no permission through the API; a new client; keyboard only; light, dark and phone.

### TKT-3 The queue (M)

- **Delivers:** the Tickets page, with one shared Vue list toolbar (pills, search, actions) that later lists reuse: Mine, Unassigned, Waiting, All open, Done, with counts; search by number, client, site and words (also Arabic); priority filter; keys `↑ ↓ Enter A N /`; "Assign" from the list once TKT-4 is in.
- **Order:** decision 1. Done shows the newest first.
- **Table** (chosen by the owner, December 30, 2026), in this order: **ID** (year and number only, such as `2026-0041`), **Ticket** (title, with client, site and product underneath), **Status**, **Priority**, **Owner**, **Covered?**, **Start?** ("May work start?"), **Age** (time open or waiting). Status, priority, cover and start are pills. On a narrower screen the title and the line under it are cut short with "…"; rows stay one height.
- **Screen:** new mock-up 1. The ID is the link; no "View" button. An open queue refreshes by itself; this does not count as activity (architecture plan, idle limit).
- **Tests:** order; each tab equals its count; search; 2,000 tickets answer in under 2 seconds with a fixed number of queries; no `desk.ticket.read`.

### TKT-4 Work a ticket (M)

- **Delivers:** the full-screen ticket page: Take it, assign, Wait (client reply, price or payment, remote access), Resolve with a note, Close with a reason, mark as duplicate (same client), change priority, type or product; history; client, site and contact; the system at this site (M8); earlier tickets here; next and previous.
- **Rules:** "The life of a ticket" in the architecture plan. No status menu. Resolved closes by itself after 3 working days (support hours and HRFlow holidays) and the answer is right even if the background worker has not run. A closed ticket is never reopened; "Open a linked ticket" instead. **A ticket cannot close without a client and product,** and under a cloud subscription without "bought through" (mock-up 5).
- **Tests:** every allowed and refused step; working days across a weekend and a holiday; duplicate of another client is refused; two people take at once; change of product keeps both cover answers; assigning a person who may not work tickets is refused.

### TKT-5 Replies and team discussion (M)

- **Delivers:** the two tabs, newest first. Client conversation: "Copy reply" (adds the ticket number), "Mark as sent", "Log what they said". Team discussion: comments and "@name" from the people of TKT-0b.
- **Rules:** entries are never edited or deleted (files can be purged, TKT-6). The two tabs look clearly different. "Log what they said" on a resolved ticket reopens it. A client reply logged on a waiting ticket offers "set back to Open".
- **Tests:** a team comment never appears in the client tab or in a copied reply; reopening; a mention of someone not allowed; long and Arabic text; text with HTML is shown as text.

### TKT-8 Tickets in Contracts and at the site (S)

- **Delivers:** the "Tickets" box on the client's page (approved in round 1), the "Support" tab of the site's side pane (approved in round 3), and "New ticket" there with client and site filled in.
- **Rules:** shown only with `desk.ticket.read`; "New ticket" only with `desk.ticket.write`. The Contracts screen calls the desk API itself; `contracts` does not call `desk`.
- **Tests:** a person with contract permission only sees no box and gets no data from the API; a joined site; a moved client.

### TKT-6 Attachments (M)

- **Delivers:** "Attach file" in both tabs, the file line in the thread, and "Delete for good" for a manager.
- **Rules:** the shared file storage of BASE-5: PDF, PNG, JPEG, Word, Excel and text, up to 20 MB, type read from the content; DICOM, programs, scripts and zips are refused. The uploader ticks "no patient details". **No scanner is connected (decision 2):** the file shows "Waiting to be checked" and cannot be opened; nothing opens a file that is not found clean, and the same code opens it once a scanner is connected. A purge removes the bytes and every stored copy, keeps who and why, and leaves a line in the thread.
- **Tests:** each refused type, also renamed; no tick; too large; download without permission and of a pending file; a clean file (test scanner) opens and is recorded; purge without `desk.file.purge`; a purged file is gone from storage.

**Before go-live** (M11) a scanner must be chosen and connected, or staff cannot open any attached or signed file. This is recorded as an open point, not as part of M9.

### TKT-7 Notices (M)

- **Delivers:** the bell with its count and the Notifications page.
- **Kinds:** new ticket (decision 4), assigned to you, mentioned, waiting reminder (decision 6). Your own actions never notify you. In the app only: nobody is told with the browser closed.
- **Rules:** an open screen updates within a minute. A person who loses the permission sees no notices. Deadline and "answer due" notices come with M10.
- **Tests:** each kind reaches the right people once; the reminder across a weekend and holiday, once only, not after a reply; read and unread.

## 6. Screens

**Approved** (December 27, 2026): the [round 4 screens](mocks/round-4/README.md), with what section 1 removes. **New or changed, approved December 30, 2026** ([source](mocks/round-4/m9-new-screens.html), made-up data):

| # | Mock-up | What is new | Needed before |
|---|---|---|---|
| 1 | [The queue](mocks/round-4/screens-m9/queue.webp) | Styled as the Employees page, with the table above; no deadlines; Sites and Settings in the menu | TKT-3 |
| 2 | [New ticket](mocks/round-4/screens-m9/new-ticket.webp) | Who contacted us, first contact, installation or upgrade, cloud cover through a distributor | TKT-1 |
| 3 | [New ticket with a detail missing](mocks/round-4/screens-m9/new-unknown.webp) | "I do not know yet", to confirm | TKT-1 |
| 4 | [The ticket page](mocks/round-4/screens-m9/ticket.webp) | Without deadlines, sessions and payment; earlier tickets | TKT-4 |
| 5 | [The other cover answers](mocks/round-4/screens-m9/cover-states.webp) | Not covered, critical, to confirm; closing with something missing | TKT-1, TKT-4 |
| 6 | [Attach a file](mocks/round-4/screens-m9/attach.webp) | Says that it cannot be opened yet | TKT-6 |
| 7 | [Files in the discussion](mocks/round-4/screens-m9/attached.webp) | "Waiting to be checked", and a deleted file | TKT-6 |
| 8 | [Delete a file for good](mocks/round-4/screens-m9/delete-file.webp) | Never drawn before | TKT-6 |
| 9 | [Notifications](mocks/round-4/screens-m9/notices.webp) | The four kinds of M9 | TKT-7 |

Built from existing patterns unless you want to see them: phone versions of the above, the file picker of an empty discussion, loading, error and "no access" states.

## 7. What exists already and is reused

| Need | On `main` today |
|---|---|
| Cover answer and kept decision | `contracts.check_cover_many`, `decide_cover` |
| Support hours and holidays | the calendar of CON-7 and the copy of HRFlow's holidays |
| Client search, adding a client, contacts | `clients` and `ClientSearchBox.vue`, `NewClient.vue` |
| Installed systems and version | `desk/systems.py` (M8) |
| Files, type check, DICOM refusal | `app/service/files.py`, `platform_kit.storage` (no real scanner yet) |
| Staff names, permissions | `app/service/people.py`, the sign-in session |
| Menu entries and permission keys | `shared/nav.ts` and HRFlow's catalogue |

## 8. Demo at the end of M9

On the test stack, with made-up clients. At most ten steps:

1. Log the three examples: annual support, not covered, cloud through a distributor. Each shows the right answer.
2. Log a call for an unknown clinic with no product; it is "to confirm" and cannot close until the product is filled in.
3. A second person sees the new-ticket notices, takes one, and finds it in "Mine".
4. Reply, mark as sent, log what the client said; write a team note with "@name", and the colleague is told.
5. Attach a log file; try a DICOM file; a manager deletes a file for good.
6. Wait for the client, resolve, close; open a second ticket for the same fault and mark it duplicate.
7. From the client's page in Contracts, see its tickets and open a new one.
8. Move a duplicate client with tickets; none is lost.
9. The main paths of M3, M5, M6 and M8 are repeated.
