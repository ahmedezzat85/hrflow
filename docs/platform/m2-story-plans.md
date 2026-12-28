# M2 story plans: sign-in and permissions

**Status:** Written December 27, 2026. The owner accepted the four decisions in section 1 the same day (D-077). Design round 0 was accepted the same day ([screens](mocks/round-0/README.md)). The owner approved the account menu, sign-out and sign-in screens afterwards (D-079). The home page story is split into SIGN-6c, 6d and 6e. No M2 code is written. Coding starts after M1 is accepted and the owner gives the go-ahead.
**Read first:** [architecture-plan.md](architecture-plan.md) ("Sign-in across services"), [implementation-plan.md](implementation-plan.md) (M2), [sign-in-security-fixes.md](sign-in-security-fixes.md).

This page splits the six M2 stories into small ones, one pull request each. The approved rules are not repeated here; section 1 lists what the owner decided on top of them.

## 1. Decisions of the owner

| # | Question | Decision | Used in |
|---|---|---|---|
| 1 | A person has exactly **one role** in HRFlow, and the database enforces it. Someone in Finance could not also be a Contracts officer without a combined role. Allow a second role, only for Contracts and Support Desk? | Yes: one HRFlow role plus one app role. Combined roles would multiply with every mix of jobs | SIGN-1b |
| 2 | Super Admins receive every new permission automatically. The story says nobody does. Keep it for them? | Yes, as the only exception. They can give themselves any role's rights anyway | SIGN-1a |
| 3 | HRFlow has no idle limit yet (deferred fix 2, planned as CLD-3). Build it in M2? | No. M2 records the last real action from Support; CLD-3 records it in HRFlow and enforces the limit | SIGN-3b |
| 4 | Does "Sign out everywhere" also cancel the person's API tokens (used by the MCP server)? | A person's own action keeps them and says so on screen. An administrator's action cancels them | SIGN-4b |

## 2. The small stories

| Story | Size | Depends on | Design round 0 |
|---|---|---|---|
| LOG-1 Log fixes from the M1 review | S | - | No |
| SIGN-1a App permissions | M | - | No |
| SIGN-1b App role on the Access page | M | 1a | No (existing page) |
| SIGN-1c Suggested roles | S | 1b | No |
| SIGN-2a Test sign-in stack | M | - | No |
| SIGN-2b Person tokens and keys | M | 1a | No |
| SIGN-2c Sign-in codes | M | LOG-1, 2b | No |
| SIGN-2d Waiting sign-in survives Google | S | 2a, 2c | No |
| SIGN-3a Support session | M | 2c | No |
| SIGN-3b Renewal and last action | M | 3a | No |
| SIGN-3c Signed-out and unavailable screens | S | 3b, 6b | **Yes** |
| SIGN-4a Access removal | M | 3b | No |
| SIGN-4b Sign-out | M | 4a | Buttons only |
| SIGN-5a Support request checks | S | 3a | No |
| SIGN-5b HRFlow read checks and browser proof | M | 2a, 5a | No |
| SIGN-6a Vue project base | M | - | No (no screens) |
| SIGN-6b App shell | M | 3a, 6a | **Yes** |
| SIGN-6c Home page and app cards | M | 1a, 6b | **Yes** |
| SIGN-6d Apps on HRFlow's left strip | S | 6c | **Yes** |
| SIGN-6e What waits on each card | S | 6c | **Yes** |

**Order:** LOG-1, 1a, 2a and 6a can start first and do not depend on each other. Then 1b, 1c, 2b, 2c, 2d, 3a, 3b, 4a, 4b, 5a, 5b. The stories marked **Yes** wait for the approved round 0. In 4b, the endpoints can be built first; the buttons wait for the shell.

## 3. Rules for every story

