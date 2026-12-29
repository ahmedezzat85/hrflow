# Deployment phases and go-live gates

**Status:** The owner chose the two phases on December 27, 2026 (D-082). Work has not started, except the on-demand test copy (DEP-4).
**Purpose:** what must be done, and proven, before HRFlow and the Support service run live in the cloud.
**Details:** cloud layout, security, recovery targets and the go-live checklist stay in [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md). Where the two documents disagree about the order of work or the environments, this one wins.

## Rules

1. **The gates are mandatory.** Phase 2 does not start before gate 1 is passed and the owner has accepted M10. CLOUD-1, the decision and its prices, may be prepared earlier. No live data enters the cloud before gate 2 is passed. Only the owner marks a gate as passed.
2. **A line is ticked with proof:** the date, and a link to the pull request, test run or written result. "It should work" is not proof.
3. **Keep weaknesses and real data out of this file.** The repository is public. Record sensitive results privately and write only "passed, date" here.

## Environments

| Environment | Phase 1 | Phase 2 | Data |
|---|---|---|---|
| Local test | On demand on the development PC (`deploy/local/test-env.ps1`) | Same | Made up |
| Release rehearsal | Private copy of production on the same PC (`deploy/local/prod-copy.ps1`) | Same, until the owner retires it | Real; never leaves that PC |
| BETA | None | Cloud; same setup as PROD, smaller | Made up |
| PROD | Current PC | Cloud | Real |

PostgreSQL is the only database in every environment from the end of phase 1. **Proposed, for the owner to confirm:** BETA replaces the old laptop in milestone M4, and its remote-access and failure tests run on BETA.

## Branches: the base of every release (D-090)

| Branch | Holds | Goes to |
|---|---|---|
| `main` | All new work | Phase 1: the local test copy. Phase 2: also BETA |
| `production` | The last release | PROD, only through a version tag |

The rules are in `AGENTS.md`, "Branches and Releases". They work the same in both phases; only the place where the images are built and tested changes. Because `production` moves to the very commit that was tested, "build once" (DEP-9) needs no rebuild: the image built for that commit is the one that runs. A hotfix gets its own image, built from `production`.

Work in either phase must not add another permanent branch, deploy a branch instead of a tag to PROD, or remove the check that a hotfix was merged back.

## Where the phases fit (D-081)

| Work | When |
|---|---|
| Phase 1: safe releases, backups, settings and tests for HRFlow as it runs today | Now, beside the development milestones |
| Development milestones M3, M5, M6, M8, M9, M10, with their checkpoints | Now, on the test stack with made-up data |
| Phase 2: the cloud. It is the content of M4, M7 and M11 | After gate 1, and after the owner accepts M10 |

Phase 1 deploys nothing of the new apps. The link to Support stays off in production until phase 2. The owner's checkpoints can use the on-demand test copy (DEP-4).

# Phase 1: before the cloud

**Sizes** are those of the implementation plan: S = a few files, M = one feature with tests, L = split before starting.

| Story | What | Size | Needs | Done when |
|---|---|---|---|---|
| **DEP-1 Safe release and rollback** | Database changes run as their own step after the backup. The previous version can start on the newer database. The health check includes the database. A release candidate tag can never deploy to PROD. **Built; gate G1-1 is still the owner's to mark** | M | - | On the test stack, a failed release that contains a database change returns to the previous version by itself, and data entered before it is still there |
| **DEP-2 Backups, restore and alerts** | Scheduled nightly backup: 30 daily and 12 monthly kept, counted apart from release backups. One copy that the PC cannot delete. Restore also works when the database is newer than the backup. Phone alerts: app down, backup missed, disk nearly full. Covers the remaining points of PREP-3. **Planned for later:** [story plan](dep-2-backup-plan.md) | M | - | A timed restore into a separate container works from the written steps, and each alert was triggered on purpose |
| **DEP-3 Settings per environment** | One registry of every setting and a small tool, as described below. The tool makes and checks an environment's settings and never prints a value. First for TEST; PROD's own file is checked, not changed | M | - | A missing setting, an unknown setting, or a secret shared by two environments fails the check |
| **DEP-4 Test copy on demand** | One script starts a clean copy of any branch in Docker, on PostgreSQL, with its own test secrets | S | - | The owner starts `main` and a feature branch with one command, and production is unaffected |
| **DEP-5 Made-up company** | One command fills the test copy with employees, salaries, bills, invoices, vacations and clients, and can reset to that starting point | M | DEP-4 | Two resets give the same data, and every main screen has something to show |
| **DEP-6 HRFlow tests on PostgreSQL** | The backend tests also run on PostgreSQL in GitHub. Measure the time first, fix the differences, then make it a required check | L | - | All backend tests pass on PostgreSQL, and a failure blocks the merge |
| **DEP-7 Retire SQLite** | Local development uses a PostgreSQL container. SQLite leaves the settings, code and tests. Migrations already applied are not edited | M | DEP-6 | A new checkout runs and tests with PostgreSQL only |
| **DEP-8 Release rehearsal** | One command on a fresh private copy of production: apply the database changes, start the new version, run the checks, then start the previous version on the changed database | M | DEP-1 | It gives a clear pass or fail and always takes its copy from the live production database |
| **DEP-9 Build once** | GitHub builds each image once and stores it with its fingerprint. PROD downloads it instead of building. Images are built for commits of `main` and `production` (D-090). HRFlow and Support have separate version tags and release workflows | M | DEP-1 | The image that was tested and the image that runs have the same fingerprint, and Support can be released without HRFlow |

