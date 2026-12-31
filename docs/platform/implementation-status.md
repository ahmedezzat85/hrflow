# Implementation status

One row per story of the [implementation plan](implementation-plan.md). From M3, a story's pull request does not edit this page: one session updates it in batches (`AGENTS.md`, "Delivery rules for milestones"). M2 stories still update it themselves. Check the code before trusting a row.

**States:** Planned, In progress, In review, Merged, Accepted. *Merged* means the code is on `main` with its tests passing. *Accepted* means the owner saw it work and agreed; only the owner sets it.

## Design rounds

| Round | State | Approved on |
|---|---|---|
| 0 Foundations | Approved, with the [account menu and sign-in screens](mocks/round-0/README.md) | December 27, 2026 |
| 1 Clients and Contracts | Approved, with the [M5 screens](mocks/round-1/m5-screens.md) (D-087) | December 27 and 28, 2026 |
| 2 Finance side | Approved, with the [M6 screens](mocks/round-2/m6-screens.md) | December 27 and 29, 2026 |
| 3 Installed systems | Approved; [some screens not drawn](mocks/round-3/README.md) | December 27, 2026 |
| 4 Support Desk | Approved, with the [M9 screens](mocks/round-4/m9-new-screens.html), file purge included | December 27 and 30, 2026 |

## Stories

Large stories (L) are split into rows such as `SIGN-2a` before they start.