- **HRFlow stays as it is while the link is off.** With `PLATFORM_LINK_ENABLED=false`, new routes do not exist, no message is written and `platform_kit` is not imported. Each HRFlow story has a test for this. SIGN-1a and 1b are the exception: permissions and roles show on the Access page either way.
- **Migrations only add,** and also run on a throwaway PostgreSQL copy. Production applies them at its next HRFlow release, so the owner chooses when to release.
- **New settings** go into `.env.example`, `.env.prod.example` and compose (`test_env_contract.py`).
- **Secrets** (codes, `code_verifier`, tokens, renewal credentials, session ids) are never logged, returned in errors or stored readable.
- **High-Risk steps** of `AGENTS.md` apply to every SIGN story.
- **Test data is made up.** No test talks to Google.

## 4. Stories

### LOG-1 Log fixes from the M1 review (S)

- **Delivers:** `code_verifier` and `code_challenge` are hidden in logs. An unexpected error is logged once with its tracking id.
- **Changes:** `platform_kit/logs.py` (names to hide); `platform_kit/web.py` (`CorrelationMiddleware` logs the error itself, because the server logs it after the id is cleared).
- **Tests:** both names hidden in every form already tested; a real uvicorn process that fails writes the id on the error line; `status_code` stays readable.

### SIGN-1a App permissions (M)

- **Delivers:** the permissions of both apps in HRFlow's catalog.

| Key | Allows | Agent | Manager | Officer | Viewer |
|---|---|---|---|---|---|
| `contracts.client.read` | See clients, sites and contacts | Yes | Yes | Yes | Yes |
| `contracts.client.write` | Edit sites, contacts and product support settings | Yes | Yes | Yes | - |
| `contracts.agreement.read` | See agreements and cover, with prices | Yes | Yes | Yes | Yes |
| `contracts.agreement.write` | Record and change agreements | Yes | Yes | Yes | - |
| `contracts.billing.request` | Ask Finance for an invoice | Yes | Yes | Yes | - |
| `contracts.cover.release` | Release early, give grace | - | Yes | - | - |
| `contracts.trusted_client.manage` | Set trusted clients and their limits | - | Yes | - | - |
| `contracts.unpaid.read` | See the unpaid list | - | Yes | - | - |
| `contracts.sla.manage` | Set response and resolution targets | - | Yes | - | - |
| `desk.ticket.read` | See tickets | Yes | Yes | Yes | Yes |
| `desk.ticket.write` | Open and work tickets, record sessions and versions | Yes | Yes | - | - |
| `desk.charge.price` | Price extra work on a ticket and ask for its invoice | Yes | Yes | - | - |
| `desk.release.manage` | Add product releases, mark one as faulty or no longer supported | - | Yes | - | - |
| `desk.connection.read` | View connection details | Yes | Yes | - | - |
| `desk.charge.waive` | Waive charges | - | Yes | - | - |
| `desk.file.purge` | Delete a file for good | - | Yes | - | - |

  `write` includes `read` of the same item. The Officer's `desk.ticket.read` is for the tickets shown inside Contracts (TKT-8). Agents and managers work in both apps, with amounts, and can do everything the Officer can (D-079). `contracts.billing.request` is for contracts; `desk.charge.price` covers only the extra work on a ticket. A person without `contracts.agreement.read` still sees whether a ticket is covered, but not what a contract costs or owes.
- **Changes:** `be/core/permission_catalog.py`; `has_admin_surface` in `be/core/permissions.py`; the mock catalog in `fe/public/js/system-access.js`.
- **The admin portal:** `has_admin_surface` counts every permission outside self-service, so one Support Desk permission would open HRFlow's admin portal. Keys starting with `contracts.` or `desk.` must not count.
- **A person with app permissions only,** with no employee record, would land in the employee portal, which fails to load without one and shows an error and empty pages. They get a plain page that says HRFlow has nothing for them and links to their apps. SIGN-6c replaces it.
- **Fails safely:** a permission HRFlow does not know is refused. API tokens gain nothing, because a token is limited to its own scopes.
- **Tests:** app keys alone give the employee portal, and app keys with an HR key give the admin portal; app-only external user signs in and sees no error; no existing role changes; a Super Admin has all the new keys, and nobody else has any; no API token scope includes the new keys.