**Order:** DEP-1 comes before the next HRFlow release that changes the database. DEP-2 follows. DEP-3, DEP-5 and DEP-6 can run beside each other. DEP-7, DEP-8 and DEP-9 come last.

**Beside the milestones:** feature milestones continue during phase 1. DEP-1, DEP-6 and DEP-7 change how HRFlow starts, migrates and is tested, so their timing is agreed with the milestone's coordinator first.

## Rules for database changes

- Only add in one release. Remove or rename in a later one, when no version we may return to needs the old part.
- A normal rollback returns to the old version and keeps the new database.
- Restoring a backup is the last resort, because it loses newer work.

## Settings and secrets (DEP-3)

Nobody keeps several `.env` files in step by hand. The **names** live in the repository once; each environment fills in only what is its own.

| Kind | Example | Where the value lives | Who makes it |
|---|---|---|---|
| Same everywhere | `SESSION_ACCESS_MINUTES` | Default, in the repository | Developer |
| Different, not secret | Public address, pool size | One small file per environment, in the repository | Developer |
| Secret we can generate | `SECRET_KEY`, database passwords | Test: made by the script. BETA and PROD: Google Secret Manager. PROD until it moves there: its own file on the host | Generated, different in every environment |
| Secret from someone else | Google sign-in client, API keys | Same stores | Entered once per environment by the owner |

- The registry is `config/settings.toml`; the tool is `tools/envreg.py`. It uses only standard Python and plain `.env` files, so it works with any host and can be copied to another project.
- **TEST** uses a local `.env` with made-up, random values.
- **BETA and PROD** keep their secrets in **Google Secret Manager**, in a separate Google Cloud project each, so that access to one never gives access to the other. Only secrets go there; other settings stay in reviewed files. A release reads them once, when it starts, so a running system does not depend on it.
- A server proves who it is with its own cloud identity, not with a key file that never expires.
- The passphrase of the backups is also kept outside Google, in the owner's password manager. Otherwise losing the account would lose the backups too.
- PROD moves from its file to Secret Manager only after a tested backup and with the owner's approval. BETA goes first.
- **Terraform** is optional. It could later create servers and databases; it never holds a secret value, because it can keep one in its state file.
- A new setting is registered in the same pull request as the code that reads it; GitHub refuses the change otherwise. The tool then names every environment that still lacks it, before a release.
- A secret is never copied from one environment to another.

## Gate 1: phase 1 is complete

- [ ] **G1-1** A failed release with a database change was rolled back without data loss (DEP-1).
- [ ] **G1-2** Nightly backups ran 14 nights in a row, and one was restored from the written steps, with the time recorded (DEP-2).
- [ ] **G1-3** One backup copy exists that the production PC cannot delete (DEP-2).
- [ ] **G1-4** Each alert reached a phone (DEP-2).
- [ ] **G1-5** The settings check passes for the test copy and for PROD (DEP-3).
- [ ] **G1-6** The owner tested a milestone on the test copy with the made-up company (DEP-4, DEP-5).
- [ ] **G1-7** All backend tests run on PostgreSQL and are required; nothing uses SQLite (DEP-6, DEP-7).
- [ ] **G1-8** One real HRFlow release went through rehearsal, build once, approval and deployment (DEP-8, DEP-9).
- [ ] **G1-9** The owner accepts phase 1.

# Phase 2: cloud live

## First decision: the layout

Decided by the owner in CLOUD-1, with current prices for the chosen region.

