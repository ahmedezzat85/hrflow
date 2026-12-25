# Response to the plan reviews

**Date:** December 23, 2026. Review A is the short one, Review B the long one. Claims about HRFlow were checked against the code.

## Where the reviewers disagreed

| Topic | A | B | Outcome |
|---|---|---|---|
| Merge Contracts and Support | Merge | Keep separate | **Merged**, by the owner on December 23, 2026, after first keeping them separate. One service and database, two apps on the home page |
| New service in the cloud | Cloud Run from day one | On the VM first | **Cloud Run when the cloud stage starts.** Containers on one VM share its identity and fail together. Until then, local machines |

## Accepted

| Comment | From | Why |
|---|---|---|
| One invoice per agreement fails for mid-year sites, instalments and extra hours | Both | Correct: it contradicted our own rules. Agreement, entitlement and billing request are now separate |
| Save commands before sending them | B | A crash after acceptance would have lost the invoice silently |
| Sibling subdomains are the same site to a browser | Both | Draft 1 overstated the protection. HRFlow's check covers writes only and lets a missing `Origin` through |
| Use the standard OAuth flow and keep tokens out of the browser | Both | Draft 1 described its own variation |
| Record versions, parked messages, resend everything | Both | Needed for late events and for restoring one app |
| Agreement number as a temporary invoice number | B | Could be sent to a client by mistake. Now `DRAFT-<n>`, and sending is blocked |
| Separate coverage, authorisation and billing | B | Makes "started but unpaid" clear and countable |
| Deadlines and an owner for work started before payment | B | Otherwise it is forgotten |
| How requests arrive and replies leave was missing | A | Largest functional gap in draft 1 |
| SLA clock rules, time zone per site | Both | Cheap now |
| Several systems per site; versions found on inspection | B | Real sites have both |
| Major incident across clients | B | One fault, many tickets |
| Restricted, logged access to connection details | A | A map into client hospitals |
| Purge conflicts with file versions and backups | A | True; the backup period is now stated |
| Recovery targets, rehearsals, independent alerts, isolated backups | Both | Moved to the deployment plan |
| Smaller phase 1; site systems earlier; portal separate from chat | Both | Phases changed |

## Accepted in a lighter form

| Comment | From | What we do |
|---|---|---|
| Token of 15 to 30 minutes | B | 1 hour stays (owner's choice, which B allows). Sessions can be ended at once from HRFlow |
| "Work now, collect later" for on-demand | A | Only for clients a manager marks as trusted, with a limit. Accepted by the owner |
| Component-level inventory of each installation | B | One record per installation, version and environment. Parts can be added later |
| Nullable official invoice number | B | `DRAFT-<n>` gives the same safety without changing every Finance screen |
| Infrastructure as code | Both | From the cloud stage, not for the laptop |
| Operations dashboard | B | Alerts and three lists first (parked messages, daily check, unpaid work) |

## Not now

| Comment | From | Why |
|---|---|---|
| Reporting database with historical costs | B | No report needs it yet, and it would copy salary-related data out of HRFlow |
| Safety or complaint flag | Both | The owner confirmed that no formal procedure is needed |
| Egyptian data protection law | A | Left out of these plans by the owner, December 23, 2026 |
| Tamper-evident audit | A | Audit rows cannot be changed by the app. Chained signatures wait until a client or regulator asks |

## Found while checking, in neither review

- The repository is public and the production PC is its GitHub runner.
- Production HRFlow listens on every network interface without HTTPS.
- One report in HRFlow writes data on a GET request.

Actions are in [deployment-and-cloud-plan.md](deployment-and-cloud-plan.md), section 5, and in the architecture plan.

## Third review (December 25, 2026)

Each claim was checked against the code or the vendor's documentation. "Do now" items are in the deployment plan, section 5.

| # | Comment | Verdict | What changed |
|---|---|---|---|
| 1 | Go-live needs tests from features not built yet | Correct | Tests are split by go-live |
| 2 | Permissions and import come in the wrong order | Correct | Permissions come with sign-in (M2); import follows the contract tables (M5) |
| 3 | Two product lists | Correct | HRFlow's catalogue is the only list. Support adds "we support this" and "invoice its support as", because a product and its support plan can be separate catalogue items |
| 4 | Customer merge does not exist | Correct, no such code | Event dropped; duplicates are prevented at entry |
| 5 | Idle limit conflicts with silent renewal | Correct | Renewal carries the time of the last real action |
| 6 | `AGENTS.md` still forbids a framework | Correct | First story of M0; repository layout is fixed in the implementation plan |
| 7 | Trusted-client credit can be used twice | Correct | Reserved under a lock, limit per currency |
| 8 | A repeated request could recreate a voided invoice | Correct, a mistake in draft 3 | Permanent record per request; only Finance can reissue |
| 9 | Store coverage decisions; separate agreement and cover status; different end dates | Correct | Added |
| 10 | First contact time; resolution deadline counted from the wrong moment | Correct, draft 3 contradicted itself | SLA table corrected |
| 11 | Private connection between Cloud Run and the VM | Correct | Designed. Draft 3 also said to switch off the `run.app` address, which would have cut off HRFlow; it is now closed to the internet instead |
| 12 | Access removal must be immediate | Correct | Sent at once; the worker retries |
| 13 | Separate storage for ticket attachments | Correct | Two buckets with different rules |
| 14 | 14 days of recovery needs a dearer edition | Correct | 7 days plus nightly dumps |

One remark was out of date: the plan is on `main` since pull request #261 merged.

## Final review (December 25, 2026)

All seven findings were accepted: stronger production safety, messaging before sign-in, one storage base, billing states for imported contracts, renewals per product and site, checks before the support trial, and an audit rule per kind of data. Changed on the way:

| Comment | What we do |
|---|---|
| Remove the GitHub runner from production now | Stop it between releases; it goes with the cloud move, which replaces the release method anyway |
| Import fields for billing history | Shorter: link to the HRFlow invoice where one exists, instead of typing amounts again |
| Run design and coding side by side | Yes, with two limits: all work flows agreed before M5, and at most one design round and one milestone waiting for the owner |
| Status document with seven states | Five states |

No further plan reviews are planned. The next ones look at working software after M2, M6 and at M7.
