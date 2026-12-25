# Sign-in security fixes

**Status:** Deferred by the owner, December 23, 2026. Nothing here is implemented.
**Deadline:** fix 1 when the test laptop is opened to the internet; 2 and 3 before HRFlow moves to the cloud; 4 and 5 before the first new app holds real data. See [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md).
**Source:** review of `be/auth.py`, `be/google_oauth.py`, `be/routers/auth.py`, `be/core/permissions.py` and `deploy/prod/nginx/` on December 23, 2026. The 30 tests in `be/tests/test_oauth_sessions.py` passed.

The base is sound: authorization-code flow with PKCE, `HttpOnly` cookie, encrypted refresh tokens, cross-site write check, and permissions read from the database on every request.

## Summary

| # | Gap | Risk | Migration |
|---|---|---|---|
| 1 | Rate limits do not see the real client address | Medium once behind a tunnel or load balancer | No |
| 2 | No idle limit, no recent sign-in for sensitive actions | Medium | Possibly |
| 3 | No way to end a session without archiving the user | Medium | No |
| 4 | Users are matched by email only | Low | Yes |
| 5 | Workspace claim is not required | Low | No |

## 1. Real client address for rate limits

- **Today:** `nginx.conf` limits by `$binary_remote_addr` (10 sign-in requests a minute, 20 API requests a second). Behind a tunnel or load balancer that is the proxy's address, so all users share the limits. One sign-in uses two requests.
- **Fix:** set the real address with `set_real_ip_from` and `real_ip_header`, trusting only the proxy's address. Never trust the header from anyone else, or a caller can fake it and avoid the limit.
- **Done when:** two clients behind the proxy get separate limits, and a forged header sent directly to nginx is ignored.

## 2. Idle limit and recent sign-in

- **Today:** a session lasts up to `SESSION_MAX_AGE_DAYS` (30) however long it is unused. Payroll approval needs nothing more than an open session.
- **Fix, idle:** end a session unused for a set time (proposed: 12 hours). `auth_sessions.last_refreshed_at` can be used, but it moves only when a token is renewed, so it is accurate to about an hour. **Once the Support service exists,** its renewals must send the time of the user's last real action, and that time decides, not the renewal itself (architecture plan, "Idle limit").
- **Fix, sensitive actions:** require a sign-in within the last 15 minutes (proposed) for payroll approval and payment, revealing bank details, and changing roles.
- **Check first:** whether Google can be made to ask for the password or second step again. If not, this only proves a new trip through Google, and Workspace's own session-length setting is needed as well.
- **Done when:** an idle session gets a 401 and the normal session-expired screen; a sensitive action with an old sign-in is refused by the backend, and work in progress is not lost.

## 3. Sign out everywhere

- **Today:** `revoke_user_sessions()` exists but is called only when a user is archived.
- **Fix:** an action for users on their own sessions, and for admins with `system.users.manage` on anyone's. Record it in the audit log.
- **Decide:** `revoke_user_sessions()` also revokes the user's API tokens (MCP server). Keep that for admins; for a user's own action, say so on screen.
- **Done when:** the other browser's next request gets a 401.

## 4. Match on Google's permanent account id

- **Today:** `_find_user_by_email()` decides who is signing in. If a company address is given to a new person and the old HRFlow user was not archived, they open the old account.
- **Fix:** add a unique, nullable `users.google_sub`. Store it at first sign-in and match on it afterwards. If the email matches but the id differs, refuse and log it.
- **Needs:** an admin action to clear the stored id, for a Google account that was deleted and recreated.
- **Done when:** a different Google account with the same email is refused, and existing users sign in once without noticing.

## 5. Require the Workspace claim

- **Today:** `check_workspace_domain()` accepts `hd or email_domain`. An account with no `hd` claim passes if its email ends in the company domain.
- **Fix:** when `ALLOWED_WORKSPACE_DOMAIN` is set, require `hd` to equal it.
- **Check first:** that every current user is a Workspace account, or they will be locked out.
- **Existing test:** `test_audit_low_findings.py` expects the email fallback to pass, so it must be changed on purpose.
- **Also:** the app starts in production without `ALLOWED_WORKSPACE_DOMAIN`, on purpose (D-013, `test_config_validation.py`); only the production compose file demands it. The owner confirmed on December 23, 2026 that only company Workspace users sign in, so record a decision replacing that part of D-013 and enforce the setting in `Config.validate()`. A comment in `config.py` already says it is required.
- **Done when:** a token with a matching email and no `hd` is refused.

## Owner checks (no code)

- [ ] 2-step verification is required for everyone in Google Workspace. HRFlow relies on Google for this.
- [ ] Secret keys: finding C-1 of the November 2026 audit could have exposed `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, the OAuth secret and the database password. The code now refuses such paths. Confirm the keys were replaced, or that only trusted admins ever held `finance.bill.write`.

## Suggested delivery

One pull request for 1, one for 3 and 5, one for 4 (migration), one for 2 (largest, touches payroll screens). Each needs backend tests; 2 and 3 also need UI tests. All are High-Risk Changes under `AGENTS.md`.
