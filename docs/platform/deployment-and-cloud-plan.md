# Deployment and cloud plan

**Status:** Baseline approved by the owner, December 25, 2026. The Support service (M1) has a test stack only; no deployment or cloud work here has started. Progress: [implementation-status.md](implementation-status.md).
**Last reviewed:** December 23, 2026
**Mandatory phases and gates:** [deployment-phases.md](deployment-phases.md) (D-082). It proposes a BETA environment in the cloud instead of stage 2 below, the old laptop; the owner still has to confirm this.
**Covers:** where the platform runs, how it is protected, backed up, watched and updated. What the apps do is in [architecture-plan.md](architecture-plan.md).

## 1. Three stages

| Stage | Where | Purpose | Data | Reachable from |
|---|---|---|---|---|
| 1 | Current PC | Build the new apps | Made up | That PC only |
| 2 | Old laptop | Test real remote access, restarts, updates and restores | Made up | Internet, company Google accounts only |
| 3 | Cloud | Real use | Real | Internet, company Google accounts only |

**Three rules hold in every stage:**

1. The same container images run in all three. Only settings and secrets change.
2. Test and production never share a database, a secret, a Google sign-in client, a file folder or a network. A test app never calls production HRFlow.
3. **Real client, employee or payroll data goes only where the go-live checklist (section 6) has passed.** HRFlow production on the current PC is the one existing exception. `deploy/local/prod-copy.ps1` creates a real copy of production, so its output must never be placed on the laptop. A second exception (D-091): the owner may run a test copy of HRFlow with Contracts and Support Desk on such a copy, on the development PC only ([TEST-1](m6-story-plans.md)).

HRFlow production stays on the current PC until stage 3. The Support service (which runs the Contracts and Support Desk apps) signs in through HRFlow, so stages 1 and 2 each run their own **test HRFlow** with made-up staff.

## 2. Stage 1: the current PC

This PC also runs production HRFlow, so the main risk is a development mistake damaging it.

| Concern | Rule |
|---|---|
| Separation | Own Compose project, network, volumes, ports and PostgreSQL container |
| Load | CPU and memory limits on every test container, so a runaway test cannot starve production |
| Hostnames | `hrflow.localhost` and `support.localhost`, so cookies and cross-site checks behave as in production |
| Exposure | Test ports listen on `127.0.0.1` only |
| Files | Local folder driver; no Google Drive access |
| Sign-in | A separate Google sign-in client for testing |
| Disk | Watch free space: a full disk stops production PostgreSQL too |

**Done when:** both services start with one command, the tests between them pass, and production HRFlow is unaffected while they run.

## 3. Stage 2: the old laptop

### Setup

- **System:** current Ubuntu Server LTS, not Windows. It uses less memory, does not restart itself for updates in the middle of the day, and matches the cloud server, so this stage rehearses the real one. If the laptop must keep Windows, use Docker Desktop and expect differences.
- **Minimum:** 8 GB memory and an SSD. Check the battery: an old swollen battery left on charge is a fire risk; remove it or replace it.
- **Always on:** disable sleep and lid-close sleep, use a cable instead of Wi-Fi, set it to power on after an outage if the BIOS allows.

### Remote access

```mermaid
flowchart LR
  B[Staff browser] -- HTTPS --> E[Cloudflare: Access check, company Google account]
  E -- tunnel opened from inside --> T[cloudflared on the laptop]
  T --> N[nginx] --> A[hrflow-test, support-test]
  A --> P[(PostgreSQL, no open port)]
```

- **Cloudflare Tunnel, no router port opened.** The laptop connects outwards, so your home or office address is not exposed.
- **Cloudflare Access in front of every hostname**, allowing only the company's Google Workspace. An outsider sees only a Cloudflare sign-in page and cannot reach an unfinished app. A free plan for under 50 users is advertised; check its current limits.
- **Hostnames one level deep:** `hrflow-test.domain.ai` and `support-test.domain.ai`. Cloudflare's free certificate does not cover two levels (`hrflow.test.domain.ai`).
- **Trade-off:** Cloudflare decrypts the traffic at its edge. Fine for test data; a decision to repeat for real data.
- **Administration:** SSH with keys only, no passwords, from the local network or through Access. Never published directly.