| Option | Good | Weak |
|---|---|---|
| A. One Linux server, database on it | Cheapest and simplest | We look after the database, and must build recovery to within 15 minutes ourselves |
| **B. One Linux server and a managed database (recommended)** | Same containers as today; the provider handles database backups and point-in-time recovery; BETA can be an exact smaller copy | HRFlow and Support share one server |
| C. The layout in section 4 of the deployment plan: a server, Cloud Run, a managed database and a load balancer | Strongest separation between the services | Most parts to build, learn and rehearse |

Until this is decided, section 4 of the deployment plan stays as it is.

## Stories

| Story | What | Replaces or includes | Done when |
|---|---|---|---|
| **CLOUD-1 Decide** | Provider, layout, region, domain and monthly budget | Open question on cloud cost and region | The owner approved one page with real prices |
| **CLOUD-2 Base as code** | BETA and PROD in separate projects, with private databases, Google Secret Manager and budget alerts | CLD-1 | An empty environment is created from the repository |
| **CLOUD-3 Linux operations** | Backup, restore and release scripts for Linux | New | They pass on BETA |
| **CLOUD-4 BETA live** | HRFlow and Support with made-up data, open to company Google accounts only. Includes sign-in fix 1 | LAP-1, LAP-2 | Staff sign in from a phone outside the office; a Gmail account and `/internal` are refused |
| **CLOUD-5 Release pipeline** | A candidate goes to BETA by itself. The same image goes to PROD after the owner's approval. No GitHub runner on any server | CLD-2 | A bad release was rolled back on BETA and on an empty PROD |
| **CLOUD-6 Security** | Sign-in fixes 2 to 5, closed internal addresses, required dependency and image scans, security review | CLD-3 | The security lines of the go-live checklist pass |
| **CLOUD-7 Failure tests** | Restart, lost connection, full restore, single-service restore, every alert | LAP-3, LAP-4, CLD-4, CLD-5 | Service is back within 4 hours, with at most 15 minutes of data lost |
| **CLOUD-8 Move HRFlow** | A rehearsal, then the real move | CLD-6 | Row counts, ledger totals and file counts match |
| **CLOUD-9 Contracts live** | Deploy Support, check it, then turn the link on | CLD-7 | Gate 2 is passed again for Contracts |
| **CLOUD-10 Support Desk live** | Bring the team onto Support Desk | M11 | Gate 2 is passed again for Support Desk |
| **CLOUD-11 Close the old PROD** | Read-only for 30 days, then erased safely; the runner is removed | Part of CLD-6 | Live data exists only in the cloud |

## How a release reaches PROD

1. A pull request passes its checks and is merged into `main`.
2. GitHub builds the images of that commit once and deploys them to BETA.
3. BETA runs the database changes, the checks and a rollback test.
4. The owner tests on BETA and approves that commit. The Release workflow tags it and moves `production` to it.
5. PROD: backup, database change, the same images, health check, and automatic rollback if it fails.

An urgent fix starts from `production` instead of `main`, is built from there, and takes the same path with a shorter check on BETA. BETA then shows the hotfix instead of `main` until the check is done. It is merged back into `main` afterwards. Nobody changes BETA or PROD by hand.

**HRFlow and Support are released separately.** When a message between them changes, the receiver learns the new form first and the sender uses it in a later release. GitHub checks each new version against the live version of the other. HRFlow keeps working when Support is down; new sign-ins to Support need HRFlow.

## Gate 2: before live data enters the cloud

Checked three times: before HRFlow moves (CLOUD-8), before Contracts goes live (CLOUD-9), and before Support Desk goes live (CLOUD-10).

- [ ] **G2-1** Gate 1 is passed, and the owner has accepted M10.
- [ ] **G2-2** BETA has the same layout as PROD, and any difference is written down and accepted.
- [ ] **G2-3** The last three releases reached BETA through the pipeline, with no change by hand.
- [ ] **G2-4** A bad release was rolled back on purpose, in under 10 minutes.
- [ ] **G2-5** A full restore and a single-service restore met the recovery targets.
- [ ] **G2-6** Every alert was triggered on purpose and reached a phone.
- [ ] **G2-7** The settings check passes for BETA and PROD, and no secret is shared between environments or came from the old PC.
- [ ] **G2-8** Every line of the go-live checklist in [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md), section 6, is true.
- [ ] **G2-9** The move was rehearsed, with the time written down and matching totals.
- [ ] **G2-10** The day of the move is not in payroll week or at month end, and the way back is written down.
- [ ] **G2-11** The owner approves go-live.

## The day HRFlow moves

1. Stop HRFlow on the PC, take a final backup, and copy the database and files.
2. Compare row counts, ledger totals and file counts. The owner checks a few real records.
3. Switch the address. If a check fails, start HRFlow on the PC again.
4. Decide "stay or return" **before** opening it to all staff. After that, going back also means moving the new data back.