### SIGN-1b App role on the Access page (M)

- **Delivers:** a second, optional role choice for Contracts and Support Desk, beside the HRFlow role.
- **Changes:** migration: `roles.area` and `user_roles.area` (`hrflow` or `apps`, existing rows `hrflow`); the unique rule changes from one role per user to one per user and area. `access_service.py`: `set_user_role` replaces only the role of the same area. Access page and its mock data. The RBAC documents follow D-077, which replaces the single-role rule of D-011 and D-012.
- **Rules:** a role holds permissions of its own area only, checked on save. The existing protections stay: nobody changes their own access, and the last Super Admin stays. An external user must keep at least one role of either area.
- **Fails safely:** the permissions of both roles are already combined by `resolve_access`; a role with keys of the wrong area is refused with 422.
- **Going back:** the downgrade refuses while anyone holds two roles, instead of dropping one silently.
- **Tests:** a Finance user gains and loses an app role with the Finance role untouched; two roles of one area refused by the database; wrong-area key refused; migration keeps every current role; UI test for choosing, changing and clearing it.

### SIGN-1c Suggested roles (S)

- **Delivers:** Support agent, Support manager, Contracts officer and Viewer, with the permissions in the table above.
- **Changes:** one migration that adds the four roles, unlocked and assigned to nobody. An existing role with the same name is left alone. They are not re-created at start, so an administrator can change or delete them.
- **Tests:** four roles with the right permissions and no users; a name clash changes nothing; a deleted role stays deleted after a restart.

### SIGN-2a Test sign-in stack (M)

- **Delivers:** a complete sign-in on the test stack, with made-up people and no Google.
- **Why:** HRFlow's Google addresses are fixed in the code, and the test stack has a client id that is not real. Without this, no browser test of M2 can run.
- **Changes:** `deploy/test/` only: a small fake Google (sign-in, token and key endpoints, with a switch for "refused" and "unavailable"); a test-only start script that points HRFlow at it; a front door with HTTPS and a throwaway certificate. **Production code gets no setting to replace Google.**
- **Addresses:** `hrflow.demo.localhost` and `support.demo.localhost`, on `127.0.0.1` only. Two names under one parent are needed to test what browsers send between them, and `__Host-` cookies need HTTPS.
- **Front door:** routes `/api/` and pages only. `/internal` is never routed.
- **Tests:** a made-up user signs in to HRFlow in a browser; `/internal` answers 404 on both names; a check that the production image does not contain the fake Google or the start script.

### SIGN-2b Person tokens and keys (M)

- **Delivers:** HRFlow can sign a token for a person, and Support can check it.
- **Changes:** migration: `users.public_id` (random UUID, filled for existing users) and `users.access_version` (starts at 0). New `platform_kit/person_auth.py`. HRFlow publishes its public keys at `GET /internal/v1/sign-in/keys`. New settings for the signing key file and id.
- **Token:** Ed25519; type `person+jwt`; issuer `hrflow`; audience `support`; person's public id; name; permissions starting with `contracts.` or `desk.` only; grant id; access version; 1 hour. It holds no email, role name, HR permission or HRFlow's own numeric id.
- **Keys:** separate from the service keys. Two can be valid at once. Support caches them and asks again when it meets an unknown key id, at most once a minute.
- **Fails safely:** with no usable key, no token is accepted. HRFlow refuses to start with the link on and no signing key.
- **Tests:** wrong audience, issuer, type, key, algorithm, and expired or altered tokens refused; a service token is refused as a person token and the reverse; HRFlow's own API refuses a person token; both keys work during a change; every user has a different public id after the migration.

### SIGN-2c Sign-in codes (M)