### Protection

| Concern | Rule |
|---|---|
| Laptop is stolen | Full-disk encryption. It then needs a password after each restart; TPM unlock avoids this if the laptop has the chip |
| Laptop is broken into | Put it on a guest network, so it cannot reach the production PC |
| Secrets | Its own, newly generated, in a root-only file. Nothing copied from production |
| Real address of the user | Apply sign-in fix 1: behind a tunnel every user looks like one address and shares one rate limit |
| Updates | Automatic security updates, with restarts at a fixed night hour |
| Deploying | Pull a finished image and start it, by one script over SSH. **Do not install a GitHub runner on it** (section 5) |

### What this stage must prove

- [ ] Staff on another network and on a phone sign in, and move between HRFlow, Contracts and Support Desk without signing in again.
- [ ] A personal Gmail account is refused, and so is a direct request to `/internal`.
- [ ] Two users get separate rate limits.
- [ ] Pull the power plug: everything returns without help and no message is lost.
- [ ] Disconnect the internet for 10 minutes: work continues afterwards and events are delivered.
- [ ] A bad release is rolled back in under 10 minutes.
- [ ] The databases are restored onto the PC from last night's backup, using only the written steps.
- [ ] An alert reaches your phone when the laptop is switched off.
- [ ] An expired Access session shows a sign-in page, not a broken screen.

**This is not a home for real use.** One old disk, one power supply and one internet line are three single points of failure.

## 4. Stage 3: the cloud

### Layout (recommended: Google Cloud, since sign-in and Drive already use Google)

```mermaid
flowchart TB
  U[Staff browser] --> LB[HTTPS load balancer + Google sign-in check]
  LB --> VM[HRFlow on one VM, no public address]
  LB --> CR[Support service on Cloud Run: pages and API]
  VM --> DB[(Cloud SQL, private address)]
  CR --> DB
  CR --> B[Support files]
```

| Piece | Choice | Why |
|---|---|---|
| HRFlow | One VM with the existing Compose stack | It keeps payroll previews and repeat-request protection in memory, so it can run only one process |
| Support service (both apps) | Cloud Run, one service holding pages and API | Not on HRFlow's VM: containers on one VM share its cloud identity and fail together with payroll. On Cloud Run the Support service has its own identity and limits |
| Workers | A scheduled job every minute on Cloud Run; a container on the VM for HRFlow | Cloud Run stops idle services, so a background loop there is not reliable. Urgent messages (access removal) are sent at once and only retried by the worker |
| Database | One Cloud SQL PostgreSQL, one database and login per service, no public address | Patching, encryption and point-in-time recovery are included |
| Support service's files | Two private buckets: signed contracts, and ticket attachments | Contracts must be kept; ticket files must be erasable. Different rules for versions and deletion need different buckets |
| HRFlow's files | Moved to a private bucket soon after the move | Then the VM holds nothing that cannot be rebuilt |
| Front door | Google load balancer with Identity-Aware Proxy | Same idea as Access in stage 2: only company accounts reach the apps |
| Environments | Separate Google projects for staging and production | A mistake in staging cannot touch production |

Points to settle when this stage starts:

- **The sign-in check at the front door** must be tested with HRFlow's session-expired screen, and needs an exception for the MCP server, which must check its own credentials. Calls between the two services do not pass the front door.
- **Database connections:** each Cloud Run instance opens its own, so cap both instances and pool size.
- **High availability** for the database roughly doubles its cost. Start without it if a few hours of downtime is acceptable.
- **The client portal** later cannot sit behind the staff-only front door. It gets its own hostname and security review.

### Domain names

One hostname per service, shared by its pages and its API. The reasons, and the comparison with separate API hostnames, are in [architecture-plan.md](architecture-plan.md), section 2.

| Stage | HRFlow | Contracts and Support Desk |
|---|---|---|
| 1 PC | `hrflow.localhost` | `support.localhost` |
| 2 laptop | `hrflow-test.domain.ai` | `support-test.domain.ai` |
| 3 staging | `hrflow-staging.domain.ai` | `support-staging.domain.ai` |
| 3 production | `hrflow.domain.ai` | `support.domain.ai` |

What happens to a request to `support.domain.ai`:

| Path | Goes to |
|---|---|
| `/contracts/...`, `/desk/...` | The built Vue pages |
| `/api/...` | The Support service API |
| `/internal/...` | Refused by the gateway |

- **The Support service is one image** holding the API and the built pages, so the two always match. Files with a version in their name are cached for a long time; the page itself never is. A content delivery network can be added later by path, without a new hostname.
- **HRFlow keeps its current layout:** nginx serves the page and passes `/api` to the backend.
- **Internal calls** use a private address, not these hostnames. See "Private connection" below.
- **`domain.ai` is shared with other systems such as VPAX.** Browsers treat all its subdomains as one site, so remove DNS records that point to services you no longer use: someone could claim one and publish a page there. If anyone outside the company controls any subdomain, use a separate domain for these internal apps.
- **Reserve `help.domain.ai`** for the client portal. Until it exists, do not point it anywhere.
- **Google sign-in:** only HRFlow's address is registered with Google. The Support service signs in through HRFlow.

### Private connection between the two services

| Direction | How | Protection |
|---|---|---|
| Support service (Cloud Run) to HRFlow (VM) | Cloud Run sends its traffic into the private network; HRFlow listens for `/internal` on its private address, on its own port | A firewall rule admits only the Support service's network range, and the call carries its identity |
| HRFlow (VM) to Support service | The service's own `run.app` address, called from inside the private network | Cloud Run accepts traffic only from the private network and the load balancer, so the same address is dead from the internet. The call carries HRFlow's identity |

- The front door never routes `/internal`.
- Prove both directions, and that the internet cannot use either, before moving any data.
- In stages 1 and 2 both services share one Docker network, and the same identity checks apply.

### Security

| Area | Rule |
|---|---|
| Identities | One per service, with only the rights it needs. No downloaded key files. Containers on the VM are blocked from the VM's own identity unless they need it |
| People | Two named cloud administrators with 2-step verification (security keys preferred), plus a sealed emergency account |
| Secrets | Secret Manager, one set per service and environment. Written steps to replace each one, tried once |
| Network | Only the front door is public. SSH through Google's proxy, no open port 22 |
| Internal APIs | Not routed by the front door, and still require an app identity. Checked after each deployment |
| Attack traffic | Rate limits per user and per address, web firewall rules, request size limits, a cap on instances |
| Attachments | Malware scan in a place with no access to databases |
| Audit | Cloud admin and data-access logs kept 1 year in a project that daily admins cannot delete from |
| App logs | Structured, with correlation id. No tokens, ticket text, salaries or file names |
| Encryption | HTTPS outside, encrypted database connections inside, disks and buckets encrypted by default |
| Scanning | Dependencies, images and secrets on every pull request; critical fixes within 7 days |

### Backups and recovery

| Target | HRFlow | Support service |
|---|---|---|
| Data we may lose | 15 minutes | 15 minutes |
| Time to be back | 4 hours | 4 hours |