| Milestone | Story | Size | Design round | State | Pull request | Test evidence |
|---|---|---|---|---|---|---|
| M0 | PREP-1 Update the agent rules | S | - | Merged | [#263](https://github.com/ahmedezzat85/hrflow/pull/263) | Documents only |
| M0 | PREP-2 Record the decisions | S | - | Merged | [#263](https://github.com/ahmedezzat85/hrflow/pull/263) | Documents only (D-076) |
| M0 | PREP-3 Make production safe | S | - | Planned: the owner moved these changes to the deployment phase (2026-12-25); M1 coding goes ahead without touching the running system | | |
| M1 | BASE-1 Empty Support service | M | - | Accepted | [#265](https://github.com/ahmedezzat85/hrflow/pull/265) | 13 tests on PostgreSQL 16/18 (health, readiness, login isolation, schema rights, migrations); test stack checked in CI |
| M1 | BASE-2 Module boundaries | S | - | Accepted | [#266](https://github.com/ahmedezzat85/hrflow/pull/266) | `tools/check_boundaries.py` runs in CI; 5 tests prove it catches each kind of breach and that tables sit in their module's schema |
| M1 | BASE-3 Pipeline | M | - | Accepted | [#267](https://github.com/ahmedezzat85/hrflow/pull/267) | `support-ci.yml`: tests on PostgreSQL 16, boundary check, pip-audit, gitleaks on new commits, Trivy image scan, test stack; docs-only changes skip; 7 tests on the skip rule and that every job uses GitHub-hosted runners |
| M1 | BASE-4 Audit and logs | S | - | Accepted | [#268](https://github.com/ahmedezzat85/hrflow/pull/268) | 15 tests: each field rule, decisions need a person and a reason, no change without an actor, add-only for the runtime login and (by trigger) the owner, a field without a rule fails; logs carry a correlation id and hold no tokens, emails, phone numbers or passwords |
| M1 | BASE-5 File storage | M | - | Accepted | [#274](https://github.com/ahmedezzat85/hrflow/pull/274) | 31 tests: type read from the content (PDF, PNG, JPEG, Word, Excel, text); DICOM, programs, scripts, other zips, empty and oversize files refused with a reason; random storage keys, no path escape; pending until scanned, infected blocked, no scanner means no download; permission callback; damaged file not served; upload, download and delete audited without names or content; delete purges bytes later, and a rolled-back delete keeps the file |
| M1 | MSG-1a Outbox and message format (Support) | S | - | Accepted | [#270](https://github.com/ahmedezzat85/hrflow/pull/270) | 6 tests: message saved with its change, gone with a rollback, contract-breaking messages never stored, correlation id carried, envelope round trip, every contract file valid |
| M1 | MSG-1b Receiving: repeats and old versions change nothing (Support) | S | - | Accepted | [#271](https://github.com/ahmedezzat85/hrflow/pull/271) | 11 tests: a repeat and two simultaneous copies apply once; an older or equal version changes nothing; versions per record; bad, unknown, foreign-producer and unsigned messages refused; a failed handler leaves no trace; changes audited with service and person |
| M1 | MSG-1c Delivery worker: retry, park, alert, resend, clean-up | M | - | Accepted | [#272](https://github.com/ahmedezzat85/hrflow/pull/272) | 24 tests: delivered once; failures retried with growing waits, at most 15 min; refused as invalid (4xx) parked at once; set-up answers (401, 403, 404, 405, no address) retried with a warning (review fixes) and anything still failing after 24 h parked, with an ERROR alert that leaves out the payload; resend; 90-day clean-up keeps parked and pending; three workers at once never send the same message twice; HTTP answer mapping; end to end, a signed call reaches the receiver and a repeat changes nothing; `python -m app.worker` |
| M1 | MSG-1d The same in HRFlow, off by default | M | - | Accepted | [#273](https://github.com/ahmedezzat85/hrflow/pull/273) | `PLATFORM_LINK_ENABLED=false` by default: no `/internal` routes, nothing imported, and the worker refuses to run. Migration 0094 adds three empty tables. 13 new HRFlow tests (tables match platform_kit, off by default, signed calls, once-only receiving, worker, migration up and down); settings contract, schema drift and 119 existing tests in the affected areas pass. The test stack turns the link on and `check.sh` pings in both directions |
| M1 | MSG-2 Service identities | S | - | Accepted | [#269](https://github.com/ahmedezzat85/hrflow/pull/269) | 15 tests: missing, malformed, forged, expired, overlong, wrong-audience and person tokens refused (401); unlisted endpoint refused (403); two keys valid during a key change; the log names service and person and holds no token; every internal route is listed |
| M1 | M1 review fixes (audit, logs, delivery, receiving) | S | - | Accepted | [#275](https://github.com/ahmedezzat85/hrflow/pull/275) | 12 new tests, each failing before the fix: bulk changes to audited tables refused; old value right when it was not loaded; a new record with no decision needs no reason; query strings, longer secret names and error messages kept out of logs; set-up answers retried, not parked; the receiver keeps the sender's tracking id; worker log level and name; only the audit writes through the raw connection. Message database work runs off the event loop in both services. 141 Support tests and the HRFlow link tests pass |
| M1 | BASE-5 review fixes (file types, download record) | S | - | Accepted | [#276](https://github.com/ahmedezzat85/hrflow/pull/276) | 12 new tests, each failing before the fix: web pages, SVG, XML, PHP and embedded scripts refused, plain text with angle brackets still accepted; a download is recorded even if the caller does not save. 153 Support tests pass |
| M1 | M1 review fixes 2 (server logs, audit writes, contract errors, redaction) | S | - | Accepted | [#277](https://github.com/ahmedezzat85/hrflow/pull/277) | 9 new tests that fail before the fix: a real uvicorn process logs only redacted JSON, with no access log; every other way of writing audited rows is refused; audited sessions must use the audited session class; refused messages log the contract, field and rule but never the value (Support and HRFlow); status codes, error codes and entity keys stay readable. Plus a guard test that sign-in codes and secret keys stay hidden, and a new CI check that forbids raw SQL writes in Support code. 165 Support tests and 14 HRFlow link tests pass |
| M2 | LOG-1 Log fixes from the M1 review | S | - | Accepted | [#286](https://github.com/ahmedezzat85/hrflow/pull/286) | 2 new tests that fail before the fix: `code_verifier` and `code_challenge` hidden as key=value, JSON, header, dashed and camel-case names and in query strings, with `status_code` still readable; a real uvicorn process that fails writes the error once, with its tracking id. 166 Support tests and 14 HRFlow link tests pass |
| M2 | SIGN-1a App permissions | M | - | Accepted | [#290](https://github.com/ahmedezzat85/hrflow/pull/290) | 14 new HRFlow tests: the 16 keys, write includes read; app keys alone give the employee portal, with an HR key the admin portal; an app-only external user signs in with no error; no existing role changes; only Super Admin holds the keys; no API token scope has them; unknown app keys refused; the Access catalog shows them with the link on or off. Optional PLATFORM_SUPPORT_PUBLIC_URL (https origin only, checked at start): while the link is on, /api/auth/me links the plain page to <url>/contracts and <url>/desk for the person's apps; 20 more tests (setting; links with the link on or off). 6 UI tests through the normal session check (text, links, non-https refused, employee control). Full HRFlow suite: 1726 passed, 2 skipped |
| M2 | SIGN-1b App role on the Access page | M | Existing page | Accepted | [#294](https://github.com/ahmedezzat85/hrflow/pull/294) | 16 new HRFlow tests: a Finance user gains, changes and loses an app role while the Finance role stays; two roles of one area refused by the database; wrong-area keys refused (422); no change to your own access, last Super Admin stays, an external user keeps one role; Super-Admin is the one HRFlow role holding app keys; migration 0097 makes every role an HRFlow role, stops without changes while another role holds an app key, and its downgrade refuses while anyone holds two roles (SQLite and a throwaway PostgreSQL database); two role changes for one external user run one at a time (PostgreSQL). 5 UI tests (choose, change, clear; external user; role area; partial save reported; slow save or load never touches a later choice). Full HRFlow suite with the PostgreSQL tests: 1805 passed |
| M2 | SIGN-1c Suggested roles | S | - | Accepted | [#303](https://github.com/ahmedezzat85/hrflow/pull/303) | 8 new HRFlow tests: four app roles with the plan's keys and no users (SQLite and throwaway PostgreSQL); a name clash in any letter case changes nothing; an identical role that was already there survives upgrade and downgrade; a deleted role stays deleted after a restart; the downgrade stops while a suggested role is changed or held; a reserved system key already in use stops the upgrade. UI: a refused change does not reopen a closed dialog; a deletable built-in role says "Delete role". Full HRFlow suite with PostgreSQL: 1839 passed |
| M2 | SIGN-2a Test sign-in stack | M | - | Accepted | [#288](https://github.com/ahmedezzat85/hrflow/pull/288) | Fake Google, test-only start script and HTTPS front door in `deploy/test/`. 5 browser tests in CI on the test stack (sign-in, unknown person, cancel, Google refusing, Google unavailable); `check.sh`: `/internal` is 404 on both names, production images hold no test-only files; 14 pipeline rule tests |
| M2 | SIGN-2b Person tokens and keys | M | - | Accepted | [#291](https://github.com/ahmedezzat85/hrflow/pull/291) | 16 HRFlow tests and 44 platform_kit tests: wrong or several audiences, malformed claims, issuer, type, key and algorithm refused, and expired, overlong, altered or other-app tokens; service and person tokens never accepted for each other; HRFlow's API refuses a person token; both keys work during a change; keys refreshed after 5 minutes and asked again at most once a minute; no usable key, no token. Link off: no keys endpoint, platform_kit not imported; link on without a person key: HRFlow does not start. Migration 0095 gives every user their own public id, on SQLite and a throwaway PostgreSQL. Full HRFlow suite and 189 Support tests pass |
| M2 | SIGN-2c Sign-in codes | M | - | Accepted | [#292](https://github.com/ahmedezzat85/hrflow/pull/292) | 9 tests prove oauthlib fits first; 37 more: code returned with `state` only to an exact configured address, an unknown one shows an error and never redirects; PKCE required, `S256` only; no app permission returns "no access" and no code; no or ended HRFlow session, no code; Support's service identity required, no client secret; wrong verifier refused without using the code up; a code lives 60 seconds, checked again where it is used up, and works once; a second use ends its grant, also a day later while the grant lives; two exchanges at the same moment give one token on SQLite and a throwaway PostgreSQL; archived person, ended session or removed permissions between the steps get nothing; codes, verifiers, tokens and renewal credentials absent from logs and errors, stored only as hashes. Link off: no routes, nothing written, platform_kit not imported. Migration 0096 on SQLite and PostgreSQL. Full HRFlow suite passes |
| M2 | SIGN-2d Waiting sign-in survives Google | S | - | Accepted | [#295](https://github.com/ahmedezzat85/hrflow/pull/295) | 15 new tests: full path signed out -> Google -> code -> token; cookie keeps only the request values and no return address; outside address refused; changed cookie refused; refused, cancelled, unavailable, expired and unregistered Google sign-ins show the login page and end the waiting request; no secrets in logs; link off unchanged. Today's sign-in tests unchanged. 3 browser tests on the test stack: signed out, open Support, sign in once at the fake Google through HRFlow, land in Support with a session (a second Support sign-in skips Google); cancel and unknown person end at the HRFlow login page with no Support session; no log line of HRFlow or Support holds a code or state |
| M2 | SIGN-3a Support session | M | - | Accepted | [#293](https://github.com/ahmedezzat85/hrflow/pull/293) | 51 Support tests on a throwaway PostgreSQL: sign-in through HRFlow with `state`, PKCE and Support's service identity; a callback from another browser, a changed `state`, an old sign-in cookie or a used code refused; wanted page only under `/contracts` or `/desk`; no token or credential in any reply or log; the database holds only a hash of the session id and the credential encrypted; no session 401, no permission 403 with the same reply whether a record exists; a person without Contracts permissions refused by a Contracts route; sign-in and session end audited with the person; a test fails for any route neither guarded nor public. Migration 0006 adds only. Full Support suite passes; HRFlow unchanged |
| M2 | SIGN-3b Renewal and last action | M | - | Accepted | [#301](https://github.com/ahmedezzat85/hrflow/pull/301) | 22 HRFlow tests: `POST /internal/v1/sign-in/renew` (OAuth 2 refresh grant) gives a new token with permissions read again and the same credential; session ended, 30-day end, archived person and Google refusing answer `invalid_grant` and end the grant; no app permission answers 403 `access_denied`; Google unreachable answers 503 and ends nothing; Google asked at most once a minute; one session check (`auth.confirm_session`) for both renewals; last action kept latest (also when a late report arrives), future and bad times ignored; migration 0098 on SQLite and a throwaway PostgreSQL; off: no route. HRFlow's own renewal tests unchanged. 23 Support tests on PostgreSQL: renewal under 5 minutes left, after the token ran out and when marked must renew; the four answers; a token that runs out during the call or a must-renew session gets 503 when HRFlow is unavailable; 20 requests at once and requests from other processes cause one renewal, waiting requests in the same process share an unavailable answer and the next request recovers; changed HRFlow areas arrive with a renewal; 20 requests save the last action once; last action at most once a minute, not moved by `X-Background-Refresh: 1`, sent with each renewal; no credential in replies, logs or audit. |
| M2 | SIGN-3c Signed-out and unavailable screens | S | 0 | Accepted | [#304](https://github.com/ahmedezzat85/hrflow/pull/304) | 19 browser tests, light and dark: signed out mid-page (Sign in returns to the same page, also after Back and Forward); no access at first load, from a later check and after an outage; sign-in unavailable keeps the page and typed text (also a textarea added to a real page), switches off buttons that save and comes back with "Sign-in is back"; the 30-second check; unrelated 503s change nothing. The test-only form page is built only with `SUPPORT_UI_TEST_PAGE=1`; `check:build` in CI proves the normal build lacks it. Full Support UI suite: 48 passed |
| M2 | SIGN-4a Access removal | M | - | Accepted | [#302](https://github.com/ahmedezzat85/hrflow/pull/302) | HRFlow sends `access.changed` (person id, still active) in the same transaction as an archive or delete, a role change, a change to a role's permissions (the Employee role: everyone linked to an employee), a user linked to a new employee, or an ended session, only for people with a live Support grant; sent at once after the commit, the worker retries, also when the send cannot start. One message per person; no message for a rename, the same role saved again or an empty slot cleared; nothing written while the link is off. Support ends every session of a person no longer active, otherwise marks them to renew; out-of-order, repeated and stale messages change nothing; a renewal at the same moment keeps the newer mark. 19 HRFlow tests (SQLite, as the HRFlow suite) and 13 Support tests on PostgreSQL, made-up data only; full Support suite 449 passed; test-stack browser test: an archived person loses the Support session within a minute |
| M2 | SIGN-4b Sign-out | M | 0 (buttons) | Accepted | [#309](https://github.com/ahmedezzat85/hrflow/pull/309) | Sign out in Contracts or Support Desk ends that Support session for both apps and its grant at HRFlow; HRFlow stays signed in and the screen says so. Sign out in HRFlow ends that session and the Support sessions opened from it. Sign out everywhere (own) ends every session and grant in every browser and both services and keeps API tokens; by an administrator it needs `system.users.manage` and cancels API tokens; `revoke_user_sessions` no longer cancels tokens by itself and archiving still does. HRFlow ends sessions, grants, tokens and writes the audit entry in one transaction. Support ends its own session first, always; if HRFlow does not answer, the screen says only this browser is signed out. Every \"everywhere\" is audited with who and for whom, also when partial; no credential in replies, logs or audit. With the link on, HRFlow shows the round-0 signed-out screens (SignedOutHome, SignedOutAll) only after the server confirmed; off: no route, nothing written, menu and login screen as today. HRFlow: 12 new tests (each row with two browsers, rollback on a later write failure, archive, refused admin, API token refused, off); Support: 13 new tests on PostgreSQL, full suite 462 passed; Playwright: 6 Support and 17 HRFlow tests (menus, confirmation, signed-out screens light and dark, failures and an ended session, employee and home menus, Access page); HRFlow full suite 1955 passed |
| M2 | SIGN-5a Support request checks | S | - | Accepted | [#296](https://github.com/ahmedezzat85/hrflow/pull/296) | 120 tests: changes refused without the exact own `Origin` (missing, `null`, sibling, other port, look-alikes) and accepted with it; reads from another site refused, sign-in addresses open as a navigation; CSP on every answer, no CORS header, `/internal` unchanged; `SUPPORT_PUBLIC_ORIGIN` required and checked at start; no GET route writes except the sign-in callback |
| M2 | SIGN-5b HRFlow read checks and browser proof | M | - | Accepted | [#298](https://github.com/ahmedezzat85/hrflow/pull/298) | Link on only: HRFlow refuses `/api` reads that a page on another hostname makes (`Sec-Fetch-Site`, foreign `Origin`, framing); own pages, typed addresses, opened links, downloads, the return from Google, clients without the header and `ALLOWED_ORIGINS` pass. Link on in production: HRFlow refuses to start with a Support address (`PLATFORM_SUPPORT_RETURN_URLS` or `PLATFORM_SUPPORT_PUBLIC_URL`) in `ALLOWED_ORIGINS`; link off starts as today. 37 HRFlow tests; 3 browser tests on the test stack, signed in to both: a script on each hostname cannot read, change or frame the other; an HRFlow link opened from Support works |
| M2 | SIGN-6a Vue project base | M | - | Accepted | [#289](https://github.com/ahmedezzat85/hrflow/pull/289) | `support/fe` builds, type checks and lints in CI; 30 lint rule tests (v-html, `<style>`, colour values and named colours outside `tokens.css` fail; token references pass); `api:check` fails on an outdated client; 15 tests on serving the pages next to the API; 184 Support tests pass |
| M2 | SIGN-6b prep HRFlow areas in the person token | S | - | Accepted | [#297](https://github.com/ahmedezzat85/hrflow/pull/297) | The person token names the HRFlow areas (finance, payroll, hr, system) a person may open, never permission keys; a test runs HRFlow's strip rule and the token rule on every permission and default role and they agree; a role change gives a new list in the next token; an employee with app keys only gets no area; Support refuses a malformed list, drops and logs unknown names once, keeps the list with the session and returns it in `GET /api/session`; `apply_person` copies a token onto the session and is tested with replacement data (the full renewal comes in SIGN-3b). Support migration 0007 adds only, on a throwaway PostgreSQL. HRFlow behaviour unchanged |
| M2 | SIGN-6b App shell | M | 0 | Accepted | [#299](https://github.com/ahmedezzat85/hrflow/pull/299) | Shell for Contracts and Support Desk from round 0: app strip, app menu, account menu with light and dark, Empty, Loading, Error and No access states; only what the person may open is shown, and an app opens on its first permitted page; HRFlow areas only when the token names them and `SUPPORT_HRFLOW_PUBLIC_URL` is set (`hrflow_url` in `GET /api/session`); sign-out shown, not wired until SIGN-4b. 29 Playwright tests on the built pages with the real headers and CSP: each suggested role and a one-key custom role, HRFlow areas, keyboard, light and dark, 1440, 1024 and 390 wide, drawer to desktop; run in CI. Support 413 passed |
| M2 | SIGN-6c Home page and app cards | M | 0 | Accepted | [#305](https://github.com/ahmedezzat85/hrflow/pull/305) | `/api/auth/me` adds `apps`, `hrflow_areas` and `landing`, today's fields unchanged; Home shows Contracts, Support Desk and HRFlow area cards, app cards open the first permitted page, one app opens directly, saved links open as today; while Home shows HRFlow loads nothing else; link off: no cards, today's users unchanged. 27 HRFlow tests; 24 Playwright tests (each suggested role, HR endpoints answering 403 at `/`, `#/home` and reload, Back while loading, light and dark, phone) |
| M2 | SIGN-6d Apps on HRFlow's left strip | S | 0 | Accepted | [#307](https://github.com/ahmedezzat85/hrflow/pull/307) | Admin portal: Contracts and Support Desk on the strip above HRFlow's areas, only for people whose `/api/auth/me` apps list them, opening their first permitted page; the logo opens Home for people who have it and closes the phone drawer. Employee portal: Apps links in the side menu (owner's interim choice). People without app permissions and link off: strip and menus as today (D-010, D-015). 22 Playwright tests (each suggested role, keyboard, Home and Back, today's mocks unchanged, light and dark, 390 wide); 111 with the related navigation specs |
| M2 | SIGN-6e What waits on each card | S | 0 | Accepted | [#308](https://github.com/ahmedezzat85/hrflow/pull/308) | 21 HRFlow tests: each count follows the rule of its approve button, 403 without an approving key, a failing count marks only its card, the route is not mounted with the link off. 25 browser tests: each role, malformed or missing cards, Try again, each line opens a page the person can use. Full HRFlow suite: 1933 passed |
| M2 | Sign-in review fixes (access removed during sign-in, clean-up) | M | - | Accepted | [#314](https://github.com/ahmedezzat85/hrflow/pull/314) | New race tests on both sides, each failing before the fix. HRFlow's race tests need PostgreSQL and are skipped on GitHub; they ran locally |
| M3 | SIGN-6f Home page redesign | M | 0 (D-088) | Accepted | [#345](https://github.com/ahmedezzat85/hrflow/pull/345) | In the pull request description |
| M3 | MSG-3a Base for M3 | M | - | Accepted | [#326](https://github.com/ahmedezzat85/hrflow/pull/326) | In the pull request description |
| M3 | MSG-3b HRFlow sends its changes | M | - | Accepted | [#328](https://github.com/ahmedezzat85/hrflow/pull/328) | In the pull request description |
| M3 | MSG-3c Support keeps copies | S | - | Accepted | [#330](https://github.com/ahmedezzat85/hrflow/pull/330) | In the pull request description |
| M3 | MSG-3d Send everything and repair | M | - | Accepted | [#334](https://github.com/ahmedezzat85/hrflow/pull/334) | In the pull request description |
| M3 | CLI-1a Search for clients | S | - | Accepted | [#327](https://github.com/ahmedezzat85/hrflow/pull/327) | In the pull request description |
| M3 | CLI-1b Search box and client page | M | 1 | Accepted | [#333](https://github.com/ahmedezzat85/hrflow/pull/333), [#338](https://github.com/ahmedezzat85/hrflow/pull/338) | In the pull request descriptions |
| M3 | CLI-2 Sites and contacts | M | 1 | Accepted | [#340](https://github.com/ahmedezzat85/hrflow/pull/340) | In the pull request description |
| M3 | CLI-3a Similar clients | S | - | Accepted | [#329](https://github.com/ahmedezzat85/hrflow/pull/329) | In the pull request description |
| M3 | CLI-3c Add a client | M | 1 | Accepted | [#339](https://github.com/ahmedezzat85/hrflow/pull/339) | In the pull request description |
| M3 | CLI-4 Supported products | S | 1 | Accepted | [#336](https://github.com/ahmedezzat85/hrflow/pull/336) | In the pull request description |
| M3 | LOOK-1 Same look as HRFlow | M | 0, 1 | Accepted | [#342](https://github.com/ahmedezzat85/hrflow/pull/342), [#346](https://github.com/ahmedezzat85/hrflow/pull/346), [#354](https://github.com/ahmedezzat85/hrflow/pull/354) | In the pull request descriptions |
| M3 | CLI-6 Products a client uses | M | 1 (not drawn) | Accepted | [#344](https://github.com/ahmedezzat85/hrflow/pull/344) | In the pull request description |
| M3 | CLI-5 Distributors | S | 1 | Accepted | [#357](https://github.com/ahmedezzat85/hrflow/pull/357) | In the pull request description |
| M4 | LAP-1 Laptop installation | M | - | Planned | | |
| M4 | LAP-2 Remote access | M | - | Planned | | |
| M4 | LAP-3 Failure tests | M | - | Planned | | |
| M4 | LAP-4 Backups and alerts | S | - | Planned | | |
| M5 | CON-1a Base for M5 | M | - | Accepted | [#349](https://github.com/ahmedezzat85/hrflow/pull/349) | In the pull request descriptions |
| M5 | CON-1b Deals and their rules | M | - | Accepted | [#351](https://github.com/ahmedezzat85/hrflow/pull/351) | In the pull request descriptions |
| M5 | CON-1c Contract list and page | M | 1 | Accepted | [#353](https://github.com/ahmedezzat85/hrflow/pull/353), [#359](https://github.com/ahmedezzat85/hrflow/pull/359), [#384](https://github.com/ahmedezzat85/hrflow/pull/384), [#393](https://github.com/ahmedezzat85/hrflow/pull/393), [#396](https://github.com/ahmedezzat85/hrflow/pull/396), [#409](https://github.com/ahmedezzat85/hrflow/pull/409) | In the pull request descriptions |
| M5 | CON-1d New contract, step by step | M | 1 | Accepted | [#361](https://github.com/ahmedezzat85/hrflow/pull/361), [#382](https://github.com/ahmedezzat85/hrflow/pull/382), [#386](https://github.com/ahmedezzat85/hrflow/pull/386) | In the pull request descriptions |
| M5 | CON-2 Prices | S | - | Accepted | [#347](https://github.com/ahmedezzat85/hrflow/pull/347) | In the pull request descriptions |
| M5 | CON-3a Cover rules | M | - | Accepted | [#350](https://github.com/ahmedezzat85/hrflow/pull/350) | In the pull request descriptions |
| M5 | CON-3b Cover on the client's page | S | 1 | Accepted | [#356](https://github.com/ahmedezzat85/hrflow/pull/356) | In the pull request descriptions |
| M5 | CON-4 Add a site or product during the year | M | 1 | Accepted | [#372](https://github.com/ahmedezzat85/hrflow/pull/372), [#417](https://github.com/ahmedezzat85/hrflow/pull/417) | In the pull request descriptions |
| M5 | CON-5a Early release and grace | M | 1 | Accepted | [#362](https://github.com/ahmedezzat85/hrflow/pull/362), [#364](https://github.com/ahmedezzat85/hrflow/pull/364), [#369](https://github.com/ahmedezzat85/hrflow/pull/369), [#406](https://github.com/ahmedezzat85/hrflow/pull/406), [#415](https://github.com/ahmedezzat85/hrflow/pull/415), [#418](https://github.com/ahmedezzat85/hrflow/pull/418), [#419](https://github.com/ahmedezzat85/hrflow/pull/419) | In the pull request descriptions |
| M5 | CON-5b End cover before its date | S | 1 | Accepted | [#367](https://github.com/ahmedezzat85/hrflow/pull/367), [#369](https://github.com/ahmedezzat85/hrflow/pull/369), [#414](https://github.com/ahmedezzat85/hrflow/pull/414) | In the pull request descriptions |
| M5 | CON-6 Renewals | M | 1 | Accepted | [#374](https://github.com/ahmedezzat85/hrflow/pull/374), [#377](https://github.com/ahmedezzat85/hrflow/pull/377), [#410](https://github.com/ahmedezzat85/hrflow/pull/410), [#421](https://github.com/ahmedezzat85/hrflow/pull/421) | In the pull request descriptions |
| M5 | CON-7 SLA policies and support hours | M | 1 | Accepted | [#370](https://github.com/ahmedezzat85/hrflow/pull/370), [#405](https://github.com/ahmedezzat85/hrflow/pull/405), [#411](https://github.com/ahmedezzat85/hrflow/pull/411) | In the pull request descriptions |
| M5 | CON-8 Contracts dashboard | M | 1 | Accepted | [#373](https://github.com/ahmedezzat85/hrflow/pull/373), [#380](https://github.com/ahmedezzat85/hrflow/pull/380), [#397](https://github.com/ahmedezzat85/hrflow/pull/397) | In the pull request descriptions |
| M5 | CON-9a Read and check the spreadsheet | M | 1 | Accepted | [#348](https://github.com/ahmedezzat85/hrflow/pull/348), [#352](https://github.com/ahmedezzat85/hrflow/pull/352), [#358](https://github.com/ahmedezzat85/hrflow/pull/358), [#385](https://github.com/ahmedezzat85/hrflow/pull/385) | In the pull request descriptions |
| M5 | CON-9b Import | M | 1 | Accepted | [#365](https://github.com/ahmedezzat85/hrflow/pull/365), [#376](https://github.com/ahmedezzat85/hrflow/pull/376), [#391](https://github.com/ahmedezzat85/hrflow/pull/391), [#408](https://github.com/ahmedezzat85/hrflow/pull/408) | In the pull request descriptions |
| M5 | CON-10 Contract documents | S | 1 | Accepted | [#392](https://github.com/ahmedezzat85/hrflow/pull/392), [#395](https://github.com/ahmedezzat85/hrflow/pull/395) | In the pull request descriptions. Built; a file cannot be opened until it is checked (the scanner choice stays open) |
| M5 | CON-11 Free first year | S | 1 | Accepted | [#368](https://github.com/ahmedezzat85/hrflow/pull/368), [#402](https://github.com/ahmedezzat85/hrflow/pull/402) | In the pull request descriptions |
| M5 | CON-12 Move a duplicate client | M | 1 | Accepted | [#371](https://github.com/ahmedezzat85/hrflow/pull/371), [#375](https://github.com/ahmedezzat85/hrflow/pull/375), [#378](https://github.com/ahmedezzat85/hrflow/pull/378), [#383](https://github.com/ahmedezzat85/hrflow/pull/383) | In the pull request descriptions |
| M5 | CON-13 Cover without a contract | M | 1 | Accepted | [#360](https://github.com/ahmedezzat85/hrflow/pull/360), [#381](https://github.com/ahmedezzat85/hrflow/pull/381), [#387](https://github.com/ahmedezzat85/hrflow/pull/387) | In the pull request descriptions |
| M6 | BIL-1 Request an invoice | L | 1, 2 | Accepted | [#429](https://github.com/ahmedezzat85/hrflow/pull/429), [#434](https://github.com/ahmedezzat85/hrflow/pull/434), [#435](https://github.com/ahmedezzat85/hrflow/pull/435) | In the pull request descriptions |
| M6 | BIL-2 Finance completes the draft | M | 2 | Accepted | [#443](https://github.com/ahmedezzat85/hrflow/pull/443), [#444](https://github.com/ahmedezzat85/hrflow/pull/444) | In the pull request descriptions |
| M6 | BIL-3 Payment status | M | 1 | Accepted | [#432](https://github.com/ahmedezzat85/hrflow/pull/432), [#437](https://github.com/ahmedezzat85/hrflow/pull/437), [#447](https://github.com/ahmedezzat85/hrflow/pull/447), [#451](https://github.com/ahmedezzat85/hrflow/pull/451) | In the pull request descriptions |
| M6 | BIL-4 Instalments | - | - | Removed (D-091) | | |
| M6 | BIL-5 Reissue | S | 2 | Accepted | [#445](https://github.com/ahmedezzat85/hrflow/pull/445) | In the pull request descriptions |
| M6 | BIL-6 Daily check | M | 2 | Accepted | [#449](https://github.com/ahmedezzat85/hrflow/pull/449) | In the pull request descriptions |
| M6 | BIL-7 Match the payer | M | 2 | Accepted | [#436](https://github.com/ahmedezzat85/hrflow/pull/436) | In the pull request descriptions |
| M6 | BIL-8 Choose a customer quickly | S | 2 | Accepted | [#407](https://github.com/ahmedezzat85/hrflow/pull/407) | In the pull request description |
| M7 | CLD-1 Cloud base | L | - | Planned | | |
| M7 | CLD-2 Release pipeline | M | - | Planned | | |
| M7 | CLD-3 Sign-in fixes 2 to 5 | L | - | Planned | | |
| M7 | CLD-4 Backups and restore | M | - | Planned | | |
| M7 | CLD-5 Alerts | S | - | Planned | | |
| M7 | CLD-6 Move HRFlow | L | - | Planned | | |
| M7 | CLD-7 Contracts go-live | M | - | Planned | | |
| M8 | SYS-1a Base for M8 | S | - | Accepted | [#431](https://github.com/ahmedezzat85/hrflow/pull/431) | Migration 0011; audit rules, add-only history for the runtime login, version sorting, joined and moved sites |
| M8 | SYS-1 Product versions | S | 3 | Accepted | [#433](https://github.com/ahmedezzat85/hrflow/pull/433) | API tests for numbers, current release, states, permissions; browser tests of the panel |
| M8 | SYS-2a Systems at a site | M | 3 | Accepted | [#440](https://github.com/ahmedezzat85/hrflow/pull/440) | 16 API tests; browser tests of the site panel, adding, editing, permissions, phone |
| M8 | SYS-3 Version history | M | 3 | Accepted | [#442](https://github.com/ahmedezzat85/hrflow/pull/442) | API tests for upgrades, corrections, past records, two writers, add-only; browser tests of the history and the record form |
| M8 | SYS-4 Connection details | - | - | Removed (D-092) | | |
| M8 | SYS-2b The list of sites, with SYS-5a Version report (one story) | M | 3 | Accepted | [#446](https://github.com/ahmedezzat85/hrflow/pull/446) | API tests (300 sites under 2 s, fixed queries, Arabic names, permissions); browser tests of the list and its filters |
| M8 | SYS-5 Import | M | 3 | Planned: later, before go-live (D-092) | | |
| M8 | SYS-6 Site follow-ups | M | 3 | Planned: later (D-092) | | |
| M9 | TKT-0 Base for M9 | M | - | Accepted | [#458](https://github.com/ahmedezzat85/hrflow/pull/458) | Ticket tables, add-only history, numbering, moving a duplicate client with tickets |
| M9 | TKT-0b Who works tickets | S | - | Accepted | [#461](https://github.com/ahmedezzat85/hrflow/pull/461) | HRFlow and Support tests: who may be assigned or mentioned |
| M9 | TKT-1 Log a ticket, with the cover check (was TKT-1 and TKT-2) | L | 4 | Accepted | [#462](https://github.com/ahmedezzat85/hrflow/pull/462) | API and browser tests of the three examples, to confirm, keyboard only |
| M9 | TKT-3 Queue | M | 4 | Accepted | [#468](https://github.com/ahmedezzat85/hrflow/pull/468) | API tests of order, tabs, search and 2,000 tickets; browser tests of the list |
| M9 | TKT-4 Work a ticket | M | 4 | Accepted | [#467](https://github.com/ahmedezzat85/hrflow/pull/467) | API tests of allowed and refused steps and working days; browser tests of the ticket page |
| M9 | TKT-5 Replies and team discussion | M | 4 | Accepted | [#466](https://github.com/ahmedezzat85/hrflow/pull/466) | API and browser tests of the two tabs, mentions and reopening |
| M9 | TKT-6 Attachments | M | 4 | Accepted | [#472](https://github.com/ahmedezzat85/hrflow/pull/472) | API and browser tests of accepted and refused files and deleting for good |
| M9 | TKT-7 Notices | M | 4 | Accepted | [#471](https://github.com/ahmedezzat85/hrflow/pull/471) | API and browser tests of each notice and the waiting reminder |
| M9 | TKT-8 Tickets inside Contracts | S | 4 | Accepted | [#465](https://github.com/ahmedezzat85/hrflow/pull/465) | API and browser tests of the client page box and the site pane |
| M10 | SLA-1 Clocks | L | 4 | Merged | [#483](https://github.com/ahmedezzat85/hrflow/pull/483) | In the pull request, under "Test evidence" |
| M10 | SLA-2 Pauses | S | 4 | Merged | [#483](https://github.com/ahmedezzat85/hrflow/pull/483) | In the pull request, under "Test evidence" |
| M10 | OPS-1 Remote sessions and time | M | 4 | Merged | [#486](https://github.com/ahmedezzat85/hrflow/pull/486) | In the pull request, under "Test evidence" |
| M10 | OPS-2 Install and upgrade tickets | S | 4 | Merged | [#486](https://github.com/ahmedezzat85/hrflow/pull/486) | In the pull request, under "Test evidence" |
| M10 | OPS-3 Incidents | M | 4 | Merged | [#487](https://github.com/ahmedezzat85/hrflow/pull/487) | In the pull request, under "Test evidence" |
| M10 | PAY-1 On-demand price | L | 4 | Merged | [#488](https://github.com/ahmedezzat85/hrflow/pull/488) | In the pull request, under "Test evidence" |
| M10 | PAY-2 Trusted clients, waivers and critical starts | M | 4 | Merged | [#489](https://github.com/ahmedezzat85/hrflow/pull/489) | In the pull request, under "Test evidence" |
| M11 | LIVE-1 Checks first | M | - | Planned | | |
| M11 | LIVE-2 Import | S | - | Planned | | |
| M11 | LIVE-3 Two-week trial | M | - | Planned | | |
| M11 | LIVE-4 Switch | S | - | Planned | | |
| M12 | UI-1 Readable text in HRFlow | M | - | Planned | | |
| M12 | UI-2 Outlines, small text and dark popups in HRFlow | M | - | Planned | | |
| M12 | UI-3 The same in Contracts and Support Desk | M | - | Planned | | |
| M12 | UI-4 Colours from tokens, and the theme choice | L | - | Planned: the way to choose needs the owner's approval | | |
| M12 | UI-5 Midnight | M | - | Planned | | |
| M12 | UI-6 Graphite | S | - | Planned | | |
| M12 | UI-7 Repairs from the UI review | L | - | Planned: the owner chooses the list first | | |

M2 demo (plan section 7) ran on the test stack at 276d8be on 2026-12-27: all six steps passed. The owner accepted M2 on 2026-12-28, after the sign-in fixes of #314 were merged.

M3 demo (plan section 8): the owner ran it on the test stack and accepted M3 on 2026-12-29.

M8 demo (M8 story plans, section 7): rehearsed on the test stack and accepted by the owner on 2026-12-30. The import (SYS-5) and site follow-ups (SYS-6) are not part of it.

## Checkpoints

What each one shows is in the [implementation plan](implementation-plan.md), section 2a. States: Planned, Ready for you, Good, Fixes needed, Waived.

| Checkpoint | State | Date | The owner's answer |
|---|---|---|---|
| 3.0 | Good | 2026-12-28 | "3.0 and 3.2 look good" |
| 3.1 | Fixes needed | 2026-12-28 | The new apps must look like HRFlow: done in LOOK-1, then the dropdowns and page layout. A second look at 3.1 is not recorded |
| 3.2 | Good | 2026-12-28 | "3.0 and 3.2 look good" |
| M3 demo | Good | 2026-12-29 | "Demo accepted" |
| 5.1 | Good | 2026-12-29 | "I tested and accepted it for now." A closer look at some text and a few small things comes later; none block |
| 5.2 | Good | 2026-12-29 | Covered by the M5 demo |
| M5 demo | Good | 2026-12-29 | "I accept it." Comments on the contracts list and tables can wait for a later phase |
| 6.1 | Good | 2026-12-30 | Covered by the M6 demo |
| M6 demo | Good | 2026-12-30 | "Demo accepted" |
| 8.1 | Good | 2026-12-30 | Accepted: "8.1 is good" (told to the coordinating session) |
| M8 demo | Good | 2026-12-30 | "Accepted" |
| 9.1 | Waived | 2026-12-30 | The owner will review the whole of M9 at once |
| M9 demo | Good | 2026-12-31 | "Yes, accept M9 and start M10 now" |
| 10.1 | Waived | 2026-12-31 | "no checkpoints, continue until you finish" |
| M10 demo | Planned | | |

**Order (D-081):** M3, M5, M6, M8, M9, M10, then deployment: M4, M7, M11.

## Notes for M2

- The detailed plans, their order and the owner's four decisions (D-077) are in [m2-story-plans.md](m2-story-plans.md). The owner accepted M1 and gave the go-ahead for M2 on 2026-12-27.
- `tools/check_raw_sql.py` does not catch every form of raw SQL write. Reviewers check for the rest.

## Notes for M3

- The detailed plans and the owner's four decisions (D-080) are in [m3-story-plans.md](m3-story-plans.md). Some screens are not drawn yet (section 5).

## Notes for M5

- The owner ran the final demo (the [story plan](m5-story-plans.md), section 8) and accepted M5 on 2026-12-29.
- CON-10: the virus scanner choice stays open and does not block (owner, 2026-12-29). A file cannot be opened until it is checked.

Screen follow-ups for later (none blocks the demo):

- Renewal: "Save as agreed" does not keep the chosen Owner; the contract shows "Not set".
- Renewals on a phone: the card reads "EGP 12,000before tax" (a space is missing).
- Early release band: a space is missing before "A manager answers."
- Owner, at the M5 demo: the Contracts list's filters sit on top, unlike HRFlow's (see the Employees filters).
- Owner, at the M5 demo: the Contracts search box must be small, on the left beside the buttons, not on a second line.
- Owner, at the M5 demo: no table needs a View button; a click on the name or first column opens the record.
- After a new deal is marked as agreed, the "Deal saved" and "Marked as agreed" messages stack.

## Notes for M6

- The owner accepted M6 on 2026-12-30 after the demo. All stories are on `main`; test evidence is in their pull request descriptions, with the assumptions made under "Assumptions for the owner". BIL-4 is removed and TEST-1 waits for you (D-091).
- The demo ([story plan](m6-story-plans.md), section 8) was rehearsed on 2026-12-30 on a separate test stack with made-up data: all 12 steps passed. Not checked in step 12: the M3 "send everything" repair, the M5 cloud confirmation, dark mode and phone width.

Open for you to decide:

- "Send again" with another "Billed to" changes the new request only. The contract, renewals and lines added later keep the old payer.
- A wrongly confirmed link to an imported invoice can only be undone by voiding that invoice.
- A refund returns the Stripe fee in the accounts, as the plan says, although Stripe keeps it.

Follow-ups:

- CI does not set `HRFLOW_TEST_PG_ADMIN_URL`, so the PostgreSQL race tests of HRFlow run only locally.
- `finance-invoice-refund.spec.js` fails between local and UTC midnight.
- The Support root address shows "Not Found"; the account button shows "--" after a reload outside Home; the Distributors list still has a "View" button.

## Notes for M9

- All nine stories of the [M9 story plans](m9-story-plans.md) are on `main`. Test evidence is in their pull request descriptions. TKT-2 is part of TKT-1.
- Checkpoint 9.1 was waived by the owner on 2026-12-30: one review of the whole of M9 at the demo. The checkpoint 9.2 of the implementation plan is part of the demo (M9 story plans, section 2).
- Owner: a product line that has tickets cannot be edited to another site or product.
- Owner: a ticket cannot be resolved while its product is unknown.
- The owner accepted M9 on 2026-12-31 and gave the go-ahead for M10. No demo run from the coordinating session is recorded.

Follow-ups:

- Fixed after the walk-through: the message for resolving without a product ([#474](https://github.com/ahmedezzat85/hrflow/pull/474)) and slow Arabic ticket search ([#477](https://github.com/ahmedezzat85/hrflow/pull/477)).
- Some contract cover tests can fail when a test run crosses midnight in Cairo. Not fixed yet.
- Finance, Add Company Bank / Cash Account: "Account Number / IBAN" is not marked as required, but saving without it is refused.
- Finance invoice activity timeline: a payment recorded as Stripe link reads "recorded via bank_transfer".

## Notes for M10

- All five pull requests of the [M10 story plans](m10-story-plans.md) are on `main`. M10-4 and M10-5 were each reviewed by a session that did not write them; findings were fixed before merge. The demo (story plans, section 8) has not been run.
- M10-5 changed one line of HRFlow (the copy of the Support menu permissions in `be/routers/auth.py`).

Choices made where the plan was silent, for the owner to confirm:

- After a refused or voided invoice with nothing started, a new price may be sent; it replaces the old one.
- Annual support already paid, even partly, still counts for its ticket after the ticket moves to another site. The new site gets no cover from it.
- A part-paid price for another product, with no work done, stays with its invoice and is not in the unpaid list.
- Waiving annual support cancels the request, but the contract may show again as not invoiced.
- A part-paid charge cannot be waived. Asking for a release needs `desk.ticket.write`.
- Critical tickets opened before M10 get no charge added for them.
- The check that a client text names no other client matches full names only.

Follow-ups:

- After a refused or voided price is replaced by a pay-first one on a ticket that is not critical, the unpaid list gives the reason as critical.