- **Delivers:** the standard code flow between Support and HRFlow, with `state` and PKCE.
- **Library:** the architecture plan asks for a maintained library. Use `oauthlib` in HRFlow: it is not tied to a web framework and its code flow supports PKCE. Authlib documents its server side for Flask and Django only. The first commit proves that `oauthlib` fits; if it does not, stop and ask the owner before writing the flow by hand.

| Endpoint | Called by | Does |
|---|---|---|
| `GET /api/auth/app/authorize` | Browser | Checks the HRFlow session and app permissions, then returns to Support with a code |
| `POST /internal/v1/sign-in/token` | Support's backend | Exchanges the code for a token and a renewal credential |

- **Changes:** migration: `app_sign_in_codes` (hash of the code, user, HRFlow session, return address, challenge, expiry, used time) and `app_grants` (id, user, HRFlow session, service, hash of the renewal credential, ended time). `platform_link` gets the endpoints, and its allowed list the new route. The sign-in rate limit in nginx covers the new address.
- **Rules:** a code lives 60 seconds and works once. The return address must match a configured one exactly. PKCE is required, `S256` only. Support proves itself with its service identity, so there is no shared client secret. Permissions are read again at the exchange, not kept from the first step.
- **Fails safely:** an unknown return address shows an error in HRFlow and never redirects. A person with no app permission returns with "no access" and no code. A code used twice is refused, and the grant it made is ended.
- **Tests:** each rule above; two exchanges of one code at the same moment give one token; a person archived between the two steps gets nothing; an ended HRFlow session gives no code; codes and credentials are absent from logs and stored only as hashes.

### SIGN-2d Waiting sign-in survives Google (S)

- **Delivers:** a signed-out person who opens Support signs in with Google once and lands in Support.
- **Problem:** `_return_to_app` always returns to HRFlow's front page, so the waiting request is lost.
- **Changes:** `be/routers/auth.py`: the signed sign-in cookie also keeps the waiting request. After Google, HRFlow continues at its own `authorize` address with those values, and checks them again there. The cookie never holds a free address to return to.
- **Fails safely:** a refused, cancelled or expired Google sign-in shows today's login page with its message. The waiting request ends with the cookie.
- **Tests:** full path in the browser on the test stack; a changed cookie refused; an outside address refused; today's HRFlow sign-in tests unchanged.

### SIGN-3a Support session (M)