- Point-in-time recovery for 7 days (the [most that Cloud SQL's standard Enterprise edition allows](https://docs.cloud.google.com/sql/docs/postgres/backup-recovery/configure-pitr); more needs the dearer Enterprise Plus), plus a nightly dump **per database**, because recovery restores the whole server and not one service.
- **A copy the attacker cannot delete:** nightly dumps also go to a bucket in another project, with a lock that prevents deletion for 30 days. Whoever takes over production cannot destroy it.
- Signed contracts are versioned for 30 days and copied to the locked bucket. **Ticket attachments are not copied there**; they are versioned for 30 days in their own bucket, and a purge removes every version at once. After a restore, the list of purged files is applied again before anyone can open files.
- The encryption passphrase and recovery steps are kept outside the cloud account.
- **Rehearse every 3 months:** once for everything, once for a single service, including the repair steps in the architecture plan.
- **When everything is down:** a one-page paper procedure. Who answers clients, a weekly export of covered sites, products and phone numbers, and a form for work done, typed in afterwards.

### Watching it

| Alert | When |
|---|---|
| App unreachable, checked from outside Google | 2 minutes |
| Backup missing or failed | Same morning |
| Undelivered message between services | 15 minutes |
| Disk, memory or database connections above 80% | 10 minutes |
| Many failed sign-ins, or a new administrator | At once |
| Certificate or domain expiring | 30 days before |
| Spending above 50%, 90%, 100% of budget | Daily |

- Alerts go to a phone and must not depend on HRFlow or its email.
- Budget alerts do **not** stop spending. The instance caps do.

### Releases

Releases follow the two-branch rules of D-090 (`AGENTS.md`, "Branches and Releases").

1. GitHub's own machines test the code, build one image and store it with its fingerprint.
2. The same image goes to staging, then production. It is not rebuilt.
3. Production needs a manual approval.
4. Order: back up, migrate, deploy, health check, smoke test, roll back on failure.
5. GitHub signs in to Google Cloud with short-lived identity, no stored key.
6. Third-party build steps are pinned to an exact version.
7. The cloud setup is written as code (small scripts first; Terraform is optional), so a lost environment can be rebuilt and changes are reviewed.

Staging uses made-up data. If a real copy is ever needed to investigate a fault, names, salaries, national ids, bank details and client contacts are masked **before** it leaves production.

### If something goes wrong

A short written plan, before go-live: who decides, how to cut off access (sign out everyone, close the front door), how to preserve logs, which secrets to replace, whom to notify and by when.

## 5. Things to fix on today's setup

These concern HRFlow production as it runs now and do not wait for the cloud.

| # | Finding | Action |
|---|---|---|
| 1 | The repository is public and the production PC is a GitHub runner. The deploy workflow itself is safe (release tags and manual starts only), but a pull request can add its own workflow asking for that machine. GitHub advises against this combination | In GitHub: Settings, Actions, General, require approval for **all external contributors**, and read workflow changes before approving. Until the cloud move, **stop the runner and start it only for a release**. Better still: make the repository private, after checking what the GitHub plan then limits (auto-merge, branch rules, test minutes) |
| 2 | The web container listens on port 80 on every network interface of the PC, without HTTPS | If nobody uses it from another computer, set `HRFLOW_HTTP_PORT=127.0.0.1:80` in the host `.env`. Otherwise add HTTPS |
| 3 | Dumps go to a local folder and, if set, a Drive-synced folder. Anyone controlling the PC could delete both | Keep one copy that the PC cannot delete, such as a disk that is unplugged after each weekly copy |
| 4 | Restore is documented; no rehearsal is recorded | Restore once to a test container and write down the time it took |

## 6. Go-live checklist

Used twice: when Contracts goes live and when Support Desk goes live. Real data may enter an environment only when every line is true.

- [ ] Sign-in fixes 1 to 5 are live ([sign-in-security-fixes.md](sign-in-security-fixes.md)) and 2-step verification is required for all staff.
- [ ] The tests for this go-live (architecture plan, section 8) pass in this environment.
- [ ] `/internal`, the database and SSH are unreachable from outside.
- [ ] Each service's identity is refused by the other service's database, files and secrets.
- [ ] A full restore and a single-service restore have been done, inside the target times.
- [ ] Alerts were triggered on purpose and reached a phone.
- [ ] A release was rolled back on purpose.
- [ ] All secrets are new; none came from the laptop or PC.
- [ ] The incident plan and the paper procedure exist, and two people know where they are.
- [ ] A security review of the exposed apps is done and serious findings are fixed.

**Moving HRFlow itself:** rehearse with a copy in the locked-down production project, freeze changes, take a final backup, restore, compare row counts, ledger totals and file counts, switch the address, and keep the old PC read-only for 30 days. Move HRFlow before the Support service goes live, because the Support service needs it for sign-in. Avoid payroll week and month end.

## 7. Order of work

| When | Do |
|---|---|
| Now | Section 5, items 1 and 2 |
| All development: M1 to M3, M5, M6, M8 to M10 (D-081) | Stage 1 |
| Before M4 starts | Cost estimate for the cloud |
| Milestone M4, after M10 is accepted | Stage 2, with sign-in fix 1 |
| Before M7 starts | Choose region, domain and budget |
| Milestone M7 | Staging, HRFlow's move, the go-live checklist, then real contracts |

**What waits:** if you want to use Contracts or Support for real before the cloud is ready, the current PC beside HRFlow is the better place, not the laptop. It already holds production data and has backups. The lines of the checklist about cloud services would not apply; the rest would.