- **Delivers:** Support's own sign-in, session and permission check.
- **Changes:** migration: `service.app_session` (hash of the session id, person's public id and name, permissions, grant id, encrypted renewal credential, token expiry, access version, last action, "must renew" version, ended time). New `app/service/sign_in.py`. A `require_permission(...)` for modules.

| Endpoint | Does |
|---|---|
| `GET /api/session/start` | Starts the sign-in and remembers which page was wanted |
| `GET /api/session/callback` | Checks `state`, exchanges the code, makes the session |
| `GET /api/session` | The person's name and app permissions, for the screens |

- **Rules:** cookie `__Host-support_session`, as the architecture plan says; it holds only a random id. A second short cookie ties the sign-in to this browser. The token itself is not kept after it is checked. The wanted page must be a path under `/contracts` or `/desk`.
- **Fails safely:** no session gives 401, no permission gives 403, and the reply never says which records exist. Every route needs a permission unless it is on a short public list; a test fails for any route on neither.
- **Audit:** sign-in and session end are recorded with the person. Session ids and credentials are not.
- **Tests:** a callback from another browser refused; a changed `state` refused; no token or credential in any reply to the browser; a user without Contracts permissions refused by the Contracts API; the database holds no readable session id.

### SIGN-3b Renewal and last action (M)

- **Delivers:** people stay signed in while they work, without noticing the renewal.
- **Changes:** `POST /internal/v1/sign-in/renew` in HRFlow; the part of `_check_and_renew_session` that checks the session and asks Google moves into one function used by both; migration: `auth_sessions.last_action_at`.
- **Renewal:** on a request, when the token has under 5 minutes left or access has changed. One request renews and the others wait for it. HRFlow checks the grant, the session row, its 30-day end and Google, exactly as for its own renewal, then reads the permissions again.
- **Last action:** a request counts as a real action unless the screen marks it as a background refresh. Support saves the time at most once a minute and sends it with each renewal. HRFlow keeps the latest time and ignores one in the future.

| HRFlow answers | Support does |
|---|---|
| New token | Continues with the new permissions |
| Session ended | Ends its session: 401 "signed out" |
| No app permission left | Ends its session: 403 "no access" |
| Unavailable, or Google unreachable | Continues until the token expires, then 503 "sign-in unavailable". The session is kept and continues once HRFlow is back |

- **The renewal credential** is not replaced at each renewal, so a lost reply cannot sign anyone out. It works only together with Support's service identity.
- **Tests:** each row above; 20 requests at once cause one renewal; Google refusing ends both sessions; a background refresh does not move the last action; HRFlow's own renewal tests unchanged.

### SIGN-3c Signed-out and unavailable screens (S)

- **Delivers:** the round 0 screens for signed out, no access and sign-in unavailable.
- **Design:** signed out and no access are accepted. "Sign-in unavailable" and "sign-in is back" are [approved](mocks/round-0/README.md) with one change: while sign-in is unavailable, every button that saves something is switched off, such as "Start session", "Wait" and "Resolve".
- **Rules:** text typed in a form stays on the screen while sign-in is unavailable. Signing in again returns to the same page.
- **Tests:** browser tests for each state, light and dark, including typed text that survives.

### SIGN-4a Access removal (M)

- **Delivers:** a removed or changed access takes effect in Support within a minute.
- **Message:** `access.changed` v1: the person's public id and whether they are active. The record version is `users.access_version`, raised by one with every message. It holds no name, email, role or permission.
- **Sent when:** a user is archived or deleted (also through their employee); their role changes; the permissions of their role change (a role in use cannot be deleted); one or all of their sessions end, also when Google ends one. Only for people who have a live Support grant.
- **Changes:** `access_service.py` and `auth.py` add the message **before** their commit, in the same transaction. After the commit, `send_now` (already in `platform_kit`) delivers it in the background, so the administrator does not wait. The worker retries.
- **Support does:** not active: ends all the person's sessions. Active: marks them "must renew", so the next request asks HRFlow before anything else. The message is only a signal; the truth always comes from the renewal. This is why a late, repeated or skipped message can do no harm.
- **A change during a sign-in:** HRFlow locks the person's row in the code exchange and in the change, so one always sees the other. Support locks the person's access version while it saves a new session or applies the message; a new session older than the last change is marked "must renew" at once.
- **Fails safely:** a session marked "must renew" is refused while HRFlow cannot be reached. If every message fails, the 1-hour token is the limit.
- **Tests:** each cause above; a role used by several people sends one message each; messages out of order; a crash between the change and the delivery; a renewal running at the same moment does not clear a newer mark; nothing written while the link is off; on the test stack, access ends within a minute.

### SIGN-4b Sign-out (M)

- **Delivers:** "Sign out" and "Sign out everywhere", in both services.
- **Design:** the account menu, the confirmation and the signed-out screens are [approved](mocks/round-0/README.md).

| Action | Ends | Also |
|---|---|---|
| Sign out in Contracts or Support Desk | The Support session, for both apps | HRFlow stays signed in, so opening an app signs in again at once. The screen says so |
| Sign out in HRFlow | That HRFlow session and the Support sessions opened from it | - |
| Sign out everywhere (own) | All the person's sessions, in every browser and both services | API tokens stay, and the screen says so |
| Sign out everywhere (administrator) | The same, for the chosen person | Needs `system.users.manage`; API tokens are cancelled |

- **Changes:** `POST /api/session/end` and `/end-everywhere` in Support; one internal HRFlow endpoint that ends a grant or all sessions; HRFlow endpoints for its own account menu and the Access page. `revoke_user_sessions` stops cancelling API tokens by itself: each caller says what it wants, and archiving still cancels them.
- **This also delivers** fix 3 of the deferred sign-in fixes.
- **Fails safely:** Support ends its own session first. If HRFlow cannot be reached, "everywhere" says plainly that the other sessions are still open.
- **Audit:** every "everywhere" action, with who did it and to whom.
- **Tests:** each row, with two browsers; archiving still cancels API tokens; an administrator without the permission refused.

### SIGN-5a Support request checks (S)

- **Delivers:** Support accepts browser requests only from its own pages.
- **Changes:** one middleware: any POST, PUT, PATCH or DELETE under `/api` without the exact own `Origin` is refused, also when it is missing. Reads that come from another hostname are refused by `Sec-Fetch-Site`; opening the sign-in addresses is allowed. Own Content Security Policy. No CORS headers at all. `/internal` keeps its service identities instead.
- **Setting:** `SUPPORT_PUBLIC_ORIGIN`, required; the service does not start without it.
- **Tests:** missing, `null`, sibling, other-port and look-alike origins refused; own origin accepted; a test that no GET route writes, except the listed sign-in ones.

### SIGN-5b HRFlow read checks and browser proof (M)

- **Delivers:** proof that neither service's pages can read or change the other's data.
- **Changes:** HRFlow refuses reads under `/api` that a page on another hostname makes, using `Sec-Fetch-Site`. Allowed: its own pages, a person opening a link, requests without the header (such as API tokens), and addresses in `ALLOWED_ORIGINS`.
- **Rule:** the Support address is never added to `ALLOWED_ORIGINS`, which would allow both reading and writing. HRFlow refuses to start in production if it finds it there.
- **Takes care of:** the development setup with two ports, links to documents and the return from Google, which must keep working.
- **Tests:** a browser signed in to both services on the test stack: a script on each hostname tries to read, change and frame the other, and all fail. HRFlow's existing UI tests pass.

### SIGN-6a Vue project base (M)

- **Delivers:** an empty Vue project that builds, is tested and is served, with no visible screens.
- **Changes:** `support/fe`: Vue 3, TypeScript, Vite, Vue Router, Pinia, Tailwind with only the colours of `fe/src/styles/tokens.css`, two entry pages, text files for translation, and an API client generated from the backend. The pipeline builds and checks it. The front door serves it with the API on the same hostname.
- **Tests:** build, type check and lint run in the pipeline; `v-html` and colour values outside the tokens fail the lint; an outdated API client fails the check.
- **Note:** the architecture plan speaks of a folder `fe/shared/`; the later implementation plan reads the tokens from `fe/src/styles/tokens.css`. This follows the later one.

### SIGN-6b App shell (M)

- **Delivers:** the shared frame of both apps from round 0: name, menu, app switcher, account menu, light and dark.
- **Rules:** the menu shows only what the person may open; the backend still checks everything. The switcher is the accepted strip on the left: Contracts, Support Desk, Finance, Payroll, HR and System, as permitted.
- **Design:** the account menu is [approved](mocks/round-0/README.md).
- **Tests:** each suggested role sees the right menu; keyboard use; light and dark; the design's screen sizes.

### SIGN-6c Home page and app cards (M)

- **Delivers:** HRFlow's home page with one card for each app the person may use: Contracts, Support Desk, Finance, Payroll, HR and System, as in the [accepted design](mocks/round-0/README.md). No waiting items yet.
- **Changes:** `/api/auth/me` also returns the person's apps, worked out on the backend. A new page in `fe/`, in plain JavaScript as the rules for HRFlow require. Mock mode with one, two and three apps.
- **Rules:** a person with one app opens it directly, so today's users see no change. HRFlow counts as one app here, however many of its areas the person sees. Saved links to HRFlow pages still open those pages. With the link off, no cards appear. SIGN-1a's plain page for app-only people is replaced by this one.
- **Tests:** the cards of each suggested role; a single-app person sees no home page; a saved link still works; an app-only person reaches their app; light and dark.

### SIGN-6d Apps on HRFlow's left strip (S)

- **Delivers:** Contracts and Support Desk on the strip that HRFlow already has (HR, Finance, Payroll, System), and a way back to Home, so a person moves between apps without going through Home.
- **Changes:** `fe/src/partials/admin/sidebar.html` and `fe/public/js/admin-nav.js`, using the apps from 6c. Mock mode.
- **Rules:** a person without Contracts or Support Desk sees the strip as today. HRFlow's own strip buttons behave as today (D-010, D-015).
- **Open:** the employee portal has no strip and none is drawn. Decide how a person there reaches the apps before this story starts (proposed: links in its side menu).
- **Tests:** each suggested role sees the right buttons; keyboard use; phone width; light and dark.

### SIGN-6e What waits on each card (S)

- **Delivers:** on each HRFlow card (Finance, Payroll, HR, System), what waits for this person, "nothing is waiting", or "cannot be checked".
- **Changes:** one HRFlow endpoint that returns the counts the person may see; the cards from 6c show them. Mock mode with a card that cannot be checked.
- **Rules:** only items the person may act on are counted, checked on the backend. One count that fails does not stop the others. The story starts by listing which of the drawn items HRFlow can count today.
- **Not included:** what waits in Contracts and Support Desk. M2 creates no work there; the first story that does adds the count, and settles how HRFlow asks Support (architecture plan, section 9).
- **Tests:** each role's counts; a person without the permission gets none; a failing count; light and dark.

## 5. Do the stories cover what was approved?

| Approved point | Covered by |
|---|---|
| SIGN-1: keys exist; suggested roles; nobody receives a permission automatically | 1a, 1c; Super Admins are the exception (decision 2) |
| SIGN-2: `state` and PKCE; codes once, within a minute, to listed addresses | 2c |
| SIGN-2: tokens name one service, last 1 hour, private key, two keys at once | 2b |
| SIGN-2: HRFlow and other services refuse them | 2b |
| SIGN-3: the browser holds only a random id | 3a |
| SIGN-3: silent renewal with the last real action; background does not count | 3b |
| SIGN-3: HRFlow down: work continues until expiry, then a clear message | 3b, 3c |
| SIGN-4: archived or changed access applies within a minute | 4a |
| SIGN-4: "Sign out everywhere" ends both services' sessions | 4b |
| SIGN-5: browser proof both ways; exact own `Origin` | 5a, 5b |
| SIGN-6: only permitted cards; single app opens as today; one shared shell | 6b, 6c, 6d, 6e |

## 6. Not in M2

- **Enforcing the idle limit** and a recent sign-in for sensitive actions: CLD-3. Test 11 of the architecture plan passes only after that.
- **Deferred fixes 1, 4 and 5** (client address, Google account id, Workspace claim): they keep their dates in the deployment plan. Fixes 4 and 5 must be done before real data enters the new apps.
- **Copies of staff** for assignment lists: MSG-3 in M3. Until then Support knows only the people who signed in.
- **Turning the link on in production:** no part of M2 does it.

## 7. Demo at the end of M2

On the test stack, with made-up people:

1. A Support agent opens Support Desk, signs in once and lands on the page they asked for.
2. The home page shows HRFlow and Support Desk to one person, and opens HRFlow directly for another.
3. An administrator changes the agent's role, then archives them. Each takes effect within a minute.
4. HRFlow stops: the agent keeps working until the token ends, then sees a clear message. It starts again and the work continues.
5. "Sign out everywhere" ends two browsers.
6. A page on one hostname tries to read and change the other, and fails.
